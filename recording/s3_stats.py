import boto3
from prometheus_client import start_http_server, Gauge
import time
from datetime import datetime, timezone
import csv

S3_VIDEO_COUNT = Gauge(
    's3_camera_video_count',
    'Number of videos per camera',
    ['camera_id']
)

S3_STORAGE_BYTES = Gauge(
    's3_camera_storage_bytes',
    'Total bytes stored per camera',
    ['camera_id']
)

S3_CAMERA_RECORDINGS_TODAY = Gauge(
    's3_camera_recordings_today',
    'Number of recordings uploaded today per camera',
    ['camera_id']
)

S3_VIDEO_LENGTH_SUM = Gauge(
    's3_video_length_seconds_sum',
    'Total length of all videos in seconds per camera',
    ['camera_id']
)

S3_VIDEO_LENGTH_COUNT = Gauge(
    's3_video_length_seconds_count',
    'Number of videos with length metadata per camera',
    ['camera_id']
)

S3_RECORDINGS_TODAY_TOTAL = Gauge(
    's3_recordings_today_total',
    'Total number of recordings uploaded today across all cameras'
)

S3_CAMERA_LAST_UPLOAD_TIMESTAMP = Gauge(
    's3_camera_last_upload_timestamp_seconds',
    'Unix timestamp of the last uploaded recording per camera',
    ['camera_id']
)

CAMERA_LOCATION_INFO = Gauge(
    'camera_location_info',
    'Static camera metadata for Grafana geomap',
    ['camera_id', 'lon', 'lat']
)

def load_cameras_from_csv(csv_path='cameras_3.csv'):
    cameras = []
    with open(csv_path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = row['name'].strip()
            lon = row['lon'].strip()
            lat = row['lat'].strip()

            cameras.append({
                'camera_id': name,
                'lon': lon,
                'lat': lat
            })
    return cameras

def publish_camera_metadata(cameras):
    for cam in cameras:
        CAMERA_LOCATION_INFO.labels(
            camera_id=cam['camera_id'],
            lon=cam['lon'],
            lat=cam['lat']
        ).set(1)



def update_metrics():
    s3 = boto3.client('s3')
    bucket_name = 'clarion-us-s3'
    today = datetime.now(timezone.utc).date()

    result = s3.list_objects_v2(Bucket=bucket_name, Delimiter='/')
    camera_prefixes = [
        p['Prefix']
        for p in result.get('CommonPrefixes', [])
        if p['Prefix'].startswith('cam_')
    ]

    total_today_all_cameras = 0

    for prefix in camera_prefixes:
        cam_id = prefix.strip('/')
        total_size = 0
        file_count = 0
        recordings_today = 0
        latest_upload = None
        
        cam_video_length_sum = 0.0
        cam_video_length_count = 0

        paginator = s3.get_paginator('list_objects_v2')
        for page in paginator.paginate(Bucket=bucket_name, Prefix=prefix):
            for obj in page.get('Contents', []):
                key = obj['Key']

                if key.endswith('/'):
                    continue

                file_count += 1
                total_size += obj['Size']

                try:
                    head = s3.head_object(Bucket=bucket_name, Key=key)
                    meta = head.get('Metadata', {})
                    if 'video_length' in meta:
                        try:
                            cam_video_length_sum += float(meta['video_length'])
                            cam_video_length_count += 1
                        except ValueError:
                            pass
                except Exception:
                    pass

                last_modified = obj['LastModified']

                if latest_upload is None or last_modified > latest_upload:
                    latest_upload = last_modified

                if last_modified.date() == today:
                    recordings_today += 1

        S3_VIDEO_COUNT.labels(camera_id=cam_id).set(file_count)
        S3_STORAGE_BYTES.labels(camera_id=cam_id).set(total_size)
        S3_CAMERA_RECORDINGS_TODAY.labels(camera_id=cam_id).set(recordings_today)
        S3_VIDEO_LENGTH_SUM.labels(camera_id=cam_id).set(cam_video_length_sum)
        S3_VIDEO_LENGTH_COUNT.labels(camera_id=cam_id).set(cam_video_length_count)

        if latest_upload is not None:
            S3_CAMERA_LAST_UPLOAD_TIMESTAMP.labels(camera_id=cam_id).set(
                latest_upload.timestamp()
            )

        total_today_all_cameras += recordings_today

    S3_RECORDINGS_TODAY_TOTAL.set(total_today_all_cameras)


if __name__ == '__main__':
    start_http_server(8000)
    print("S3 Camera Exporter started on port 8000")
    cameras = load_cameras_from_csv()

    while True:
        try:
            publish_camera_metadata(cameras)
            update_metrics()
        except Exception as e:
            print(f"Error: {e}")

        time.sleep(60)  