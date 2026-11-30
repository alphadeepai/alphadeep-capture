import pygame
import base64
import io
import time

from .i18n import get_translator


# High-contrast presets: (bg_rgb, text_rgb)
TOAST_PRESETS = {
    "info": ((0, 102, 204), (255, 255, 255)),
    "warning": ((245, 180, 0), (15, 15, 15)),
    "error": ((200, 25, 25), (255, 255, 255)),
    "success": ((20, 150, 55), (255, 255, 255)),
}


def resolve_toast_colors(level_or_color) -> tuple:
    """Resolve a preset name ('info'/'warning'/'error'/'success'), '#RRGGBB', or [r,g,b] into (bg_rgb, text_rgb)."""
    if isinstance(level_or_color, str):
        key = level_or_color.strip().lower()
        if key in TOAST_PRESETS:
            return TOAST_PRESETS[key]
        if key.startswith("#") and len(key) == 7:
            try:
                r = int(key[1:3], 16)
                g = int(key[3:5], 16)
                b = int(key[5:7], 16)
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                text_rgb = (15, 15, 15) if lum > 150 else (255, 255, 255)
                return ((r, g, b), text_rgb)
            except ValueError:
                pass
    elif isinstance(level_or_color, (list, tuple)) and len(level_or_color) == 3:
        try:
            r, g, b = (max(0, min(255, int(c))) for c in level_or_color)
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            text_rgb = (15, 15, 15) if lum > 150 else (255, 255, 255)
            return ((r, g, b), text_rgb)
        except (TypeError, ValueError):
            pass
    return TOAST_PRESETS["info"]


class ToastOverlay:
    def __init__(self, default_duration: float = 0.5, font_size: int = 240):
        self.default_duration = max(0.05, float(default_duration))
        self.font_size = max(24, int(font_size))
        self.message = None
        self.level = "info"
        self.colors = TOAST_PRESETS["info"]
        self.end_time = 0.0
        self._cache_key = None
        self._cached_lines = []

    def show(self, message: str, level: str = "info", duration: float = None):
        self.message = str(message).upper()
        self.level = level
        self.colors = resolve_toast_colors(level)
        dur = self.default_duration if duration is None else max(0.05, float(duration))
        self.end_time = time.monotonic() + dur
        self._cache_key = None

    def is_active(self) -> bool:
        return self.message is not None and time.monotonic() < self.end_time

    @staticmethod
    def _wrap_text(text: str, font: pygame.font.Font, max_width: int) -> list:
        words = text.split()
        if not words:
            return [text]
        lines = []
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            if font.size(candidate)[0] <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
        return lines

    def _render_lines(self, text: str, text_color: tuple, max_w: int, max_h: int) -> list:
        start_size = self.font_size
        min_size = 24
        chosen_font = None
        chosen_lines = [text]

        mono_fonts = "JetBrains Mono, DejaVu Sans Mono, Liberation Mono, Consolas, Courier New, monospace"
        for size in range(start_size, min_size - 1, -8):
            font = pygame.font.SysFont(mono_fonts, size, bold=True)
            lines = self._wrap_text(text, font, max_w)
            widest = max(font.size(line)[0] for line in lines)
            line_h = font.get_linesize()
            total_h = line_h * len(lines)
            if widest <= max_w and total_h <= max_h:
                chosen_font = font
                chosen_lines = lines
                break

        if chosen_font is None:
            chosen_font = pygame.font.SysFont(mono_fonts, min_size, bold=True)
            chosen_lines = self._wrap_text(text, chosen_font, max_w)

        return [chosen_font.render(line, True, text_color) for line in chosen_lines]

    def draw(self, surface: pygame.Surface):
        if not self.is_active():
            return

        surf_w, surf_h = surface.get_size()
        bg_color, text_color = self.colors

        # Semi-transparent full-screen backdrop
        backdrop = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
        backdrop.fill((0, 0, 0, 140))
        surface.blit(backdrop, (0, 0))

        # 85% screen overlay card
        card_w = int(surf_w * 0.85)
        card_h = int(surf_h * 0.85)
        card_rect = pygame.Rect(0, 0, card_w, card_h)
        card_rect.center = surface.get_rect().center

        card_surf = pygame.Surface((card_w, card_h), pygame.SRCALPHA)
        pygame.draw.rect(card_surf, (*bg_color, 238), card_surf.get_rect())
        surface.blit(card_surf, card_rect.topleft)

        cache_key = (self.message, self.colors, card_w, card_h)
        if self._cache_key != cache_key:
            self._cached_lines = self._render_lines(
                self.message, text_color, int(card_w * 0.88), int(card_h * 0.80)
            )
            self._cache_key = cache_key

        total_h = sum(s.get_height() for s in self._cached_lines) + max(0, len(self._cached_lines) - 1) * 12
        y = card_rect.centery - total_h // 2
        for line_surf in self._cached_lines:
            x = card_rect.centerx - line_surf.get_width() // 2
            surface.blit(line_surf, (x, y))
            y += line_surf.get_height() + 12


class Button:
    def __init__(self, x, y, width, height, text, font, bg_color, text_color, hover_color=None):
        self.rect = pygame.Rect(x, y, width, height)
        self.text = text
        self.font = font
        self.bg_color = bg_color
        self.text_color = text_color
        self.hover_color = hover_color or bg_color
        self.is_hovered = False
        self.is_active = False # Used for toggles
        self.is_disabled = False
        self.override_bg_color = None
        self.override_text_color = None

    def draw(self, surface):
        if self.override_bg_color is not None:
            color = self.override_bg_color
            text_color = self.override_text_color or self.text_color
        elif self.is_disabled:
            color = (80, 80, 80)
            text_color = (150, 150, 150)
        else:
            color = self.hover_color if (self.is_hovered or self.is_active) else self.bg_color
            text_color = self.text_color
            
        pygame.draw.rect(surface, color, self.rect, border_radius=8)
        
        text_surf = self.font.render(self.text, True, text_color)
        max_w = max(1, self.rect.width - 16)
        max_h = max(1, self.rect.height - 6)
        if text_surf.get_width() > max_w or text_surf.get_height() > max_h:
            scale = min(max_w / max(1, text_surf.get_width()), max_h / max(1, text_surf.get_height()))
            text_surf = pygame.transform.smoothscale(
                text_surf,
                (max(1, int(text_surf.get_width() * scale)), max(1, int(text_surf.get_height() * scale))),
            )
        text_rect = text_surf.get_rect(center=self.rect.center)
        surface.blit(text_surf, text_rect)

    def update(self, mouse_pos):
        if not self.is_disabled:
            self.is_hovered = self.rect.collidepoint(mouse_pos)
        else:
            self.is_hovered = False

    def handle_event(self, event):
        if self.is_disabled:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.is_hovered:
                return True
        return False

class ConfirmDialog:
    def __init__(self, width, height, title, message, font_medium, font_small, tr=None):
        self.tr = tr or get_translator("en")
        self.rect = pygame.Rect(0, 0, width, height)
        self.title = title
        self.message = message
        self.font_medium = font_medium
        self.font_small = font_small
        
        self.result = None
        self.resolved = False
        
        self.yes_btn = Button(0, 0, 100, 40, self.tr("btn_yes"), font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        self.no_btn = Button(0, 0, 100, 40, self.tr("btn_no"), font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        
    def handle_event(self, event):
        if self.yes_btn.handle_event(event):
            self.result = True
            self.resolved = True
        elif self.no_btn.handle_event(event) or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
            self.result = False
            self.resolved = True
            
        mouse_pos = pygame.mouse.get_pos()
        self.yes_btn.update(mouse_pos)
        self.no_btn.update(mouse_pos)

    def draw(self, surface):
        self.rect.center = surface.get_rect().center
        
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        surface.blit(overlay, (0, 0))
        
        pygame.draw.rect(surface, (45, 45, 45), self.rect, border_radius=10)
        pygame.draw.rect(surface, (100, 100, 100), self.rect, width=2, border_radius=10)
        
        title_surf = self.font_medium.render(self.title, True, (255, 255, 255))
        surface.blit(title_surf, (self.rect.x + 20, self.rect.y + 20))
        
        msg_surf = self.font_small.render(self.message, True, (200, 200, 200))
        surface.blit(msg_surf, (self.rect.x + 20, self.rect.y + 60))
        
        self.yes_btn.rect.bottomright = (self.rect.centerx - 10, self.rect.bottom - 20)
        self.no_btn.rect.bottomleft = (self.rect.centerx + 10, self.rect.bottom - 20)
        
        self.yes_btn.draw(surface)
        self.no_btn.draw(surface)

class CommentDialog:
    def __init__(self, width, height, title, initial_text, font_medium, font_small, tr=None):
        self.tr = tr or get_translator("en")
        self.rect = pygame.Rect(0, 0, width, height)
        self.title = title
        self.text = initial_text
        self.font_medium = font_medium
        self.font_small = font_small
        
        self.result = None
        self.resolved = False
        
        self.ok_btn = Button(0, 0, 100, 40, self.tr("btn_ok"), font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        self.cancel_btn = Button(0, 0, 100, 40, self.tr("btn_cancel"), font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        
    def handle_event(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RETURN:
                self.result = self.text
                self.resolved = True
            elif event.key == pygame.K_ESCAPE:
                self.result = None
                self.resolved = True
            elif event.key == pygame.K_BACKSPACE:
                self.text = self.text[:-1]
            else:
                self.text += event.unicode
                
        if self.ok_btn.handle_event(event):
            self.result = self.text
            self.resolved = True
        elif self.cancel_btn.handle_event(event):
            self.result = None
            self.resolved = True
            
        mouse_pos = pygame.mouse.get_pos()
        self.ok_btn.update(mouse_pos)
        self.cancel_btn.update(mouse_pos)

    def draw(self, surface):
        self.rect.center = surface.get_rect().center
        
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        surface.blit(overlay, (0, 0))
        
        pygame.draw.rect(surface, (45, 45, 45), self.rect, border_radius=10)
        pygame.draw.rect(surface, (100, 100, 100), self.rect, width=2, border_radius=10)
        
        title_surf = self.font_medium.render(self.title, True, (255, 255, 255))
        surface.blit(title_surf, (self.rect.x + 20, self.rect.y + 20))
        
        input_rect = pygame.Rect(self.rect.x + 20, self.rect.y + 70, self.rect.width - 40, 40)
        pygame.draw.rect(surface, (30, 30, 30), input_rect, border_radius=5)
        
        # Blinking cursor simulation (simple)
        cursor = "_" if (pygame.time.get_ticks() // 500) % 2 == 0 else ""
        text_surf = self.font_small.render(self.text + cursor, True, (255, 255, 255))
        
        surface.set_clip(input_rect)
        surface.blit(text_surf, (input_rect.x + 10, input_rect.y + 10))
        surface.set_clip(None)
        
        self.ok_btn.rect.bottomright = (self.rect.centerx - 10, self.rect.bottom - 20)
        self.cancel_btn.rect.bottomleft = (self.rect.centerx + 10, self.rect.bottom - 20)
        
        self.ok_btn.draw(surface)
        self.cancel_btn.draw(surface)

class MessageDialog:
    def __init__(self, width, height, title, message, font_medium, font_small, tr=None):
        self.tr = tr or get_translator("en")
        self.rect = pygame.Rect(0, 0, width, height)
        self.title = title
        self.message = message
        self.font_medium = font_medium
        self.font_small = font_small
        
        self.resolved = False
        
        self.ok_btn = Button(0, 0, 100, 40, self.tr("btn_ok"), font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        
    def handle_event(self, event):
        if self.ok_btn.handle_event(event) or (event.type == pygame.KEYDOWN and (event.key == pygame.K_RETURN or event.key == pygame.K_ESCAPE)):
            self.resolved = True
            
        mouse_pos = pygame.mouse.get_pos()
        self.ok_btn.update(mouse_pos)

    def draw(self, surface):
        self.rect.center = surface.get_rect().center
        
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        surface.blit(overlay, (0, 0))
        
        pygame.draw.rect(surface, (45, 45, 45), self.rect, border_radius=10)
        pygame.draw.rect(surface, (100, 100, 100), self.rect, width=2, border_radius=10)
        
        title_surf = self.font_medium.render(self.title, True, (255, 255, 255))
        surface.blit(title_surf, (self.rect.x + 20, self.rect.y + 20))
        
        msg_surf = self.font_small.render(self.message, True, (200, 200, 200))
        surface.blit(msg_surf, (self.rect.x + 20, self.rect.y + 60))
        
        self.ok_btn.rect.centerx = self.rect.centerx
        self.ok_btn.rect.bottom = self.rect.bottom - 20
        self.ok_btn.draw(surface)

class DetectionDialog:
    def __init__(self, width, height, detections, font_medium, font_small, title_prefix="Detection Results", tr=None):
        # detections is a list of tuples: (pygame_surface, list_of_objects)
        self.tr = tr or get_translator("en")
        self.rect = pygame.Rect(0, 0, width, height)
        self.detections = detections
        self.current_idx = 0
        self.title_prefix = title_prefix
        
        self.font_medium = font_medium
        self.font_small = font_small
        self.resolved = False
        
        self.close_btn = Button(0, 0, 100, 40, self.tr("btn_close"), font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        self.next_btn = Button(0, 0, 100, 40, self.tr("btn_next"), font_small, (0, 120, 215), (255, 255, 255), (0, 150, 255))
        
    def handle_event(self, event):
        if self.close_btn.handle_event(event) or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
            self.resolved = True
            
        if len(self.detections) > 1 and self.current_idx < len(self.detections) - 1:
            if self.next_btn.handle_event(event) or (event.type == pygame.KEYDOWN and event.key == pygame.K_RIGHT):
                self.current_idx += 1
                
        mouse_pos = pygame.mouse.get_pos()
        self.close_btn.update(mouse_pos)
        self.next_btn.update(mouse_pos)

    def draw(self, surface):
        self.rect.center = surface.get_rect().center
        
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        surface.blit(overlay, (0, 0))
        
        pygame.draw.rect(surface, (45, 45, 45), self.rect, border_radius=10)
        pygame.draw.rect(surface, (100, 100, 100), self.rect, width=2, border_radius=10)
        
        title_surf = self.font_medium.render(f"{self.title_prefix} ({self.current_idx + 1}/{max(1, len(self.detections))})", True, (255, 255, 255))
        surface.blit(title_surf, (self.rect.x + 20, self.rect.y + 20))
        
        if not self.detections:
            msg = self.font_medium.render(self.tr("dlg_nothing_detected"), True, (200, 200, 200))
            surface.blit(msg, (self.rect.centerx - msg.get_width()//2, self.rect.centery))
        else:
            img_surf, result_dict = self.detections[self.current_idx]
            
            if isinstance(result_dict, list):
                objects = result_dict
                pred_classes = []
                ocr_text = ""
                caption_text = ""
            elif isinstance(result_dict, dict):
                objects = result_dict.get("objects", [])
                pred_classes = result_dict.get("classes", [])
                ocr_text = result_dict.get("ocr", "")
                caption_text = result_dict.get("caption", "")
            else:
                objects = []
                pred_classes = []
                ocr_text = ""
                caption_text = ""
            
            img_rect = img_surf.get_rect()
            max_img_h = self.rect.height - 280
            max_img_w = self.rect.width - 40
            scale = min(max_img_w / img_rect.width, max_img_h / img_rect.height)
            
            if scale < 1.0:
                w, h = int(img_rect.width * scale), int(img_rect.height * scale)
                display_surf = pygame.transform.smoothscale(img_surf, (w, h))
            else:
                display_surf = img_surf
                w, h = img_rect.width, img_rect.height
                
            draw_x = self.rect.centerx - w // 2
            draw_y = self.rect.centery - h // 2
            
            surface.blit(display_surf, (draw_x, draw_y))
            
            # Draw bounding boxes
            for obj in objects:
                rx1, ry1 = float(obj.get("x1", 0.0)), float(obj.get("y1", 0.0))
                rx2, ry2 = float(obj.get("x2", 0.0)), float(obj.get("y2", 0.0))
                
                x = draw_x + int(rx1 * w)
                y = draw_y + int(ry1 * h)
                bw = int((rx2 - rx1) * w)
                bh = int((ry2 - ry1) * h)
                
                mask_b64 = obj.get("mask")
                if mask_b64 and bw > 0 and bh > 0:
                    try:
                        mask_data = base64.b64decode(mask_b64)
                        mask_surf = pygame.image.load(io.BytesIO(mask_data)).convert_alpha()
                        mask_surf = pygame.transform.smoothscale(mask_surf, (bw, bh))
                        # Make it semi-transparent
                        mask_surf.set_alpha(150)
                        surface.blit(mask_surf, (x, y))
                    except Exception as e:
                        print(f"Failed to render mask: {e}")
                
                box_rect = pygame.Rect(x, y, bw, bh)
                pygame.draw.rect(surface, (0, 255, 0), box_rect, width=2)
                
                label_str = f"{obj.get('cls', '?')} {float(obj.get('confidence', 0.0)):.2f}"
                lbl = self.font_small.render(label_str, True, (0, 0, 0), (0, 255, 0))
                surface.blit(lbl, (x, max(draw_y, y - lbl.get_height())))
            
            text_y = draw_y + h + 10
            
            if pred_classes:
                class_text = "Classification: " + ", ".join(pred_classes)
                cls_lbl = self.font_medium.render(class_text, True, (255, 255, 255))
                surface.blit(cls_lbl, (self.rect.centerx - cls_lbl.get_width()//2, text_y))
                text_y += cls_lbl.get_height() + 5
                
            if ocr_text:
                ocr_lbl = self.font_medium.render(f"OCR: {ocr_text}", True, (255, 255, 255))
                surface.blit(ocr_lbl, (self.rect.centerx - ocr_lbl.get_width()//2, text_y))
                text_y += ocr_lbl.get_height() + 5
                
            if caption_text:
                cap_lbl = self.font_medium.render(f"Caption: {caption_text}", True, (255, 255, 255))
                surface.blit(cap_lbl, (self.rect.centerx - cap_lbl.get_width()//2, text_y))
                text_y += cap_lbl.get_height() + 5
        
        has_next = len(self.detections) > 1 and self.current_idx < len(self.detections) - 1
        
        if has_next:
            self.close_btn.rect.bottomright = (self.rect.centerx - 10, self.rect.bottom - 20)
            self.next_btn.rect.bottomleft = (self.rect.centerx + 10, self.rect.bottom - 20)
            self.next_btn.draw(surface)
        else:
            self.close_btn.rect.centerx = self.rect.centerx
            self.close_btn.rect.bottom = self.rect.bottom - 20
            
        self.close_btn.draw(surface)


class CameraControlsOverlay:
    """Collapsible floating overlay for live per-camera V4L2/OpenCV tuning when focused."""

    def __init__(self, camera_name, controls, font_medium, font_small, on_change, on_save, on_close, tr=None):
        self.tr = tr or get_translator("en")
        self.camera_name = camera_name
        self.controls = [dict(c) for c in controls]
        self.font_medium = font_medium
        self.font_small = font_small
        self.on_change = on_change
        self.on_save = on_save
        self.on_close = on_close

        self.collapsed = False
        self.dragging_key = None

        self.panel_rect = pygame.Rect(0, 0, 360, 400)
        self.toggle_btn = Button(0, 0, 100, 34, self.tr("btn_hide"), font_small, (65, 65, 65), (255, 255, 255), (95, 95, 95))
        self.save_btn = Button(0, 0, 150, 38, self.tr("btn_save_config"), font_small, (0, 120, 215), (255, 255, 255), (0, 150, 255))
        self.back_btn = Button(0, 0, 150, 38, self.tr("btn_back_to_grid"), font_small, (65, 65, 65), (255, 255, 255), (95, 95, 95))

        # Computed hit rects per control key during draw
        self._widget_rects = {}

    def _get_value(self, key):
        for c in self.controls:
            if c["key"] == key:
                return c["value"]
        return None

    def _is_disabled(self, ctrl) -> bool:
        cond = ctrl.get("disabled_when")
        if not cond:
            return False
        other_key, other_val = cond
        return self._get_value(other_key) == other_val

    def _set_value(self, ctrl, new_val):
        if ctrl["type"] == "int":
            new_val = max(ctrl["min"], min(ctrl["max"], int(round(new_val))))
        else:
            new_val = bool(new_val)
        if ctrl["value"] != new_val:
            ctrl["value"] = new_val
            if self.on_change:
                self.on_change(ctrl["key"], new_val)

    def _value_from_slider_x(self, ctrl, track_rect, mouse_x):
        if track_rect.width <= 0:
            return ctrl["value"]
        ratio = max(0.0, min(1.0, (mouse_x - track_rect.x) / track_rect.width))
        return ctrl["min"] + ratio * (ctrl["max"] - ctrl["min"])

    def get_values_dict(self) -> dict:
        return {c["key"]: c["value"] for c in self.controls}

    def handle_event(self, event) -> bool:
        mouse_pos = event.pos if hasattr(event, "pos") else pygame.mouse.get_pos()
        self.toggle_btn.update(mouse_pos)
        if not self.collapsed:
            self.save_btn.update(mouse_pos)
            self.back_btn.update(mouse_pos)

        if self.toggle_btn.handle_event(event):
            self.collapsed = not self.collapsed
            self.toggle_btn.text = self.tr("btn_controls") if self.collapsed else self.tr("btn_hide")
            self.dragging_key = None
            return True

        if self.collapsed:
            return False

        if self.save_btn.handle_event(event):
            if self.on_save:
                self.on_save(self.get_values_dict())
            return True

        if self.back_btn.handle_event(event):
            if self.on_close:
                self.on_close()
            return True

        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.dragging_key is not None:
                self.dragging_key = None
                return True

        if event.type == pygame.MOUSEMOTION and self.dragging_key is not None:
            for ctrl in self.controls:
                if ctrl["key"] == self.dragging_key:
                    rects = self._widget_rects.get(ctrl["key"], {})
                    track = rects.get("track")
                    if track:
                        self._set_value(ctrl, self._value_from_slider_x(ctrl, track, event.pos[0]))
                    return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if not self.panel_rect.collidepoint(event.pos):
                return False

            for ctrl in self.controls:
                if self._is_disabled(ctrl):
                    continue
                rects = self._widget_rects.get(ctrl["key"], {})
                if ctrl["type"] == "bool":
                    toggle_rect = rects.get("toggle")
                    if toggle_rect and toggle_rect.collidepoint(event.pos):
                        self._set_value(ctrl, not ctrl["value"])
                        return True
                else:
                    minus_rect = rects.get("minus")
                    plus_rect = rects.get("plus")
                    track_rect = rects.get("track")
                    step = ctrl.get("step", 1)
                    if minus_rect and minus_rect.collidepoint(event.pos):
                        self._set_value(ctrl, ctrl["value"] - step)
                        return True
                    if plus_rect and plus_rect.collidepoint(event.pos):
                        self._set_value(ctrl, ctrl["value"] + step)
                        return True
                    if track_rect and track_rect.inflate(0, 14).collidepoint(event.pos):
                        self.dragging_key = ctrl["key"]
                        self._set_value(ctrl, self._value_from_slider_x(ctrl, track_rect, event.pos[0]))
                        return True
            return True

        return False

    def draw(self, surface: pygame.Surface, area_rect: pygame.Rect):
        margin = 16
        if self.collapsed:
            self.toggle_btn.text = self.tr("btn_controls")
            self.toggle_btn.rect = pygame.Rect(area_rect.right - 120 - margin, area_rect.top + margin, 120, 38)
            self.toggle_btn.draw(surface)
            return

        panel_w = min(370, max(280, area_rect.width - margin * 2))
        row_h_bool = 38
        row_h_int = 58
        header_h = 52
        footer_h = 58
        content_h = sum(row_h_bool if c["type"] == "bool" else row_h_int for c in self.controls)
        panel_h = min(area_rect.height - margin * 2, header_h + content_h + footer_h + 16)

        self.panel_rect = pygame.Rect(
            area_rect.right - panel_w - margin,
            area_rect.top + margin,
            panel_w,
            panel_h,
        )

        # Semi-transparent dark panel
        panel_surf = pygame.Surface((self.panel_rect.width, self.panel_rect.height), pygame.SRCALPHA)
        pygame.draw.rect(panel_surf, (25, 25, 25, 225), panel_surf.get_rect(), border_radius=10)
        pygame.draw.rect(panel_surf, (95, 95, 95, 255), panel_surf.get_rect(), width=2, border_radius=10)
        surface.blit(panel_surf, self.panel_rect.topleft)

        # Header
        title_surf = self.font_small.render(self.tr("cam_controls_title", name=self.camera_name), True, (255, 255, 255))
        surface.blit(title_surf, (self.panel_rect.x + 14, self.panel_rect.y + 14))

        self.toggle_btn.text = self.tr("btn_hide")
        self.toggle_btn.rect = pygame.Rect(self.panel_rect.right - 94, self.panel_rect.y + 8, 82, 32)
        self.toggle_btn.draw(surface)

        # Controls
        self._widget_rects = {}
        y = self.panel_rect.y + header_h
        max_y = self.panel_rect.bottom - footer_h

        for ctrl in self.controls:
            disabled = self._is_disabled(ctrl)
            label_color = (120, 120, 120) if disabled else (235, 235, 235)
            key = ctrl["key"]

            if ctrl["type"] == "bool":
                if y + row_h_bool > max_y:
                    break
                lbl = self.font_small.render(ctrl["label"], True, label_color)
                surface.blit(lbl, (self.panel_rect.x + 14, y + 6))

                toggle_rect = pygame.Rect(self.panel_rect.right - 84, y + 3, 70, 28)
                self._widget_rects[key] = {"toggle": toggle_rect}
                is_on = bool(ctrl["value"])
                bg = (25, 150, 60) if is_on else (75, 75, 75)
                pygame.draw.rect(surface, bg, toggle_rect, border_radius=6)
                state_lbl = self.font_small.render("ON" if is_on else "OFF", True, (255, 255, 255))
                surface.blit(state_lbl, state_lbl.get_rect(center=toggle_rect.center))
                y += row_h_bool
            else:
                if y + row_h_int > max_y:
                    break
                lbl = self.font_small.render(ctrl["label"], True, label_color)
                val_lbl = self.font_small.render(str(ctrl["value"]), True, (130, 130, 130) if disabled else (120, 210, 255))
                surface.blit(lbl, (self.panel_rect.x + 14, y))
                surface.blit(val_lbl, (self.panel_rect.right - 14 - val_lbl.get_width(), y))

                row_y = y + 26
                minus_rect = pygame.Rect(self.panel_rect.x + 14, row_y, 28, 24)
                plus_rect = pygame.Rect(self.panel_rect.right - 42, row_y, 28, 24)
                track_x = minus_rect.right + 10
                track_w = max(40, plus_rect.left - 10 - track_x)
                track_rect = pygame.Rect(track_x, row_y + 9, track_w, 6)
                self._widget_rects[key] = {"minus": minus_rect, "plus": plus_rect, "track": track_rect}

                btn_bg = (50, 50, 50) if disabled else (75, 75, 75)
                btn_fg = (110, 110, 110) if disabled else (255, 255, 255)
                pygame.draw.rect(surface, btn_bg, minus_rect, border_radius=4)
                pygame.draw.rect(surface, btn_bg, plus_rect, border_radius=4)
                m_lbl = self.font_small.render("-", True, btn_fg)
                p_lbl = self.font_small.render("+", True, btn_fg)
                surface.blit(m_lbl, m_lbl.get_rect(center=minus_rect.center))
                surface.blit(p_lbl, p_lbl.get_rect(center=plus_rect.center))

                # Slider track & fill
                pygame.draw.rect(surface, (65, 65, 65), track_rect, border_radius=3)
                span = max(1, ctrl["max"] - ctrl["min"])
                ratio = max(0.0, min(1.0, (ctrl["value"] - ctrl["min"]) / span))
                fill_w = int(track_rect.width * ratio)
                fill_color = (90, 90, 90) if disabled else (0, 145, 235)
                if fill_w > 0:
                    pygame.draw.rect(surface, fill_color, (track_rect.x, track_rect.y, fill_w, track_rect.height), border_radius=3)
                thumb_x = track_rect.x + fill_w
                thumb_color = (115, 115, 115) if disabled else (240, 240, 240)
                pygame.draw.circle(surface, thumb_color, (thumb_x, track_rect.centery), 8)

                y += row_h_int

        # Footer buttons
        btn_w = (self.panel_rect.width - 38) // 2
        btn_y = self.panel_rect.bottom - 48
        self.save_btn.rect = pygame.Rect(self.panel_rect.x + 14, btn_y, btn_w, 36)
        self.back_btn.rect = pygame.Rect(self.save_btn.rect.right + 10, btn_y, btn_w, 36)
        self.save_btn.draw(surface)
        self.back_btn.draw(surface)
