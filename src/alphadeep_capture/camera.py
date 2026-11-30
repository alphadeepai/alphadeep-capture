import cv2
import re
import threading
import time
import platform
import subprocess


# Data-driven camera controls registry (easy to extend with new controls in the future)
CAMERA_CONTROL_SPECS = [
    {
        "key": "auto_exposure",
        "label": "Auto Exposure",
        "type": "bool",
        "cv_prop": cv2.CAP_PROP_AUTO_EXPOSURE,
        "v4l2": "auto_exposure",
        "default": True,
    },
    {
        "key": "exposure",
        "label": "Exposure",
        "type": "int",
        "cv_prop": cv2.CAP_PROP_EXPOSURE,
        "v4l2": "exposure_time_absolute",
        "min": 1,
        "max": 2000,
        "step": 1,
        "default": 156,
        "disabled_when": ("auto_exposure", True),
    },
    {
        "key": "gain",
        "label": "Gain",
        "type": "int",
        "cv_prop": cv2.CAP_PROP_GAIN,
        "v4l2": "gain",
        "min": 0,
        "max": 255,
        "step": 1,
        "default": 128,
    },
    {
        "key": "autofocus",
        "label": "Autofocus",
        "type": "bool",
        "cv_prop": cv2.CAP_PROP_AUTOFOCUS,
        "v4l2": "focus_automatic_continuous",
        "default": True,
    },
    {
        "key": "focus",
        "label": "Focus",
        "type": "int",
        "cv_prop": cv2.CAP_PROP_FOCUS,
        "v4l2": "focus_absolute",
        "min": 0,
        "max": 1023,
        "step": 5,
        "default": 0,
        "disabled_when": ("autofocus", True),
    },
    {
        "key": "brightness",
        "label": "Brightness",
        "type": "int",
        "cv_prop": cv2.CAP_PROP_BRIGHTNESS,
        "v4l2": "brightness",
        "min": 0,
        "max": 255,
        "step": 1,
        "default": 128,
    },
    {
        "key": "contrast",
        "label": "Contrast",
        "type": "int",
        "cv_prop": cv2.CAP_PROP_CONTRAST,
        "v4l2": "contrast",
        "min": 0,
        "max": 255,
        "step": 1,
        "default": 64,
    },
    {
        "key": "sharpness",
        "label": "Sharpness",
        "type": "int",
        "cv_prop": cv2.CAP_PROP_SHARPNESS,
        "v4l2": "sharpness",
        "min": 0,
        "max": 255,
        "step": 1,
        "default": 128,
    },
]

_CONTROL_SPEC_BY_KEY = {spec["key"]: spec for spec in CAMERA_CONTROL_SPECS}


def _parse_v4l2_controls(cam_id) -> dict:
    """Query v4l2-ctl on Linux to discover true min/max/step/value for each control."""
    if platform.system() != "Linux":
        return {}
    dev_path = f"/dev/video{cam_id}" if isinstance(cam_id, int) else str(cam_id)
    try:
        res = subprocess.run(
            ["v4l2-ctl", "-d", dev_path, "--list-ctrls"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
        if res.returncode != 0:
            return {}
    except Exception:
        return {}

    parsed = {}
    for line in res.stdout.splitlines():
        m = re.match(r"^\s*([a-zA-Z0-9_]+)\s+0x[0-9a-fA-F]+\s+\((\w+)\)\s*:\s*(.*)$", line)
        if not m:
            continue
        name, ctrl_type, rest = m.group(1), m.group(2), m.group(3)
        info = {"type": ctrl_type}
        for field in ("min", "max", "step", "default", "value"):
            fm = re.search(rf"\b{field}=(-?\d+)", rest)
            if fm:
                info[field] = int(fm.group(1))
        parsed[name] = info
    return parsed


class CameraStream:
    def __init__(
        self,
        cam_id,
        name,
        save_full_res=False,
        capture_resolution=(640, 480),
        fps=30,
        fourcc="MJPG",
        auto_exposure=None,
        exposure=None,
        gain=None,
        autofocus=None,
        focus=None,
        controls=None,
        reconnect_timeout=3.0,
    ):
        self.cam_id = cam_id
        self.name = name
        self.save_full_res = save_full_res
        self.capture_resolution = capture_resolution
        self.fps = fps
        self.fourcc = fourcc
        self.reconnect_timeout = float(reconnect_timeout)

        self.controls = {}
        if controls:
            for k, v in controls.items():
                if k in _CONTROL_SPEC_BY_KEY and v is not None:
                    self.controls[k] = v
        # Keep backward compatibility with explicit kwargs
        for k, v in (
            ("auto_exposure", auto_exposure),
            ("exposure", exposure),
            ("gain", gain),
            ("autofocus", autofocus),
            ("focus", focus),
        ):
            if v is not None:
                self.controls[k] = v

        self.cap = None
        self.frame = None
        self.running = True
        self.lock = threading.Lock()
        self._pending_controls = {}
        self.last_frame_time = time.monotonic()

        self._open_capture()

        self.thread = threading.Thread(target=self._update, daemon=True)
        self.thread.start()

    def _apply_control_to_cap(self, cap, key, value):
        spec = _CONTROL_SPEC_BY_KEY.get(key)
        if not spec or cap is None or not cap.isOpened():
            return
        prop = spec["cv_prop"]
        if key == "auto_exposure":
            if isinstance(value, bool):
                val = 3 if value else 1
            else:
                val = int(value)
            cap.set(prop, val)
        elif spec["type"] == "bool":
            cap.set(prop, 1 if value else 0)
        else:
            cap.set(prop, float(value))

    def set_control(self, key, value):
        if key not in _CONTROL_SPEC_BY_KEY:
            return
        with self.lock:
            self.controls[key] = value
            self._pending_controls[key] = value

    def query_controls(self) -> list:
        """Return control specs populated with live min/max/step/value for UI."""
        v4l2_info = _parse_v4l2_controls(self.cam_id)
        with self.lock:
            stored = dict(self.controls)

        result = []
        for spec in CAMERA_CONTROL_SPECS:
            entry = dict(spec)
            key = entry["key"]
            v_info = v4l2_info.get(entry.get("v4l2", ""))

            if v_info:
                if "min" in v_info:
                    entry["min"] = v_info["min"]
                if "max" in v_info:
                    entry["max"] = v_info["max"]
                if "step" in v_info and v_info["step"] > 0 and key != "focus":
                    entry["step"] = v_info["step"]

            if key in stored:
                val = stored[key]
            elif v_info and "value" in v_info:
                raw_val = v_info["value"]
                if key == "auto_exposure":
                    val = (raw_val != 1)
                elif entry["type"] == "bool":
                    val = bool(raw_val)
                else:
                    val = int(raw_val)
            else:
                val = entry["default"]

            if entry["type"] == "int":
                val = max(entry["min"], min(entry["max"], int(val)))
            else:
                val = bool(val)

            entry["value"] = val
            result.append(entry)
        return result

    def _open_capture(self):
        if self.cap is not None:
            try:
                if self.cap.isOpened():
                    self.cap.release()
            except Exception:
                pass

        if platform.system() == "Linux":
            cap = cv2.VideoCapture(self.cam_id, cv2.CAP_V4L2)
            if not cap.isOpened():
                cap.release()
                cap = cv2.VideoCapture(self.cam_id)
        else:
            cap = cv2.VideoCapture(self.cam_id)

        self.cap = cap
        if not self.cap.isOpened():
            return

        # Apply FOURCC first so high-FPS / high-res modes unlock and USB bandwidth stays low
        if self.fourcc and len(str(self.fourcc)) == 4:
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*str(self.fourcc)))

        if self.save_full_res:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 3840)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 2160)
        else:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.capture_resolution[0])
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.capture_resolution[1])

        if self.fps:
            self.cap.set(cv2.CAP_PROP_FPS, self.fps)

        # Keep V4L2 buffer minimal so frames are always fresh
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        # Apply configured controls in spec order (so auto_exposure/autofocus are set before exposure/focus)
        with self.lock:
            controls_snapshot = dict(self.controls)
            self._pending_controls.clear()
        for spec in CAMERA_CONTROL_SPECS:
            k = spec["key"]
            if k in controls_snapshot:
                self._apply_control_to_cap(self.cap, k, controls_snapshot[k])

        self.last_frame_time = time.monotonic()

    def _update(self):
        while self.running:
            if self.cap is not None and self.cap.isOpened():
                # Apply any live UI control updates safely on the capture thread
                with self.lock:
                    pending = dict(self._pending_controls)
                    self._pending_controls.clear()
                if pending:
                    for spec in CAMERA_CONTROL_SPECS:
                        k = spec["key"]
                        if k in pending:
                            self._apply_control_to_cap(self.cap, k, pending[k])

                ret, frame = self.cap.read()
                if ret:
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    with self.lock:
                        self.frame = frame_rgb
                    self.last_frame_time = time.monotonic()
                    continue

            # No frame received; check watchdog for auto-reconnect
            if time.monotonic() - self.last_frame_time >= self.reconnect_timeout:
                with self.lock:
                    self.frame = None
                print(f"Camera '{self.name}' ({self.cam_id}) stalled/disconnected. Reconnecting...")
                if self.cap is not None:
                    try:
                        self.cap.release()
                    except Exception:
                        pass
                time.sleep(0.5)
                if self.running:
                    self._open_capture()
            else:
                time.sleep(0.05)

    def get_frame(self):
        with self.lock:
            if self.frame is not None:
                return self.frame.copy()
            return None

    def release(self):
        self.running = False
        self.thread.join(timeout=1.5)
        if self.cap is not None and self.cap.isOpened():
            self.cap.release()

    def open_settings(self):
        if self.cap is not None and self.cap.isOpened():
            self.cap.set(cv2.CAP_PROP_SETTINGS, 1)


class CameraManager:
    def __init__(self, config_cameras, capture_resolution=(640, 480), fps=30):
        self.config_cameras = list(config_cameras)
        self.capture_resolution = capture_resolution
        self.fps = fps
        self.lock = threading.Lock()
        self.streams = []
        self._init_streams()

    def _init_streams(self):
        new_streams = []
        for cam in self.config_cameras:
            save_full_res = cam.get("save_full_res", False)
            cam_res = tuple(cam.get("resolution", self.capture_resolution))
            cam_fps = cam.get("fps", self.fps)
            fourcc = cam.get("fourcc", "MJPG")
            cam_controls = {
                spec["key"]: cam[spec["key"]]
                for spec in CAMERA_CONTROL_SPECS
                if spec["key"] in cam and cam[spec["key"]] is not None
            }
            stream = CameraStream(
                cam["id"],
                cam.get("name", f"Camera {cam['id']}"),
                save_full_res=save_full_res,
                capture_resolution=cam_res,
                fps=cam_fps,
                fourcc=fourcc,
                controls=cam_controls,
                reconnect_timeout=cam.get("reconnect_timeout", 3.0),
            )
            new_streams.append(stream)
        with self.lock:
            self.streams = new_streams

    def get_stream(self, index):
        with self.lock:
            if 0 <= index < len(self.streams):
                return self.streams[index]
        return None

    def get_frames(self):
        with self.lock:
            streams = list(self.streams)
        return [stream.get_frame() for stream in streams]

    def get_frames_with_names(self):
        with self.lock:
            streams = list(self.streams)
        return [(stream.name, stream.get_frame()) for stream in streams]

    def release(self):
        with self.lock:
            streams = list(self.streams)
            self.streams = []
        for stream in streams:
            stream.release()

    def reset_cameras(self, usb_reset_cmd=None):
        """Release all cameras, optionally run a hardware USB reset command, and reopen."""
        print("Resetting cameras...")
        self.release()

        reset_error = None
        try:
            if usb_reset_cmd:
                time.sleep(0.3)
                print(f"Running camera hardware reset command: {usb_reset_cmd}")
                result = subprocess.run(
                    usb_reset_cmd,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                if result.returncode != 0:
                    err_msg = (result.stderr or result.stdout or "").strip()
                    reset_error = RuntimeError(
                        f"Hardware reset command failed (exit {result.returncode}): {err_msg}"
                    )
                else:
                    time.sleep(2.0)
            else:
                time.sleep(1.0)
        finally:
            self._init_streams()

        if reset_error is not None:
            raise reset_error
        print("Cameras reset complete.")

    def open_settings(self):
        with self.lock:
            streams = list(self.streams)
        for stream in streams:
            stream.open_settings()
