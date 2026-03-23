import tempfile
from urllib.parse import urlparse, urljoin
import os

def is_url(path):
    parsed = urlparse(path)
    return parsed.scheme in {"http", "https"}

def is_s3_url(path):
    parsed = urlparse(path)
    return parsed.scheme == "s3"

def parse_s3_url(s3_url):
    parsed = urlparse(s3_url)
    bucket = parsed.netloc
    key = parsed.path.lstrip("/")
    return bucket, key

def build_recording_path(base, key):
    if not key:
        return ""
    if is_url(key) or is_s3_url(key):
        return key
    if base and is_url(base):
        return urljoin(base.rstrip("/") + "/", key.lstrip("/"))
    return os.path.join(base or "", key)

def download_s3_object(s3, bucket, key):
    suffix = os.path.splitext(key)[1] or ".mp4"
    tmp = tempfile.NamedTemporaryFile(delete=True, suffix=suffix)
    tmp_path = tmp.name
    tmp.close()
    s3.download_file(bucket, key, tmp_path)
    return tmp_path

def resolve_video_source(s3, payload, S3_BUCKET):
    recording_key = payload.get("key") or ""
    local_path = download_s3_object(s3, S3_BUCKET, recording_key)
    return f"s3://{S3_BUCKET}/{recording_key}", local_path, True