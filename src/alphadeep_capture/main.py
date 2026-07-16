import os
import time
import datetime
import base64
from pathlib import Path
import pygame
import cv2
import numpy as np

import threading
import requests
import concurrent.futures

from .config import load_config, save_config
from .camera import CameraManager
from .ui import Button, ConfirmDialog, CommentDialog, DetectionDialog, MessageDialog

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
        
        self.screen_width = 1600
        self.screen_height = 1000
        self.screen = pygame.display.set_mode(
            (self.screen_width, self.screen_height), 
            pygame.RESIZABLE)
        pygame.display.set_caption("AlphaDeep Capture")
        
        self.clock = pygame.time.Clock()
        self.fps = self.config.get("fps", 30)
        
        self.cam_manager = CameraManager(self.config.get("cameras", []))
        
        self.font_large = pygame.font.SysFont("Inter, Roboto, Arial", 42, bold=True)
        self.font_medium = pygame.font.SysFont("Inter, Roboto, Arial", 31)
        self.font_small = pygame.font.SysFont("Inter, Roboto, Arial", 21)
        
        self.current_sample_dir = None
        self.image_count = 0
        
        self.auto_inference = False
        self.last_auto_inference_time = 0
        self.active_dialog = None
        
        self.logo_img = None
        self.pending_detections = None
        self.pending_message = None
        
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
        self.buttons['new_sample'] = Button(0, 0, 10, 10, "New Sample", self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['capture'] = Button(0, 0, 10, 10, "Capture", self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['preview'] = Button(0, 0, 10, 10, "Preview Sample", self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['analyze'] = Button(0, 0, 10, 10, "Analyze", self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['auto_inference'] = Button(0, 0, 10, 10, "Auto-Inference", self.font_medium, BTN_BG, TEXT_COLOR, BTN_ACTIVE)
        self.buttons['auto_inference'].is_disabled = True
        self.buttons['comment'] = Button(0, 0, 10, 10, "Comment", self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['sync'] = Button(0, 0, 10, 10, "Sync (Cloud)", self.font_medium, BTN_BG, TEXT_COLOR, BTN_HOVER)
        self.buttons['sync'].is_disabled = True

    def layout_buttons(self, panel_rect, start_y):
        padding = 20
        btn_width = panel_rect.width - padding * 2
        btn_height = 60
        
        order = ['new_sample', 'capture', 'preview', 'analyze', 'auto_inference', 'comment', 'sync']
        for i, key in enumerate(order):
            y = start_y + i * (btn_height + 15)
            self.buttons[key].rect = pygame.Rect(panel_rect.x + padding, y, btn_width, btn_height)

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            elif event.type == pygame.VIDEORESIZE:
                self.screen_width = event.w
                self.screen_height = event.h
            elif event.type == pygame.KEYDOWN:
                if (event.key == pygame.K_f or event.key == pygame.K_F11) and not self.active_dialog:
                    pygame.display.toggle_fullscreen()
            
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
                        title_prefix="Detection Results"
                    )
                    self.active_dialog.type = 'detection'
                self.pending_detections = None
                continue
                
            if self.pending_message is not None:
                title, msg = self.pending_message
                self.active_dialog = MessageDialog(
                    500, 150, title, msg, self.font_medium, self.font_small
                )
                self.active_dialog.type = 'message'
                self.pending_message = None
                continue
            
            for key, btn in self.buttons.items():
                if btn.handle_event(event):
                    self.on_button_click(key)
        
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
        elif key == 'preview':
            self.preview_sample()
        elif key == 'analyze':
            self.analyze()
        elif key == 'auto_inference':
            if not self.auto_inference:
                self.active_dialog = ConfirmDialog(
                    500, 200, "Auto-Inference", 
                    "Are you sure? Will continuously send data.",
                    self.font_medium, self.font_small
                )
                self.active_dialog.type = 'auto_inference'
            else:
                self.auto_inference = False
                self.buttons['auto_inference'].is_active = False
        elif key == 'comment':
            self.add_comment()
        elif key == 'sync':
            self.sync()

    def handle_dialog_result(self, dialog):
        if dialog.type == 'auto_inference':
            if dialog.result:
                self.auto_inference = True
                self.buttons['auto_inference'].is_active = True
        elif dialog.type == 'comment':
            if dialog.result is not None:
                with open(self.current_sample_dir / "comment.txt", "w") as f:
                    f.write(dialog.result + "\n")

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
        print(f"Created new sample at {self.current_sample_dir}")

    def capture_sample(self):
        if not self.current_sample_dir:
            self.new_sample()
            
        frames = self.cam_manager.get_frames()
        ts = datetime.datetime.now().isoformat().replace(':', '-')
        captured = 0
        for i, frame in enumerate(frames):
            if frame is not None:
                bgr_frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
                filepath = self.current_sample_dir / f"cam{i}_{ts}.jpg"
                cv2.imwrite(str(filepath), bgr_frame)
                captured += 1
        self.image_count += captured
        print(f"Captured {captured} frames.")

    def preview_sample(self):
        if not self.current_sample_dir:
            print("No active sample to preview.")
            return
            
        image_paths = [str(p) for p in self.current_sample_dir.glob("*.jpg")]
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
                detections, self.font_medium, self.font_small, title_prefix="Preview"
            )
            self.active_dialog.type = 'preview'

    def analyze(self):
        if self.buttons['analyze'].is_disabled:
            return
            
        if not self.current_sample_dir:
            print("No sample to analyze.")
            return
            
        image_paths = [str(p) for p in self.current_sample_dir.glob("*.jpg")]
        if not image_paths:
            print("No images found in current sample.")
            return
            
        self.buttons['analyze'].text = "Please wait..."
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
                    
                img_resized = cv2.resize(img, (448, 448))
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
                        
                        if isinstance(data, list) and len(data) > 0:
                            result_dict = data[0]
                        elif isinstance(data, dict):
                            result_dict = data
                        else:
                            result_dict = {}
                            
                        objects = result_dict.get("objects", [])
                        if objects:
                            img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                            surf = pygame.surfarray.make_surface(np.rot90(img_rgb))
                            surf = pygame.transform.flip(surf, True, False)
                            return (surf, objects)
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
                self.pending_message = ("Limit Reached", "Alphadeep token limit reached.")
                return
                        
            # If auto inference is off, pop dialog. Otherwise, maybe just log for now to avoid spam.
            if not self.auto_inference:
                self.pending_detections = detections
            else:
                # For auto_inference we log silently or we could add it to a live camera overlay
                print(f"Auto-inference found {len(detections)} frames with detections.")
        finally:
            self.buttons['analyze'].text = "Analyze"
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
            500, 200, "Comment", initial_text,
            self.font_medium, self.font_small
        )
        self.active_dialog.type = 'comment'

    def sync(self):
        print("Syncing samples to cloud... (Placeholder)")

    def draw(self):
        self.screen.fill(BG_COLOR)
        
        # 80/20 Split
        left_width = int(self.screen_width * 0.8)
        right_width = self.screen_width - left_width
        
        # Draw Camera Grid
        self.draw_camera_grid(pygame.Rect(0, 0, left_width, self.screen_height))
        
        # Draw Right Panel
        panel_rect = pygame.Rect(left_width, 0, right_width, self.screen_height)
        pygame.draw.rect(self.screen, PANEL_COLOR, panel_rect)
        
        # Draw Logo and Text
        start_y = 20
        if self.logo_img:
            max_w = right_width - 40
            img_w, img_h = self.logo_img.get_size()
            if img_w > max_w:
                scale = max_w / img_w
                img_w = int(img_w * scale)
                img_h = int(img_h * scale)
                scaled_logo = pygame.transform.smoothscale(self.logo_img, (img_w, img_h))
            else:
                scaled_logo = self.logo_img
                
            logo_x = left_width + (right_width - img_w) // 2
            self.screen.blit(scaled_logo, (logo_x, start_y))
            start_y += img_h + 10
        else:
            logo_rect = pygame.Rect(left_width + 20, start_y, right_width - 40, 50)
            draw_gradient_text(self.screen, "AlphaDeep", self.font_large, logo_rect, (0, 191, 255), ACCENT_COLOR)
            start_y += 60
            
        # Draw Subtitles
        text1 = self.font_medium.render("AlphaDeep Capture", True, (255, 255, 255))
        text2 = self.font_small.render("For Internal Use only", True, (200, 200, 200))
        text3 = self.font_small.render("AlphaDeep Inc. DE, USA", True, (150, 150, 150))
        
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
        status_y = self.buttons['sync'].rect.bottom + 30
        if self.current_sample_dir:
            path_str = self.current_sample_dir.name
            info_str = f"{path_str} ({self.image_count} imgs)"
        else:
            info_str = "No active sample"
            
        text_surf = self.font_small.render(info_str, True, (200, 200, 200))
        if text_surf.get_width() > right_width - 40:
            text_surf = pygame.transform.smoothscale(text_surf, (right_width - 40, text_surf.get_height()))
        self.screen.blit(text_surf, (left_width + 20, status_y))

        if self.active_dialog:
            self.active_dialog.draw(self.screen)

        pygame.display.flip()

    def draw_camera_grid(self, rect):
        frames = self.cam_manager.get_frames()
        num_cams = len(frames)
        if num_cams == 0:
            return
            
        # 2x2 grid
        cell_w = rect.width // 2
        cell_h = rect.height // 2
        
        positions = [
            (rect.x, rect.y),
            (rect.x + cell_w, rect.y),
            (rect.x, rect.y + cell_h),
            (rect.x + cell_w, rect.y + cell_h)
        ]
        
        for i, frame in enumerate(frames):
            if i >= 4:
                break
            if frame is not None:
                # Transpose and flip for Pygame
                surf = pygame.surfarray.make_surface(np.rot90(frame))
                surf = pygame.transform.flip(surf, True, False)
                surf = pygame.transform.scale(surf, (cell_w - 4, cell_h - 4))
                self.screen.blit(surf, (positions[i][0] + 2, positions[i][1] + 2))
                
                # Draw label
                label = self.font_small.render(self.cam_manager.streams[i].name, True, (255, 255, 255))
                self.screen.blit(label, (positions[i][0] + 10, positions[i][1] + 10))
            else:
                # Draw placeholder if no frame
                pygame.draw.rect(self.screen, (20, 20, 20), (positions[i][0]+2, positions[i][1]+2, cell_w-4, cell_h-4))
                label = self.font_small.render(f"Waiting for {self.cam_manager.streams[i].name}...", True, (150, 150, 150))
                self.screen.blit(label, (positions[i][0] + 10, positions[i][1] + 10))

    def run(self):
        running = True
        while running:
            running = self.handle_events()
            
            # Auto Inference Logic
            if self.auto_inference:
                now = time.time()
                if now - self.last_auto_inference_time >= 1.0: # 1 FPS
                    self.capture_sample()
                    self.analyze()
                    self.last_auto_inference_time = now
            
            self.draw()
            self.clock.tick(self.fps)
            
        self.cam_manager.release()
        pygame.quit()

def main():
    app = AlphaDeepCaptureApp()
    app.run()

if __name__ == "__main__":
    main()
