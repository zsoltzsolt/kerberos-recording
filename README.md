# Kerberos Recording and Semantic Search Pipeline

This project provides a complete end-to-end pipeline for capturing RTSP streams via isolated Docker Kerberos agents, running proactive object detection (YOLO) over the footage, generating Semantic Text embeddings of the objects, and indexing the processed clips into ChromaDB for search.

## Overview

The repository is modularized into two distinct stacks:

1. **`recording/`**: The camera orchestration and stream capture layer.
2. **`semantic_search/`**: The AI processing, embedding, and database ingestion layer.

### 1. Recording Orchestra (`recording/`)
This module dynamically pulls configurations and spins up individual Kerberos agent containers.
- **`fetch_camera_urls.py` / `fetch_camera_info.py`**: Interacts with API configuration endpoints to pull in valid RTSP stream configurations across deployed networks.
- **`configure_agents.py`**: Parses the stream endpoints and constructs individualized Kerberos agent configuration components.
- **`generate_compose.py`**: Automatically constructs a massive `docker-compose.yaml` (e.g., `cam_101`, `cam_102`) defining an independent capturing agent container for every active camera feed.
- **`run_refresh.sh`**: A handy automation wrapper that refreshes camera endpoints and executes `docker compose up -d` to effortlessly reflect network stream changes.
- **`s3_stats.py`**: A highly concurrent Prometheus metrics exporter tracking S3 bucket summaries, measuring overall storage footprint and dynamically scraping Object Metadata attributes (`video_length`, classes, bandwidth sizes) for Grafana dashboarding.

### 2. AI Video Ingestion (`semantic_search/`)
This module handles post-recording analysis. As the capturing agents write video segments to S3 and MongoDB, they push notifications to RabbitMQ where this module processes them in depth.
- **`ingest/vault_video_indexer.py`**: A RabbitMQ daemon that consumes continuous video events off your `frigate.vault.processor` exchange, seamlessly streaming the video objects out of AWS S3.
- **`processing/video.py`**: An OpenCV frame extractor processing target recordings sequentially at unified intervals.
- **`embeddings/clip.py` & YOLO Model**: Scours the video segments with ultralytics YOLO to filter out empty frames. If tracking classes (like `person`, `car`, `truck`) are detected, it updates the primary recording's metadata properties natively in S3, and passes cropped keyframes natively through OpenAI's powerful **CLIP** (vit-base-patch32) model for rich image-to-text text embeddings.
- **`storage/chroma.py` / `check_chromadb.py`**: Manages a localized `chroma_data/` Vector representation database of embeddings alongside their video location/timestamp payload metadata, allowing users to rapidly find semantic similarity matches for advanced semantic query tasks.

## Environment Setup and Deployment

### Global Configuration (`semantic_search/config.yaml`)
Control your database networking, thresholds, metrics ports, and ML pipeline constraints globally using `config.yaml`:

```yaml
RABBITMQ_HOST: "localhost"
S3_BUCKET: "clarion-us-s3"
MODEL_NAME: "openai/clip-vit-base-patch32"

DETECTION_THRESHOLD: 0.70
DETECTION_CLASSES:
  0: "person"
  2: "car"
  3: "motorcycle"
  5: "bus"
  7: "truck"
```

### Starting the Environment
1. Make sure your Python dependencies (`pika`, `boto3`, `ultralytics`, `chromadb`, `prometheus-client`) are sourced properly within the local module `/home/ubuntu/kerberos/.env`.
2. Generate base Agents via `docker-compose`:
    ```bash
    cd recording/
    ./run_refresh.sh
    ```
3. Enable Background Daemons:
    ```bash
    # AI Video Indexer (RabbitMQ listener + YOLO/CLIP Semantic Pipeline)
    sudo systemctl restart indexer
    
    # S3 Analytics & Prometheus Subroutine
    sudo systemctl restart s3-stats.service
    ```

## Intelligent S3 Storage Savings

To aggressively minimize superfluous cloud costs, the framework dynamically **deletes** video chunks directly from the AWS S3 storage bucket if the pipeline (`vault_video_indexer.py`) validates skipping them without capturing any explicitly flagged detection boundaries across the entire temporal window!
