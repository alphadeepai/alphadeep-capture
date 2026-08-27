import cv2
import threading
import time
import numpy as np
import platform

class CameraStream:
    def __init__(self, cam_id, name, save_full_res=False, capture_resolution=(640, 480), fps=30):
        self.cam_id = cam_id
        self.name = name
        self.save_full_res = save_full_res
        
        self.cap = cv2.VideoCapture(cam_id)
        
        if self.save_full_res:
            # Set FOURCC to MJPG to unlock 4K (as per opencv/opencv#24289)
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M', 'J', 'P', 'G'))
            # self.cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 3840)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 2160)
        else:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, capture_resolution[0])
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, capture_resolution[1])
            
        self.cap.set(cv2.CAP_PROP_FPS, fps)
        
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

    def open_settings(self):
        if self.cap.isOpened():
            self.cap.set(cv2.CAP_PROP_SETTINGS, 1)

class CameraManager:
    def __init__(self, config_cameras, capture_resolution=(640, 480), fps=30):
        self.streams = []
        for cam in config_cameras:
            # Only up to 4 cameras
            if len(self.streams) >= 4:
                break
            save_full_res = cam.get('save_full_res', False)
            stream = CameraStream(
                cam['id'], 
                cam.get('name', f"Camera {cam['id']}"), 
                save_full_res,
                capture_resolution,
                fps
            )
            self.streams.append(stream)

    def get_frames(self):
        return [stream.get_frame() for stream in self.streams]

    def release(self):
        for stream in self.streams:
            stream.release()

    def open_settings(self):
        for stream in self.streams:
            stream.open_settings()
