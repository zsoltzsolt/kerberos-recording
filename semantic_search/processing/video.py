import cv2
import os
from urllib.parse import urlparse
from semantic_search.config import load_logger

class VideoProcessor:
    def __init__(self):
        self.logger = load_logger()

    def _is_url(self, path):
        parsed = urlparse(path)
        return parsed.scheme in {"http", "https"}

    def get_video_duration(self, video_path):
        if not self._is_url(video_path) and not os.path.exists(video_path):
            self.logger.warning(f"Video file not found: {video_path}")
            return 0

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            self.logger.warning(f"Error opening video for duration: {video_path}")
            return 0

        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()

        if fps > 0:
            duration = frame_count / fps
            return duration
        else:
            self.logger.warning(f"Invalid FPS for video: {video_path}")
            return 0

    def extract_frames(self, video_path, interval=25):
        if not self._is_url(video_path) and not os.path.exists(video_path):
            self.logger.warning(f"Video file not found: {video_path}")
            return

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            self.logger.warning(f"Error opening video extraction: {video_path}")
            return

        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = 0
        
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break
            
            if frame_count % interval == 0:
                timestamp = frame_count / fps if fps > 0 else 0
                yield frame, timestamp
            
            frame_count += 1

        cap.release()