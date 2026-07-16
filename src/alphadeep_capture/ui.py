import pygame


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

    def draw(self, surface):
        color = self.hover_color if (self.is_hovered or self.is_active) else self.bg_color
        pygame.draw.rect(surface, color, self.rect, border_radius=8)
        
        text_surf = self.font.render(self.text, True, self.text_color)
        text_rect = text_surf.get_rect(center=self.rect.center)
        surface.blit(text_surf, text_rect)

    def update(self, mouse_pos):
        self.is_hovered = self.rect.collidepoint(mouse_pos)

    def handle_event(self, event):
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
        elif self.no_btn.handle_event(event):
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
