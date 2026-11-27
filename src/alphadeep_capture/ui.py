import pygame
import base64
import io
import time


# High-contrast presets: (bg_rgb, text_rgb)
TOAST_PRESETS = {
    "info": ((0, 102, 204), (255, 255, 255)),
    "warning": ((245, 180, 0), (15, 15, 15)),
    "error": ((200, 25, 25), (255, 255, 255)),
    "success": ((20, 150, 55), (255, 255, 255)),
}


class ToastOverlay:
    def __init__(self, default_duration: float = 0.5, font_size: int = 240):
        self.default_duration = max(0.05, float(default_duration))
        self.font_size = max(24, int(font_size))
        self.message = None
        self.level = "info"
        self.end_time = 0.0
        self._cache_key = None
        self._cached_lines = []

    def show(self, message: str, level: str = "info", duration: float = None):
        self.message = str(message).upper()
        self.level = level if level in TOAST_PRESETS else "info"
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
        bg_color, text_color = TOAST_PRESETS.get(self.level, TOAST_PRESETS["info"])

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

        cache_key = (self.message, self.level, card_w, card_h)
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
    def __init__(self, width, height, title, message, font_medium, font_small):
        self.rect = pygame.Rect(0, 0, width, height)
        self.title = title
        self.message = message
        self.font_medium = font_medium
        self.font_small = font_small
        
        self.result = None
        self.resolved = False
        
        self.yes_btn = Button(0, 0, 100, 40, "Yes", font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        self.no_btn = Button(0, 0, 100, 40, "No", font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        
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
    def __init__(self, width, height, title, initial_text, font_medium, font_small):
        self.rect = pygame.Rect(0, 0, width, height)
        self.title = title
        self.text = initial_text
        self.font_medium = font_medium
        self.font_small = font_small
        
        self.result = None
        self.resolved = False
        
        self.ok_btn = Button(0, 0, 100, 40, "OK", font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        self.cancel_btn = Button(0, 0, 100, 40, "Cancel", font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        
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
    def __init__(self, width, height, title, message, font_medium, font_small):
        self.rect = pygame.Rect(0, 0, width, height)
        self.title = title
        self.message = message
        self.font_medium = font_medium
        self.font_small = font_small
        
        self.resolved = False
        
        self.ok_btn = Button(0, 0, 100, 40, "OK", font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        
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
    def __init__(self, width, height, detections, font_medium, font_small, title_prefix="Detection Results"):
        # detections is a list of tuples: (pygame_surface, list_of_objects)
        self.rect = pygame.Rect(0, 0, width, height)
        self.detections = detections
        self.current_idx = 0
        self.title_prefix = title_prefix
        
        self.font_medium = font_medium
        self.font_small = font_small
        self.resolved = False
        
        self.close_btn = Button(0, 0, 100, 40, "Close", font_small, (60, 60, 60), (255, 255, 255), (90, 90, 90))
        self.next_btn = Button(0, 0, 100, 40, "Next", font_small, (0, 120, 215), (255, 255, 255), (0, 150, 255))
        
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
            msg = self.font_medium.render("Nothing detected.", True, (200, 200, 200))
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
