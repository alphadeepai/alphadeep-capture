import os
import io
import math
import subprocess
import time
import datetime
import base64
from contextlib import ExitStack
from pathlib import Path
import pygame
import cv2
import numpy as np
import importlib.metadata

try:
    __version__ = importlib.metadata.version("alphadeep-capture")
except importlib.metadata.PackageNotFoundError:
    __version__ = "unknown"

import threading
import requests
import concurrent.futures

from .config import load_config, save_config, get_config_path
from .camera import CameraManager
from .i18n import get_translator
from .ui import Button, ConfirmDialog, CommentDialog, DetectionDialog, MessageDialog, ToastOverlay, CameraControlsOverlay

KEY_ALIASES = {
    "page_up": pygame.K_PAGEUP,
    "pageup": pygame.K_PAGEUP,
    "pgup": pygame.K_PAGEUP,
    "page_down": pygame.K_PAGEDOWN,
    "pagedown": pygame.K_PAGEDOWN,
    "pgdn": pygame.K_PAGEDOWN,
    "esc": pygame.K_ESCAPE,
    "enter": pygame.K_RETURN,
}


def resolve_key(key_name):
    if not key_name:
        return None
    raw = str(key_name).strip()
    if not raw:
        return None

    lower = raw.lower()
    if lower in KEY_ALIASES:
        return KEY_ALIASES[lower]

    for candidate in (lower, lower.replace("_", " ")):
        try:
            return pygame.key.key_code(candidate)
        except ValueError:
            pass

    upper = raw.upper()
    for attr in (f"K_{upper}", f"K_{upper.replace('_', '')}", f"K_{lower}"):
        if hasattr(pygame, attr):
            return getattr(pygame, attr)

    print(f"Warning: Unrecognized keybinding '{key_name}' in config.yaml")
    return None

# Colors
BG_COLOR = (30, 30, 30)
PANEL_COLOR = (45, 45, 45)
TEXT_COLOR = (240, 240, 240)
BTN_BG = (60, 60, 60)
BTN_HOVER = (90, 90, 90)
BTN_ACTIVE = (0, 120, 215)
ACCENT_COLOR = (138, 43, 226) # Purple-ish

def draw_gradient_text(surface, text, font, rect, color1, color2):
    # Simple gradient approach
    text_surf = font.render(text, True, (255, 255, 255))
    gradient = pygame.Surface(text_surf.get_size())
    w = gradient.get_width()
    if w == 0:
        return
    for x in range(w):
        c = (
            int(color1[0] + (color2[0] - color1[0]) * x / w),
            int(color1[1] + (color2[1] - color1[1]) * x / w),
            int(color1[2] + (color2[2] - color1[2]) * x / w),
        )
        pygame.draw.line(gradient, c, (x, 0), (x, gradient.get_height()))
    text_surf.blit(gradient, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    surface.blit(text_surf, rect)


class AlphaDeepCaptureApp:
    def __init__(self):
        pygame.init()
        self.config = load_config()
        self.tr = get_translator(self.config.get("language", "en"))
        import pprint
        print("Starting with configuration:")
        pprint.pprint(self.config)
        
        self.fullscreen = bool(self.config.get("fullscreen", False))
        if self.fullscreen:
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            self.screen_width, self.screen_height = self.screen.get_size()
        else:
            self.screen_width = 1600
            self.screen_height = 1000
            self.screen = pygame.display.set_mode(
                (self.screen_width, self.screen_height), 
                pygame.RESIZABLE)
        pygame.display.set_caption(f"AlphaDeep Capture v{__version__}")
        
        self.clock = pygame.time.Clock()
        self.fps = self.config.get("fps", 30)
        
        cap_res = self.config.get("capture_resolution", [640, 480])
        self.cam_manager = CameraManager(
            self.config.get("cameras", []),
            capture_resolution=tuple(cap_res),
            fps=self.fps
        )
        
        self.font_large = pygame.font.SysFont("Inter, Roboto, DejaVu Sans, Arial", 42, bold=True)
        self.font_medium = pygame.font.SysFont("Inter, Roboto, DejaVu Sans, Arial", 31)
        self.font_small = pygame.font.SysFont("Inter, Roboto, DejaVu Sans, Arial", 21)
        
        self.current_sample_dir = None
        self.image_count = 0
        self.current_comment = ""
        self.current_class_index = -1
        
        self.auto_capture_active = False
        self.auto_capture_end_time = 0
        self.last_auto_capture_time = 0
        self.auto_capture_period = 0
        self.auto_capture_remaining = 0.0

        self.focused_camera_index = None
        self.camera_cell_rects = []
        self.camera_controls_overlay = None

        ac_cfg = self.config.get("autocapture", {})
        countdown_size = max(24, int(ac_cfg.get("countdown_font_size", 120)))
        self.countdown_font = pygame.font.SysFont(
            "JetBrains Mono, DejaVu Sans Mono, Liberation Mono, Consolas, Courier New, monospace",
            countdown_size,
            bold=True,
        )
        
        toast_cfg = self.config.get("toast", {})
        self.toast = ToastOverlay(
            default_duration=float(toast_cfg.get("duration", 0.5)),
            font_size=int(toast_cfg.get("font_size", 240)),
        )
        
        kb_cfg = self.config.get("keybindings", {})
        self.key_auto_capture = resolve_key(kb_cfg.get("auto_capture", "PAGE_DOWN"))
        self.key_cycle_class = resolve_key(kb_cfg.get("cycle_class", "PAGE_UP"))
        
        self.active_dialog = None
        
        self.logo_img = None
        self.pending_detections = None
        self.pending_message = None
        self.pending_toast = None

        self.upload_lock = threading.Lock()
        self.upload_in_flight = 0
        self.upload_executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="alphadeep-upload"
        )
        self.comment_upload_executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="alphadeep-comment-upload"
        )
        
        for path in [Path("logo.png"), Path(__file__).parent / "logo.png"]:
            if path.exists():
                try:
                    self.logo_img = pygame.image.load(str(path)).convert_alpha()
                    pygame.display.set_icon(self.logo_img)
                    break
                except Exception as e:
                    print(f"Failed to load logo: {e}")
                    
        self.buttons = {}
        self.create_buttons()
        
    def create_buttons(self):
        self.buttons['new_sample'] = Button(0, 0, 10, 10, self.tr("btn_new_sample"), self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['capture'] = Button(0, 0, 10, 10, self.tr("btn_capture"), self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['auto_capture'] = Button(0, 0, 10, 10, self.tr("btn_auto_capture"), self.font_medium, BTN_BG, TEXT_COLOR, BTN_ACTIVE)
        self.buttons['preview'] = Button(0, 0, 10, 10, self.tr("btn_preview"), self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['analyze'] = Button(0, 0, 10, 10, self.tr("btn_analyze"), self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['comment'] = Button(0, 0, 10, 10, self.tr("btn_comment"), self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['reset_cameras'] = Button(0, 0, 10, 10, self.tr("btn_reset_cameras"), self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['config'] = Button(0, 0, 10, 10, self.tr("btn_config"), self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['restart'] = Button(0, 0, 10, 10, self.tr("btn_restart"), self.font_medium, (110, 35, 35), TEXT_COLOR, (175, 45, 45))

    def layout_buttons(self, panel_rect, start_y):
        padding = 20
        btn_width = panel_rect.width - padding * 2
        order = ['new_sample', 'capture', 'auto_capture', 'preview', 'analyze', 'comment', 'reset_cameras', 'config', 'restart']
        gap = 12
        avail_h = max(200, panel_rect.height - start_y - 110)
        btn_height = min(56, max(32, (avail_h - gap * (len(order) - 1)) // len(order)))

        for i, key in enumerate(order):
            y = start_y + i * (btn_height + gap)
            self.buttons[key].rect = pygame.Rect(panel_rect.x + padding, y, btn_width, btn_height)

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            elif event.type == pygame.VIDEORESIZE:
                self.screen_width = event.w
                self.screen_height = event.h
            elif event.type == pygame.KEYDOWN:
                if self.config.get("debug", False):
                    print(
                        f"[DEBUG] Key pressed: name={pygame.key.name(event.key)!r}, "
                        f"key={event.key}, unicode={event.unicode!r}"
                    )
                if not self.active_dialog:
                    if event.key == pygame.K_ESCAPE and self.focused_camera_index is not None:
                        self._close_camera_focus()
                    elif event.key == pygame.K_f or event.key == pygame.K_F11:
                        pygame.display.toggle_fullscreen()
                        self.screen_width, self.screen_height = self.screen.get_size()
                    elif self.key_auto_capture is not None and event.key == self.key_auto_capture:
                        self.start_auto_capture()
                    elif self.key_cycle_class is not None and event.key == self.key_cycle_class:
                        self.cycle_class()
            
            if self.active_dialog:
                self.active_dialog.handle_event(event)
                if self.active_dialog.resolved:
                    self.handle_dialog_result(self.active_dialog)
                    self.active_dialog = None
                continue
            
            # Check for pending detections from thread
            if self.pending_detections is not None:
                if self.pending_detections:
                    self.active_dialog = DetectionDialog(
                        int(self.screen_width * 0.8), int(self.screen_height * 0.8),
                        self.pending_detections, self.font_medium, self.font_small,
                        title_prefix=self.tr("dlg_detection_prefix"), tr=self.tr
                    )
                    self.active_dialog.type = 'detection'
                self.pending_detections = None
                continue
                
            if self.pending_message is not None:
                title, msg = self.pending_message
                self.active_dialog = MessageDialog(
                    500, 150, title, msg, self.font_medium, self.font_small, tr=self.tr
                )
                self.active_dialog.type = 'message'
                self.pending_message = None
                continue
            
            if self.focused_camera_index is not None and self.camera_controls_overlay is not None:
                if self.camera_controls_overlay.handle_event(event):
                    continue

            clicked_button = False
            for key, btn in self.buttons.items():
                if btn.handle_event(event):
                    self.on_button_click(key)
                    clicked_button = True
                    break

            if not clicked_button and event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for cam_idx, cell_rect in self.camera_cell_rects:
                    if cell_rect.collidepoint(event.pos):
                        if self.focused_camera_index == cam_idx:
                            self._close_camera_focus()
                        else:
                            self._focus_camera(cam_idx)
                        break
        
        if self.pending_toast is not None:
            toast_msg, toast_lvl = self.pending_toast
            self.pending_toast = None
            self.toast.show(toast_msg, level=toast_lvl)

        if not self.active_dialog:
            mouse_pos = pygame.mouse.get_pos()
            for btn in self.buttons.values():
                btn.update(mouse_pos)
            
        return True

    def on_button_click(self, key):
        if key == 'new_sample':
            self.new_sample()
        elif key == 'capture':
            self.capture_sample()
        elif key == 'auto_capture':
            self.start_auto_capture()
        elif key == 'preview':
            self.preview_sample()
        elif key == 'analyze':
            self.analyze()
        elif key == 'comment':
            self.add_comment()
        elif key == 'reset_cameras':
            self.reset_cameras()
        elif key == 'config':
            self.open_config()
        elif key == 'restart':
            self.request_restart()

    def reset_cameras(self):
        if self.buttons['reset_cameras'].is_disabled:
            return
        self.buttons['reset_cameras'].text = self.tr("btn_resetting")
        self.buttons['reset_cameras'].is_disabled = True
        self.toast.show(self.tr("toast_resetting_cameras"), level="info", duration=1.5)
        t = threading.Thread(target=self._reset_cameras_thread, daemon=True)
        t.start()

    def _reset_cameras_thread(self):
        try:
            usb_reset_cmd = self.config.get("camera_reset_cmd", "")
            self.cam_manager.reset_cameras(usb_reset_cmd=usb_reset_cmd or None)
            self.pending_toast = (self.tr("toast_cameras_reset"), "success")
        except Exception as e:
            print(f"Camera reset failed: {e}")
            self.pending_toast = (self.tr("toast_camera_reset_failed"), "error")
        finally:
            self.buttons['reset_cameras'].text = self.tr("btn_reset_cameras")
            self.buttons['reset_cameras'].is_disabled = False

    def _focus_camera(self, cam_idx):
        stream = self.cam_manager.get_stream(cam_idx)
        if stream is None:
            return
        self.focused_camera_index = cam_idx
        controls = stream.query_controls()

        def on_change(key, value):
            s = self.cam_manager.get_stream(cam_idx)
            if s is not None:
                s.set_control(key, value)

        def on_save(values):
            cams = self.config.get("cameras", [])
            if 0 <= cam_idx < len(cams):
                cams[cam_idx].update(values)
                if 0 <= cam_idx < len(self.cam_manager.config_cameras):
                    self.cam_manager.config_cameras[cam_idx].update(values)
                save_config(self.config)
                self.toast.show(self.tr("toast_camera_config_saved"), level="success")

        self.camera_controls_overlay = CameraControlsOverlay(
            stream.name,
            controls,
            self.font_medium,
            self.font_small,
            on_change=on_change,
            on_save=on_save,
            on_close=self._close_camera_focus,
            tr=self.tr,
        )

    def _close_camera_focus(self):
        self.focused_camera_index = None
        self.camera_controls_overlay = None

    def open_config(self):
        config_path = get_config_path()
        try:
            subprocess.Popen(["xdg-open", str(config_path)])
        except Exception as e:
            print(f"Failed to open config file {config_path}: {e}")
            self.toast.show(self.tr("toast_config_open_failed"), level="error")

    def request_restart(self):
        self.active_dialog = ConfirmDialog(
            580, 180, self.tr("dlg_restart_title"),
            self.tr("dlg_restart_msg"),
            self.font_medium, self.font_small, tr=self.tr
        )
        self.active_dialog.type = 'restart'

    def handle_dialog_result(self, dialog):
        if dialog.type == 'comment':
            if dialog.result is not None:
                comment_text = dialog.result.strip()
                self._save_and_upload_comment(dialog.result)
                self.current_comment = comment_text
                classes = self.get_cycle_classes()
                self.current_class_index = classes.index(comment_text) if comment_text in classes else -1
        elif dialog.type == 'restart':
            if dialog.result is True:
                print("Rebooting machine via systemctl reboot...")
                self.cam_manager.release()
                try:
                    subprocess.Popen(["systemctl", "reboot"])
                except Exception as e:
                    print(f"Failed to reboot machine: {e}")
                    self.toast.show(self.tr("toast_reboot_failed"), level="error")

    def get_base_dir(self):
        d = Path(self.config.get("samples_dir", str(Path.home() / "alphadeep_samples")))
        d.mkdir(parents=True, exist_ok=True)
        return d

    def new_sample(self):
        base = self.get_base_dir()
        ts = datetime.datetime.now().isoformat().replace(':', '-')
        self.current_sample_dir = base / f"sample_{ts}"
        self.current_sample_dir.mkdir(parents=True, exist_ok=True)
        self.image_count = 0
        self.current_comment = ""
        self.current_class_index = -1
        print(f"Created new sample at {self.current_sample_dir}")

    def capture_sample(self):
        if not self.current_sample_dir:
            self.new_sample()
            
        frames = self.cam_manager.get_frames()
        captured = 0
        saved_for_upload = []
        upload_full_res = bool(self.config.get("alphadeep_upload_full_res", False))
        now_str = datetime.datetime.now().isoformat().replace(":", "-")
        for i, frame in enumerate(frames):
            if frame is not None:
                # frame is RGB, cv2 needs BGR for saving
                frame_bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
                filepath = self.current_sample_dir / f"cam{i}_{now_str}.jpg"
                
                cam_cfg = self.config.get("cameras", [])
                save_full = False
                if i < len(cam_cfg):
                    save_full = cam_cfg[i].get("save_full_res", False)
                    
                cap_res = self.config.get("capture_resolution", [640, 480])
                cap_w, cap_h = cap_res[0], cap_res[1]
                
                full_filepath = None
                if save_full:
                    print(frame_bgr.shape)
                    full_filepath = self.current_sample_dir / f"cam{i}_{now_str}_full.jpg"
                    cv2.imwrite(str(full_filepath), frame_bgr)
                    
                # save the standard downscaled image
                resized = cv2.resize(frame_bgr, (cap_w, cap_h))
                cv2.imwrite(str(filepath), resized)

                upload_target = full_filepath if (upload_full_res and full_filepath is not None) else filepath
                saved_for_upload.append((f"{self.current_sample_dir.name}_{upload_target.name}", upload_target))
                captured += 1
                
        self.image_count += captured
        print(f"Captured {captured} frames.")
        with self.cam_manager.lock:
            streams_snapshot = list(self.cam_manager.streams)
        for i, stream in enumerate(streams_snapshot):
            if stream.cap is not None and stream.cap.isOpened():
                w = int(stream.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                h = int(stream.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                fps = stream.cap.get(cv2.CAP_PROP_FPS)
                print(f"  Camera {i} ({stream.name}): {w}x{h} @ {fps} FPS")

        if saved_for_upload and self.config.get("alphadeep_auto_upload", False):
            self._enqueue_upload(saved_for_upload)

    def _enqueue_upload(self, file_entries):
        session = self.config.get("alphadeep_session", "")
        api_key = self.config.get("alphadeep_api_key", "")
        if not session or not api_key:
            print("Auto-upload skipped: alphadeep_session and alphadeep_api_key must be configured.")
            return

        with self.upload_lock:
            self.upload_in_flight += 1
        self.upload_executor.submit(self._upload_files_worker, file_entries, session, api_key)

    def _handle_upload_response(self, resp, item_desc, session):
        debug = self.config.get("debug", False)
        if debug:
            print(f"[DEBUG] Upload response ({item_desc}): Status {resp.status_code}")
            print(f"[DEBUG] Upload body: {resp.text}")

        if resp.status_code == 200:
            print(f"Uploaded {item_desc} to session {session}.")
        elif resp.status_code == 401:
            print("Upload failed (401 Unauthorized): invalid or missing API key.")
            self.pending_toast = (self.tr("toast_upload_invalid_key"), "error")
        elif resp.status_code == 403:
            print(f"Upload failed (403 Forbidden): token does not own session '{session}'.")
            self.pending_toast = (self.tr("toast_upload_forbidden"), "error")
        elif resp.status_code == 404:
            print(f"Upload failed (404 Not Found): session '{session}' not found.")
            self.pending_toast = (self.tr("toast_upload_not_found"), "error")
        elif resp.status_code == 400:
            print(f"Upload failed (400 Bad Request): {resp.text}")
            self.pending_toast = (self.tr("toast_upload_bad_request"), "error")
        else:
            print(f"Upload failed with status {resp.status_code}: {resp.text}")
            self.pending_toast = (self.tr("toast_upload_error_code", code=resp.status_code), "error")

    def _upload_files_worker(self, file_entries, session, api_key):
        url = f"https://agent.alphadeep.ai/api/v1/sessions/{session}/upload"
        headers = {"Authorization": f"Bearer {api_key}"}

        try:
            with ExitStack() as stack:
                files = [
                    ("files", (upload_name, stack.enter_context(open(path, "rb")), "image/jpeg"))
                    for upload_name, path in file_entries
                ]
                resp = requests.post(url, headers=headers, files=files, timeout=30)

            self._handle_upload_response(resp, f"{len(file_entries)} image(s)", session)
        except Exception as e:
            print(f"Upload error: {e}")
            self.pending_toast = (self.tr("toast_upload_failed"), "error")
        finally:
            with self.upload_lock:
                self.upload_in_flight = max(0, self.upload_in_flight - 1)

    def _save_and_upload_comment(self, comment_text: str):
        if not self.current_sample_dir:
            return
        content = comment_text + "\n"
        with open(self.current_sample_dir / "comment.txt", "w") as f:
            f.write(content)

        if self.config.get("alphadeep_auto_upload", False):
            session = self.config.get("alphadeep_session", "")
            api_key = self.config.get("alphadeep_api_key", "")
            if not session or not api_key:
                print("Auto-upload skipped: alphadeep_session and alphadeep_api_key must be configured.")
                return
            upload_name = f"{self.current_sample_dir.name}_comment.txt"
            with self.upload_lock:
                self.upload_in_flight += 1
            self.comment_upload_executor.submit(
                self._upload_comment_worker, upload_name, content.encode("utf-8"), session, api_key
            )

    def _upload_comment_worker(self, upload_name, content_bytes, session, api_key):
        url = f"https://agent.alphadeep.ai/api/v1/sessions/{session}/upload"
        headers = {"Authorization": f"Bearer {api_key}"}

        try:
            files = [("files", (upload_name, io.BytesIO(content_bytes), "text/plain"))]
            resp = requests.post(url, headers=headers, files=files, timeout=30)
            self._handle_upload_response(resp, upload_name, session)
        except Exception as e:
            print(f"Comment upload error: {e}")
            self.pending_toast = (self.tr("toast_upload_failed"), "error")
        finally:
            with self.upload_lock:
                self.upload_in_flight = max(0, self.upload_in_flight - 1)

    def get_cycle_classes(self):
        configured = self.config.get("alphadeep_classes", [])
        if not configured:
            return []
        classes = [str(c) for c in configured]
        if "UNKNOWN" not in classes:
            classes.append("UNKNOWN")
        return classes

    def _get_class_toast_color(self, class_name: str):
        class_colors = self.config.get("alphadeep_classes_colors") or {}
        if isinstance(class_colors, dict) and class_name in class_colors:
            return class_colors[class_name]
        return "warning" if class_name == "UNKNOWN" else "info"

    def cycle_class(self):
        classes = self.get_cycle_classes()
        if not classes:
            return

        if not self.current_sample_dir:
            self.toast.show(self.tr("toast_no_active_sample"), level="warning")
            return

        self.current_class_index = (self.current_class_index + 1) % len(classes)
        selected_class = classes[self.current_class_index]

        self._save_and_upload_comment(selected_class)

        self.current_comment = selected_class
        level = self._get_class_toast_color(selected_class)
        self.toast.show(selected_class, level=level)
        print(f"Selected class '{selected_class}' written to {self.current_sample_dir / 'comment.txt'}")

    def start_auto_capture(self):
        if self.auto_capture_active:
            return

        ac_config = self.config.get("autocapture", {})
        if ac_config.get("new_sample_on_start", True) or not self.current_sample_dir:
            self.new_sample()

        length = float(ac_config.get("length", 2.0))
        self.auto_capture_period = float(ac_config.get("period", 0.5))
        
        self.auto_capture_end_time = time.time() + length
        self.auto_capture_remaining = length
        self.last_auto_capture_time = 0 # Force immediate first capture
        self.auto_capture_active = True
        
        self.buttons['capture'].is_disabled = True
        self.buttons['auto_capture'].is_disabled = True
        self.buttons['auto_capture'].override_bg_color = (200, 25, 25)
        self.buttons['auto_capture'].override_text_color = (255, 255, 255)
        self.toast.show(self.tr("toast_autocapture_start"), level="info")

    def preview_sample(self):
        if not self.current_sample_dir:
            print("No active sample to preview.")
            return
            
        image_paths = [str(p) for p in self.current_sample_dir.glob("*.jpg") if not p.name.endswith("_full.jpg")]
        if not image_paths:
            print("No images found in current sample.")
            return
            
        detections = []
        for p in image_paths:
            img = cv2.imread(p)
            if img is not None:
                img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                surf = pygame.surfarray.make_surface(np.rot90(img_rgb))
                surf = pygame.transform.flip(surf, True, False)
                detections.append((surf, []))
                
        if detections:
            self.active_dialog = DetectionDialog(
                int(self.screen_width * 0.8), int(self.screen_height * 0.8),
                detections, self.font_medium, self.font_small,
                title_prefix=self.tr("dlg_preview_prefix"), tr=self.tr
            )
            self.active_dialog.type = 'preview'

    def analyze(self):
        if self.buttons['analyze'].is_disabled:
            return
            
        if not self.current_sample_dir:
            print("No sample to analyze.")
            return
            
        image_paths = [str(p) for p in self.current_sample_dir.glob("*.jpg") if not p.name.endswith("_full.jpg")]
        if not image_paths:
            print("No images found in current sample.")
            return
            
        self.buttons['analyze'].text = self.tr("btn_please_wait")
        self.buttons['analyze'].is_disabled = True
            
        print(f"Starting analysis of {len(image_paths)} images...")
        t = threading.Thread(target=self._analyze_thread_func, args=(image_paths,), daemon=True)
        t.start()
        
    def _analyze_thread_func(self, image_paths):
        try:
            session = self.config.get("alphadeep_session", "")
            adapter = self.config.get("alphadeep_adapter", "zero_adapter")
            task = self.config.get("alphadeep_task", "")
            api_key = self.config.get("alphadeep_api_key", "")
            classes = self.config.get("alphadeep_classes", [])
            workers = self.config.get("alphadeep_workers", 4)
            debug = self.config.get("debug", False)
            
            if not session or not task or not api_key:
                print("API configuration missing. Please set alphadeep_session, alphadeep_task, and alphadeep_api_key in config.yaml.")
                return
                
            if debug:
                print(f"[DEBUG] Analyze triggered for {len(image_paths)} images.")
                print(f"[DEBUG] Session: {session}, Task: {task}, Classes: {classes}")
            
            url = f"https://agent.alphadeep.ai/api/v1/serve/{session}/{adapter}?task={task}"
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            
            def process_image(p):
                img = cv2.imread(p)
                if img is None:
                    return None
                    
                res = self.config.get("alphadeep_resolution", 448)
                if res not in [224, 448, 896]:
                    res = 448
                    
                img_resized = cv2.resize(img, (res, res))
                _, buffer = cv2.imencode('.jpg', img_resized)
                b64 = base64.b64encode(buffer).decode('utf-8')
                
                payload = {
                    "image": b64,
                    "classes": classes
                }
                
                try:
                    resp = requests.post(url, json=payload, headers=headers, timeout=5)
                    
                    if debug:
                        print(f"[DEBUG] API Response for {p}: Status {resp.status_code}")
                        print(f"[DEBUG] Body: {resp.text}")
                        
                    if resp.status_code == 200:
                        data = resp.json()
                        
                        import json
                        from pathlib import Path
                        out_path = Path(p).with_name(f"{Path(p).stem}.{task}.json")
                        with open(out_path, "w") as f:
                            json.dump(data, f, indent=2)
                        
                        if isinstance(data, list) and len(data) > 0:
                            result_dict = data[0]
                        elif isinstance(data, dict):
                            result_dict = data
                        else:
                            result_dict = {}
                            
                        objects = result_dict.get("objects", [])
                        pred_classes = result_dict.get("classes", [])
                        ocr_text = result_dict.get("ocr", "")
                        caption_text = result_dict.get("caption", "")
                        if objects or pred_classes or ocr_text or caption_text:
                            img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                            surf = pygame.surfarray.make_surface(np.rot90(img_rgb))
                            surf = pygame.transform.flip(surf, True, False)
                            return (surf, result_dict)
                    elif resp.status_code == 429:
                        return 429
                    else:
                        print(f"API returned non-200 status code: {resp.status_code} for {p}")
                except Exception as e:
                    print(f"API Error for {p}: {e}")
                return None

            detections = []
            hit_limit = False
            
            # Avoid ValueError by ensuring max_workers > 0
            max_workers = max(1, min(workers, len(image_paths)))
            
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
                # executor.map maintains the original order of image_paths
                results = executor.map(process_image, image_paths)
                for res in results:
                    if res == 429:
                        hit_limit = True
                    elif res is not None:
                        detections.append(res)
                        
            if hit_limit:
                self.pending_message = (self.tr("dlg_limit_title"), self.tr("dlg_limit_msg"))
                return

            if not detections:
                self.pending_message = (self.tr("dlg_analysis_title"), self.tr("dlg_analysis_empty"))
                return

            self.pending_detections = detections
        finally:
            self.buttons['analyze'].text = self.tr("btn_analyze")
            self.buttons['analyze'].is_disabled = False

    def add_comment(self):
        if not self.current_sample_dir:
            print("No active sample.")
            return
            
        initial_text = ""
        comment_file = self.current_sample_dir / "comment.txt"
        if comment_file.exists():
            with open(comment_file, "r") as f:
                initial_text = f.read().strip()
                
        self.active_dialog = CommentDialog(
            500, 200, self.tr("dlg_comment_title"), initial_text,
            self.font_medium, self.font_small, tr=self.tr
        )
        self.active_dialog.type = 'comment'

    @staticmethod
    def _fit_surface(surf, max_w):
        max_w = max(1, int(max_w))
        if surf.get_width() > max_w:
            scale = max_w / surf.get_width()
            return pygame.transform.smoothscale(
                surf, (max_w, max(1, int(surf.get_height() * scale)))
            )
        return surf

    def draw(self):
        self.screen.fill(BG_COLOR)
        
        # 80/20 Split
        left_width = int(self.screen_width * 0.8)
        right_width = self.screen_width - left_width
        
        # Camera Grid
        cam_area_rect = pygame.Rect(0, 0, left_width, self.screen_height)
        self.draw_camera_grid(cam_area_rect)
        if self.focused_camera_index is not None and self.camera_controls_overlay is not None:
            self.camera_controls_overlay.draw(self.screen, cam_area_rect)
        
        # Draw Right Panel (clipped so nothing can bleed onto the camera canvas)
        panel_rect = pygame.Rect(left_width, 0, right_width, self.screen_height)
        pygame.draw.rect(self.screen, PANEL_COLOR, panel_rect)
        self.screen.set_clip(panel_rect)

        max_text_w = max(20, right_width - 24)
        
        # Draw Logo and Text
        start_y = 20
        if self.logo_img:
            max_w = max(24, min(right_width - 40, int(right_width * 0.55)))
            img_w, img_h = self.logo_img.get_size()
            if img_w > max_w:
                scale = max_w / max(1, img_w)
                img_w = max(1, int(img_w * scale))
                img_h = max(1, int(img_h * scale))
                scaled_logo = pygame.transform.smoothscale(self.logo_img, (img_w, img_h))
            else:
                scaled_logo = self.logo_img
                
            logo_x = left_width + (right_width - img_w) // 2
            self.screen.blit(scaled_logo, (logo_x, start_y))
            start_y += img_h + 10
        else:
            logo_rect = pygame.Rect(left_width + 12, start_y, max_text_w, 50)
            draw_gradient_text(self.screen, "AlphaDeep", self.font_large, logo_rect, (0, 191, 255), ACCENT_COLOR)
            start_y += 60
            
        # Draw Subtitles (proportionally scaled to fit narrow panels)
        text1 = self._fit_surface(self.font_medium.render("AlphaDeep Capture", True, (255, 255, 255)), max_text_w)
        text2 = self._fit_surface(self.font_small.render("For Internal Use only", True, (200, 200, 200)), max_text_w)
        text3 = self._fit_surface(self.font_small.render("AlphaDeep Inc. DE, USA", True, (150, 150, 150)), max_text_w)
        
        self.screen.blit(text1, (left_width + (right_width - text1.get_width()) // 2, start_y))
        start_y += text1.get_height() + 5
        self.screen.blit(text2, (left_width + (right_width - text2.get_width()) // 2, start_y))
        start_y += text2.get_height() + 5
        self.screen.blit(text3, (left_width + (right_width - text3.get_width()) // 2, start_y))
        start_y += text3.get_height() + 20
        
        # Layout and draw buttons
        self.layout_buttons(panel_rect, start_y)
        for btn in self.buttons.values():
            btn.draw(self.screen)
            
        # Status Text
        status_y = self.buttons['restart'].rect.bottom + 20
        if self.current_sample_dir:
            path_str = self.current_sample_dir.name
            info_str = self.tr("status_sample_info", name=path_str, count=self.image_count)
        else:
            info_str = self.tr("status_no_sample")
            
        text_surf = self._fit_surface(self.font_small.render(info_str, True, (200, 200, 200)), max_text_w)
        self.screen.blit(text_surf, (left_width + 12, status_y))

        # Persistent Class / Comment label
        comment_y = status_y + text_surf.get_height() + 10
        if self.current_comment:
            comment_str = self.tr("status_class", value=self.current_comment)
            comment_color = (255, 215, 0) if self.current_comment == "UNKNOWN" else (120, 220, 255)
        else:
            comment_str = self.tr("status_class", value="-")
            comment_color = (150, 150, 150)
        comment_surf = self._fit_surface(self.font_medium.render(comment_str, True, comment_color), max_text_w)
        self.screen.blit(comment_surf, (left_width + 12, comment_y))

        with self.upload_lock:
            uploading = self.upload_in_flight > 0
        if uploading:
            upload_y = comment_y + comment_surf.get_height() + 6
            upload_surf = self._fit_surface(
                self.font_small.render(self.tr("status_uploading"), True, (120, 190, 255)), max_text_w
            )
            self.screen.blit(upload_surf, (left_width + 12, upload_y))

        self.screen.set_clip(None)

        # Bottom-left large auto-capture countdown overlay
        if self.auto_capture_active and self.config.get("autocapture", {}).get("show_countdown_overlay", True):
            cd_text = f"{self.auto_capture_remaining:.1f}S"
            cd_surf = self.countdown_font.render(cd_text, True, (255, 255, 255))
            pad_x, pad_y = 28, 16
            box_w = cd_surf.get_width() + pad_x * 2
            box_h = cd_surf.get_height() + pad_y * 2
            box_surf = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
            box_surf.fill((200, 25, 25, 230))
            box_surf.blit(cd_surf, (pad_x, pad_y))
            self.screen.blit(box_surf, (20, self.screen_height - box_h - 20))

        if self.active_dialog:
            self.active_dialog.draw(self.screen)

        self.toast.draw(self.screen)

        pygame.display.flip()

    def _draw_camera_cell(self, cam_name, frame, cell_rect, focused=False):
        x, y, cell_width, cell_height = cell_rect.x, cell_rect.y, cell_rect.width, cell_rect.height
        label_text = self.tr("cam_focus_hint", name=cam_name) if focused else cam_name

        if frame is not None:
            # Transpose and flip for Pygame
            surf = pygame.surfarray.make_surface(np.rot90(frame))
            surf = pygame.transform.flip(surf, True, False)

            # Preserve aspect ratio
            img_w, img_h = surf.get_size()
            scale = min(cell_width / max(1, img_w), cell_height / max(1, img_h))
            new_w = int(img_w * scale)
            new_h = int(img_h * scale)

            surf = pygame.transform.smoothscale(surf, (new_w, new_h))

            # Center inside the cell
            draw_x = x + (cell_width - new_w) // 2
            draw_y = y + (cell_height - new_h) // 2

            self.screen.blit(surf, (draw_x, draw_y))

            # Draw label
            label = self.font_small.render(label_text, True, (255, 255, 255))
            self.screen.blit(label, (x + 10, y + 10))
        else:
            # Draw placeholder if no frame
            pygame.draw.rect(self.screen, (20, 20, 20), (x + 2, y + 2, max(1, cell_width - 4), max(1, cell_height - 4)))
            wait_text = self.tr("cam_waiting", label=label_text)
            label = self.font_small.render(wait_text, True, (150, 150, 150))
            self.screen.blit(label, (x + 10, y + 10))

    def draw_camera_grid(self, rect):
        cam_frames = self.cam_manager.get_frames_with_names()
        num_cams = len(cam_frames)
        self.camera_cell_rects = []
        if num_cams == 0:
            return

        if self.focused_camera_index is not None:
            if 0 <= self.focused_camera_index < num_cams:
                cam_name, frame = cam_frames[self.focused_camera_index]
                self.camera_cell_rects.append((self.focused_camera_index, rect))
                self._draw_camera_cell(cam_name, frame, rect, focused=True)
                return
            self.focused_camera_index = None

        # Dynamic grid supporting any number of cameras
        cols = math.ceil(math.sqrt(num_cams))
        rows = math.ceil(num_cams / cols)
        cell_width = rect.width // cols
        cell_height = rect.height // rows

        for i, (cam_name, frame) in enumerate(cam_frames):
            col = i % cols
            row = i // cols
            cell_rect = pygame.Rect(
                rect.x + col * cell_width,
                rect.y + row * cell_height,
                cell_width,
                cell_height,
            )
            self.camera_cell_rects.append((i, cell_rect))
            self._draw_camera_cell(cam_name, frame, cell_rect, focused=False)

    def run(self):
        running = True
        while running:
            running = self.handle_events()
            
            if self.auto_capture_active:
                now = time.time()
                remaining = max(0.0, self.auto_capture_end_time - now)
                self.auto_capture_remaining = remaining
                
                if remaining > 0:
                    self.buttons['auto_capture'].text = self.tr("btn_capturing", remaining=remaining)
                    if now - self.last_auto_capture_time >= self.auto_capture_period:
                        self.capture_sample()
                        self.last_auto_capture_time = now
                else:
                    self.auto_capture_active = False
                    self.auto_capture_remaining = 0.0
                    self.buttons['auto_capture'].text = self.tr("btn_auto_capture")
                    self.buttons['capture'].is_disabled = False
                    self.buttons['auto_capture'].is_disabled = False
                    self.buttons['auto_capture'].override_bg_color = None
                    self.buttons['auto_capture'].override_text_color = None
                    self.toast.show(self.tr("toast_autocapture_done"), level="success")
            
            self.draw()
            self.clock.tick(self.fps)
            
        self.upload_executor.shutdown(wait=False)
        self.comment_upload_executor.shutdown(wait=False)
        self.cam_manager.release()
        pygame.quit()

def main():
    app = AlphaDeepCaptureApp()
    app.run()

if __name__ == "__main__":
    main()
