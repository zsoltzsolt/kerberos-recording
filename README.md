# Kerberos Recording and Semantic Search Pipeline

This project provides a complete pipeline for capturing RTSP streams via isolated Docker Kerberos agents, running proactive object detection (YOLO) over the footage, generating semantic text embeddings of the videos, and indexing the processed clips into ChromaDB for search.

## Architecture Overview

![Architecture Diagram](docs/architecture.png)

---

## How It Works

### 1. Recording
- Kerberos agents capture RTSP streams
- Recordings are stored in **S3**
- Each new recording triggers an event via **RabbitMQ**

### 2. Processing
- A worker consumes events and loads recordings from S3
- Frames are extracted and analyzed using **YOLO object detection**
- If no relevant objects are detected → recording is deleted from S3

### 3. Embeddings & Indexing
- Frames are processed using a **vision-language model (CLIP)**
- Embeddings and metadata (timestamp, labels, location) are stored in **ChromaDB**
- Enables semantic search over recorded video content

---