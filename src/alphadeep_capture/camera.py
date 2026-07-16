import cv2
import threading
import time
import numpy as np

class CameraStream:
    def __init__(self, cam_id, name):
        self.cam_id = cam_id
        self.name = name
        self.cap = cv2.VideoCapture(cam_id)
        # Attempt to set v4l2 backend if on linux, but default works too.
        self.frame = None
        self.running = True
        self.lock = threading.Lock()
        
        self.thread = threading.Thread(target=self._update, daemon=True)
        self.thread.start()

    def _update(self):
        while self.running:
            if self.cap.isOpened():
                ret, frame = self.cap.read()
                if ret:
                    # Convert BGR to RGB for PyGame
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    with self.lock:
                        self.frame = frame_rgb
                else:
                    time.sleep(0.1)
            else:
                time.sleep(0.1)

    def get_frame(self):
        with self.lock:
            if self.frame is not None:
                return self.frame.copy()
            return None

    def release(self):
        self.running = False
        self.thread.join(timeout=1.0)
        if self.cap.isOpened():
            self.cap.release()

class CameraManager:
    def __init__(self, config_cameras):
        self.streams = []
        for cam in config_cameras:
            # Only up to 4 cameras
            if len(self.streams) >= 4:
                break
            stream = CameraStream(cam['id'], cam.get('name', f"Camera {cam['id']}"))
            self.streams.append(stream)

    def get_frames(self):
        return [stream.get_frame() for stream in self.streams]

    def release(self):
        for stream in self.streams:
            stream.release()
