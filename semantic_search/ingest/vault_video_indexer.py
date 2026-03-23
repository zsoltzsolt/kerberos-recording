import json
import os
import cv2
import tempfile
from urllib.parse import urlparse, urljoin
import threading
import time
import boto3
import pika
from prometheus_client import Gauge, Summary, start_http_server
from semantic_search.config import load_config, load_logger
from semantic_search.processing.video import VideoProcessor
from semantic_search.embeddings.clip import CLIPModel
from semantic_search.storage.chroma import ChromaStore
from semantic_search.utils import is_url, is_s3_url, parse_s3_url, build_recording_path, download_s3_object, resolve_video_source
from ultralytics import YOLO

config = load_config()
logger = load_logger()

# --- Configs ---
RABBITMQ_HOST = config.get("RABBITMQ_HOST")
RABBITMQ_USER = config.get("RABBITMQ_USER")
RABBITMQ_PASS = config.get("RABBITMQ_PASS")
QUEUE_NAME = config.get("QUEUE_NAME")
S3_BUCKET = config.get("S3_BUCKET")
AWS_REGION = config.get("AWS_REGION")
CHROMA_HTTP_HOST = config.get("CHROMA_HTTP_HOST")
CHROMA_HTTP_PORT = config.get("CHROMA_HTTP_PORT")
CHROMA_COLLECTION = config.get("CHROMA_COLLECTION")
CHROMA_DISTANCE = config.get("CHROMA_DISTANCE")
MODEL_NAME = config.get("MODEL_NAME")
DETECTION_THRESHOLD = float(config.get("DETECTION_THRESHOLD", 0.70))
_det_classes = config.get("DETECTION_CLASSES", {0: "person"})
DETECTION_CLASSES = {int(k): str(v) for k, v in _det_classes.items()}
DETECTION_MODEL = config.get("DETECTION_MODEL")
METRICS_PORT = int(config.get("METRICS_PORT", 8001))
STATS_FILE = "video_stats.json"

# --- Prometheus Metrics ---
queue_waiting_items = Gauge(
    "embedding_queue_waiting_items",
    "Number of messages waiting in RabbitMQ queue"
)
recording_length_metrics = Summary(
    "recording_length_seconds",
    "Length of the processed recordings in seconds"
)
deleted_videos_metric = Gauge(
    "deleted_videos_total",
    "Total number of videos deleted from S3"
)
accepted_videos_metric = Gauge(
    "accepted_videos_total",
    "Total number of videos accepted"
)

# --- Filtering Stats ---
class StatsManager:
    def __init__(self, stats_file):
        self.stats_file = stats_file
        self.lock = threading.Lock()
        self.stats = self._load()

    def _load(self):
        if os.path.exists(self.stats_file):
            try:
                with open(self.stats_file, "r") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Error reading stats count: {e}")
        return {"deleted": 0, "accepted": 0}

    def increment(self, key):
        with self.lock:
            self.stats[key] = self.stats.get(key, 0) + 1
            if key == "deleted":
                deleted_videos_metric.set(self.stats[key])
            elif key == "accepted":
                accepted_videos_metric.set(self.stats[key])
            try:
                with open(self.stats_file, "w") as f:
                    json.dump(self.stats, f)
            except Exception as e:
                logger.error(f"Error writing stats count: {e}")

stats_manager = StatsManager(STATS_FILE)

# --- Infra Setup ---
s3 = boto3.client("s3", region_name=AWS_REGION)
print("Connected to S3")

video_processor = VideoProcessor()
clip_model = CLIPModel(model_name=MODEL_NAME)
model = YOLO(DETECTION_MODEL)
chroma_store = ChromaStore(
    host=CHROMA_HTTP_HOST,
    port=CHROMA_HTTP_PORT,
    collection_name=CHROMA_COLLECTION,
    distance=CHROMA_DISTANCE
)

def update_queue_depth():
    credentials = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASS)
    parameters = pika.ConnectionParameters(RABBITMQ_HOST, 5672, '/', credentials)

    while True:
        conn = None
        try:
            conn = pika.BlockingConnection(parameters)
            ch = conn.channel()
            result = ch.queue_declare(queue=QUEUE_NAME, durable=True, passive=True)
            queue_waiting_items.set(result.method.message_count)
        except Exception as e:
            logger.warning(f"Failed to fetch queue depth: {e}")
        finally:
            if conn and conn.is_open:
                try:
                    conn.close()
                except Exception:
                    pass
        time.sleep(5)

def process_video_payload(payload):
    source_for_metadata, local_video_path, cleanup_required = resolve_video_source(s3, payload, S3_BUCKET)

    if not local_video_path:
        logger.warning("No recording path/key found in payload.")
        return local_video_path, cleanup_required

    if not is_url(local_video_path) and not os.path.exists(local_video_path):
        logger.warning(f"File {local_video_path} not found.")
        return local_video_path, cleanup_required

    logger.debug(f"Processing video: source={source_for_metadata}, local={local_video_path}")

    count = 0
    last_timestamp = 0
    found_target = False
    os.makedirs("snapshots", exist_ok=True)

    detected_classes = set()
    video_duration = video_processor.get_video_duration(local_video_path)
    extracted_data = []

    for frame, timestamp in video_processor.extract_frames(local_video_path, interval=5):
        results = model(frame, verbose=False)

        found_in_frame = False
        for cls_tensor, conf_tensor in zip(results[0].boxes.cls, results[0].boxes.conf):
            cls_id = int(cls_tensor.item())
            conf = float(conf_tensor.item())
            if cls_id in DETECTION_CLASSES and conf > DETECTION_THRESHOLD:
                found_in_frame = True
                detected_classes.add(DETECTION_CLASSES[cls_id])

        embedding = clip_model.get_embedding(frame)
        frame_id = f"{source_for_metadata}_{timestamp}"
        
        extracted_data.append({
            "frame_id": frame_id,
            "embedding": embedding,
            "timestamp": timestamp
        })

        count += 1
        last_timestamp = timestamp

        if found_in_frame and not found_target:
            found_target = True
            im_bgr = results[0].plot()
            safe_name = os.path.basename(source_for_metadata) if source_for_metadata else "snapshot"
            cv2.imwrite(f"snapshots/{safe_name}_{timestamp}.jpg", im_bgr)
            stats_manager.increment("accepted")

    classes_str = ", ".join(sorted(list(detected_classes))) if detected_classes else "none"

    for data in extracted_data:
        metadata = {
            "source": source_for_metadata,
            "timestamp": data["timestamp"],
            "video_length": video_duration,
            "detected_classes": classes_str,
            "event_data": json.dumps(payload)
        }
        chroma_store.add_embedding(data["frame_id"], data["embedding"], metadata)

    if not found_target:
        recording_key = payload.get("key")
        if recording_key:
            logger.info(f"No target found. Deleting from S3: {S3_BUCKET}/{recording_key}")
            try:
                s3.delete_object(Bucket=S3_BUCKET, Key=recording_key)
                logger.info(f"Deleted {recording_key} from S3")
                stats_manager.increment("deleted")
            except Exception as e:
                logger.error(f"Failed to delete {recording_key} from S3: {e}")
    else:
        recording_key = payload.get("key")
        if recording_key:
            try:
                s3.copy_object(
                    Bucket=S3_BUCKET,
                    Key=recording_key,
                    CopySource={'Bucket': S3_BUCKET, 'Key': recording_key},
                    Metadata={
                        "detected_classes": classes_str,
                        "video_length": f"{video_duration:.2f}"
                    },
                    MetadataDirective="REPLACE"
                )
                logger.info(f"Updated S3 metadata for {recording_key}")
            except Exception as e:
                logger.error(f"Failed to update S3 metadata for {recording_key}: {e}")

    recording_length_metrics.observe(last_timestamp)
    logger.debug(f"Processed {count} frames for {source_for_metadata}")

    return local_video_path, cleanup_required

def callback(ch, method, properties, body):
    local_video_path = None
    cleanup_required = True

    try:
        event_data = json.loads(body.decode("utf-8"))
        payload = event_data.get("payload", {}) or {}

        local_video_path, cleanup_required = process_video_payload(payload)
        ch.basic_ack(delivery_tag=method.delivery_tag) 

    except Exception as e:
        logger.error(f"Handler error: {e}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

    finally:
        if cleanup_required and local_video_path and os.path.exists(local_video_path):
            try:
                os.remove(local_video_path)
            except Exception as cleanup_error:
                logger.warning(f"Failed to delete temp file {local_video_path}: {cleanup_error}")

if __name__ == '__main__':
    deleted_videos_metric.set(stats_manager.stats.get("deleted", 0))
    accepted_videos_metric.set(stats_manager.stats.get("accepted", 0))
    
    start_http_server(METRICS_PORT)
    logger.info(f"Prometheus metrics available on port {METRICS_PORT}")

    thread = threading.Thread(target=update_queue_depth, daemon=True)
    thread.start()

    credentials = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASS)
    parameters = pika.ConnectionParameters(RABBITMQ_HOST, 5672, '/', credentials, heartbeat=0)

    while True:
        try:
            connection = pika.BlockingConnection(parameters)
            channel = connection.channel()
            channel.queue_declare(queue=QUEUE_NAME, durable=True)
            channel.basic_qos(prefetch_count=1)
            channel.basic_consume(queue=QUEUE_NAME, on_message_callback=callback)
            logger.debug("Listening for Vault events")
            channel.start_consuming()

        except Exception as e:
            logger.error(f"Error: {e}.")
            break