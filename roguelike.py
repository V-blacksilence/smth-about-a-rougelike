
import math
import random
import sys

import pygame
from enemy import Enemy, ENEMY_TYPES, wave_composition, is_boss_wave
from upgrade import UpgradeMenu, random_choices, pending_path

pygame.init()

# ----------------------------------------------------------------- cấu hình
W, H = 960, 640
WALL = 32
ARENA = pygame.Rect(WALL, WALL, W - 2 * WALL, H - 2 * WALL)  # vùng chơi hợp lệ
FPS = 60
V = pygame.math.Vector2

BG = (14, 14, 20)
FLOOR = (34, 36, 48)
WALL_C = (88, 90, 112)
WHITE = (240, 240, 240)
GRAY = (140, 140, 155)
RED = (210, 60, 60)
GREEN = (80, 200, 120)
YELLOW = (240, 200, 70)
BLUE = (80, 160, 255)

screen = pygame.display.set_mode((W, H))
pygame.display.set_caption("Square Roguelike")
clock = pygame.time.Clock()

_fonts = {}

def square(pos, size):
    r = pygame.Rect(0, 0, size, size)
    r.center = (round(pos.x), round(pos.y))
    return r

def font(size):
    if size not in _fonts:
        _fonts[size] = pygame.font.SysFont("arial,dejavusans,tahoma,freesansbold", size)
    return _fonts[size]


def text(s, size, color, center=None, topleft=None):
    img = font(size).render(s, True, color)
    r = img.get_rect()
    if center:
        r.center = center
    if topleft:
        r.topleft = topleft
    screen.blit(img, r)


def clamp_arena(pos, size):
    """Giữ một hình vuông cạnh `size` nằm hoàn toàn trong sàn đấu."""
    half = size / 2
    pos.x = max(ARENA.left + half, min(ARENA.right - half, pos.x))
    pos.y = max(ARENA.top + half, min(ARENA.bottom - half, pos.y))


def oriented_rect(center, direction, length, width):
    """4 đỉnh của hình chữ nhật xoay theo `direction` (length dọc theo hướng)."""
    d = V(direction)
    perp = V(-d.y, d.x)
    hl, hw = length / 2, width / 2
    pts = [center + d * hl + perp * hw, center + d * hl - perp * hw,
           center - d * hl - perp * hw, center - d * hl + perp * hw]
    return [(p.x, p.y) for p in pts]

def seg_dist(p, a, b):
    """Khoảng cách từ điểm p tới đoạn thẳng a-b."""
    ab = b - a
    l2 = ab.dot(ab)
    if l2 == 0:
        return (p - a).length()
    t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
    return (p - (a + ab * t)).length()

# ------------------------------------------------------------------- người chơi
class Player:
    size = 28
    SPEED = 230
    DODGE_COST = 25
    ATTACK_CD = 0.40

    CHARGE_TIME = 0.6    
    HEAVY_CD = 0.9      
    HEAVY_MULT = 2.2     
    HEAVY_TAKEN = 0.85

    HUNTER_MULT = 1.0    
    SLASH_HALF_W = 16 

    COUNTER_MULT = 1.5

    TANK_WAVES = 10
    TANK_HP = (0.025, 0.25)    
    TANK_BLOCK = (0.05, 0.50) 

    def __init__(self):
        self.pos = V(ARENA.center)
        self.base_max_hp = 100
        self.max_hp = self.hp = 100
        self.max_st = self.st = 100
        self.facing = V(1, 0)
        self.dodge_t = self.dodge_cd = 0.0
        self.dodge_dir = V(0, 0)
        self.atk_t = self.atk_cd = 0.0
        self.atk_kind = "normal"
        self.hit = set()
        self.blocking = False
        self.guard_broken = 0.0
        self.st_delay = 0.0
        self.inv = 0.0
        self.block_flash = 0.0

        self.damage = 25
        self.speed = self.SPEED
        self.dodge_speed = 620
        self.cost_mult = 1.0 

        self.block_mult = 1.0
        self.levels = {}
        self.paths = {}

        self.deflect = False
        self.tank_waves = 0
        # Unbreakable
        self.charging = False
        self.charge_t = 0.0
        # Hunter
        self.dash_start = V(0, 0)
        self.dash_hit = set()
        self.slash_a = V(0, 0)
        self.slash_b = V(0, 0)
        self.slash_t = 0.0


    @staticmethod
    def move_input(keys):
        x = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT])
        y = (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (keys[pygame.K_w] or keys[pygame.K_UP])
        v = V(x, y)
        return v.normalize() if v.length() > 0 else v
    # ---- chỉ số phụ thuộc nâng cấp / path
    def refresh_stats(self):
        """Tính lại máu tối đa và hệ số tiêu thụ khi chặn (Health, Tanker, Counter)."""
        health = self.paths.get("health")
        prog = min(1.0, self.tank_waves / self.TANK_WAVES)
        hp_bonus = block_cut = 0.0
        if health == "tanker":
            hp_bonus = self.TANK_HP[0] + (self.TANK_HP[1] - self.TANK_HP[0]) * prog
            block_cut = self.TANK_BLOCK[0] + (self.TANK_BLOCK[1] - self.TANK_BLOCK[0]) * prog
        mult = (1 + hp_bonus) * (0.85 if health == "counter" else 1.0)
        new_max = round(self.base_max_hp * mult)
        gain = new_max - self.max_hp
        self.max_hp = new_max
        self.hp = min(new_max, self.hp + max(0, gain))  # tăng máu tối đa thì được hồi phần tăng
        self.block_mult = 1 - block_cut
 
    def on_wave_cleared(self):
        if self.paths.get("health") == "tanker":
            self.tank_waves += 1
            self.refresh_stats()
 

    # ---- hành động
    def start_attack(self):
        if self.atk_cd <= 0 and self.dodge_t <= 0 and not self.blocking and not self.charging:
            self.atk_t, self.atk_cd = 0.18, self.ATTACK_CD
            self.atk_kind = "normal"
            self.hit = set()
  
    def start_heavy(self):
        self.atk_t, self.atk_cd = 0.25, self.HEAVY_CD
        self.atk_kind = "heavy"
        self.hit = set()
 
    def start_dodge(self, move_dir):
        cost = self.DODGE_COST * self.cost_mult
        if self.dodge_cd <= 0 and self.dodge_t <= 0 and self.st >= cost:
            self.dodge_dir = V(move_dir) if move_dir.length() > 0 else V(self.facing)
            self.dodge_t, self.dodge_cd = 0.18, 0.6
            self.st -= cost
            self.st_delay = 0.6
            self.atk_t = 0
            self.charging, self.charge_t = False, 0.0
            if self.paths.get("damage") == "hunter":  # bắt đầu một đường chém
                self.dash_start = V(self.pos)
                self.dash_hit = set()
                self.slash_a = V(self.pos)
                self.slash_b = V(self.pos)

    def take_damage(self, amount, src, attacker=None):
        """attacker: kẻ địch cận chiến đang đánh (None với đạn -> không phản đòn được)."""
        if self.dodge_t > 0 or self.inv > 0:  # đang né / vừa trúng đòn -> miễn nhiễm
            return
        if self.charging or (self.atk_t > 0 and self.atk_kind == "heavy"):
            amount *= self.HEAVY_TAKEN
        to_src = src - self.pos
        in_front = (self.blocking and to_src.length() > 0
                    and self.facing.dot(to_src.normalize()) > 0.3)
        if in_front:
            if self.paths.get("health") == "counter" and attacker is not None:
                # phản đòn hoàn hảo: không mất máu, không tốn năng lượng, đánh trả
                attacker.take_hit(self.damage * self.COUNTER_MULT, self.pos)
                self.block_flash = 0.3
                self.inv = 0.25
                return
            self.st -= amount * 1.2 * self.cost_mult * self.block_mult
            self.st_delay = 0.8
            amount *= 0.15
            self.block_flash = 0.15
            if self.st <= 0:  # vỡ thế thủ
                self.st = 0
                self.guard_broken = 1.2
                self.blocking = False
        self.hp -= amount
        self.inv = 0.25
 
    # ---- cập nhật
    def update(self, dt, keys, mouse_pos, mouse_buttons, enemies, projectiles=()):
        for name in ("dodge_cd", "atk_cd", "guard_broken", "st_delay", "inv", "block_flash", "slash_t"):
            setattr(self, name, max(0.0, getattr(self, name) - dt))
 
        unbreakable = self.paths.get("damage") == "unbreakable"
        hunter = self.paths.get("damage") == "hunter"
 
        if self.dodge_t <= 0:  # hướng nhìn theo chuột
            aim = V(mouse_pos) - self.pos
            if aim.length() > 6:
                self.facing = aim.normalize()
 
 
        # chuột phải = chặn, trừ khi có Unbreakable (lúc đó chuột phải dùng để gồng, chặn chỉ còn phím K)
        want_block = keys[pygame.K_k] or (mouse_buttons[2] and not unbreakable)
        self.blocking = bool(want_block and self.guard_broken <= 0 and self.dodge_t <= 0
                             and self.atk_t <= 0 and self.st > 0)
 
        # Unbreakable: giữ chuột phải để gồng, nhả ra khi đã đủ thời gian sẽ tung đòn nặng
        if unbreakable:
            holding = (bool(mouse_buttons[2]) and not self.blocking
                       and self.dodge_t <= 0 and self.atk_t <= 0)
            if holding and (self.charging or self.atk_cd <= 0):
                self.charging = True
                self.charge_t = min(self.CHARGE_TIME, self.charge_t + dt)
            else:
                if (self.charging and not mouse_buttons[2] and self.charge_t >= self.CHARGE_TIME
                        and self.dodge_t <= 0 and not self.blocking):
                    self.start_heavy()
                self.charging, self.charge_t = False, 0.0
        else:
            self.charging, self.charge_t = False, 0.0
 
        if self.dodge_t > 0:
            self.dodge_t -= dt
            self.pos += self.dodge_dir * self.dodge_speed * dt
            if hunter:  # đường chém từ chỗ bắt đầu né tới vị trí hiện tại; xuyên qua mọi kẻ địch
                self.slash_b = V(self.pos)
                self.slash_t = 0.25
                for e in enemies:
                    if (e not in self.dash_hit and
                            seg_dist(e.pos, self.dash_start, self.pos) < e.size / 2 + self.SLASH_HALF_W):
                        e.take_hit(self.damage * self.HUNTER_MULT, self.pos)
                        self.dash_hit.add(e)
        else:
            f = 0.4 if self.blocking else 0.5 if self.charging else 0.55 if self.atk_t > 0 else 1.0
            self.pos += self.move_input(keys) * self.speed * f * dt
 
        if self.blocking:
            self.st -= 15 * self.cost_mult * self.block_mult * dt
            self.st_delay = 0.4
            if self.st <= 0:
                self.st, self.guard_broken, self.blocking = 0, 1.2, False
        elif self.st_delay <= 0:
            self.st = min(self.max_st, self.st + 35 * dt)
 
        if self.atk_t > 0:
            self.atk_t -= dt
            heavy = self.atk_kind == "heavy"
            reach, radius = (58, 64) if heavy else (40, 36)
            dmg = self.damage * (self.HEAVY_MULT if heavy else 1.0)
            point = self.pos + self.facing * reach
            for e in enemies:
                if e not in self.hit and (e.pos - point).length() < radius + e.size / 2:
                    e.take_hit(dmg, self.pos)
                    self.hit.add(e)
            if self.deflect:  # phản đạn của kẻ địch (trừ đạn boss) theo hướng đang nhìn
                for b in projectiles:
                    if (b.owner == "enemy" and b.reflectable
                            and (b.pos - point).length() < radius + b.size / 2):
                        b.reflect(self.facing, self.damage)
 
    def draw(self):
        if self.slash_t > 0:  # đường chém của Hunter
            d = self.slash_b - self.slash_a
            length = d.length()
            if length > 1:
                width = 2 * self.SLASH_HALF_W * self.slash_t / 0.25
                pts = oriented_rect((self.slash_a + self.slash_b) / 2, d / length, length, width)
                pygame.draw.polygon(screen, (200, 240, 255), pts)
        color = BLUE
        if self.guard_broken > 0:
            color = GRAY
        if self.charging:
            color = (255, 200, 120)
        if self.dodge_t > 0:
            color = (170, 215, 255)
        if self.inv > 0 and int(pygame.time.get_ticks() / 50) % 2 == 0 and self.dodge_t <= 0:
            color = WHITE
        pygame.draw.rect(screen, color, square(self.pos, self.size))
        eye = self.pos + self.facing * 9  # ô nhỏ chỉ hướng nhìn
        pygame.draw.rect(screen, (20, 30, 60), square(eye, 8))
        if self.atk_t > 0:
            if self.atk_kind == "heavy":
                pts = oriented_rect(self.pos + self.facing * 58, self.facing, 90, 128)
                pygame.draw.polygon(screen, (255, 190, 120), pts)
            else:
                pts = oriented_rect(self.pos + self.facing * 40, self.facing, 52, 60)
                pygame.draw.polygon(screen, (255, 240, 200), pts)
        if self.charging:  # thanh gồng dưới chân
            frac = self.charge_t / self.CHARGE_TIME
            bar = pygame.Rect(0, 0, 36, 5)
            bar.midtop = (round(self.pos.x), round(self.pos.y + self.size / 2 + 6))
            pygame.draw.rect(screen, (50, 50, 60), bar)
            fill = bar.copy()
            fill.width = int(bar.width * frac)
            pygame.draw.rect(screen, (255, 190, 120) if frac >= 1 else YELLOW, fill)
            pygame.draw.rect(screen, WHITE, bar, 1)
        if self.blocking:
            pts = oriented_rect(self.pos + self.facing * (self.size / 2 + 10), self.facing, 8, 46)
            pygame.draw.polygon(screen, WHITE if self.block_flash > 0 else YELLOW, pts)
 
 
# ------------------------------------------------------------------------ game
class Button:
    def __init__(self, label, center):
        self.label = label
        self.rect = pygame.Rect(0, 0, 300, 54)
        self.rect.center = center


class Game:
    def __init__(self):
        self.state = "menu"
        labels = ["Start", "How to play", "Settings", "Exit"]
        self.buttons = [Button(s, (W // 2, 290 + i * 72)) for i, s in enumerate(labels)]
        self.sel = 0
        self.player = Player()
        self.enemies = []
        self.projectiles = []
        self.wave = 0
        self.banner_t = 0.0
        self.upgrade_menu = None

    # ---- trận đấu
    def new_game(self):
        self.player = Player()
        self.enemies = []
        self.projectiles = []
        self.wave = 0
        self.upgrade_menu = None
        self.start_wave()
        self.state = "play"

    def start_wave(self):
        self.wave += 1
        self.banner_t = 2.0 if is_boss_wave(self.wave) else 1.5
        for kind, hp_mult in wave_composition(self.wave):
            size = ENEMY_TYPES[kind]["size"]
            while True:
                pos = V(random.uniform(ARENA.left + size, ARENA.right - size),
                        random.uniform(ARENA.top + size, ARENA.bottom - size))
                if (pos - self.player.pos).length() > 260:
                    break
            self.enemies.append(Enemy(kind, pos, hp_mult))

    def activate(self, i):
        if i == 0:
            self.new_game()
        elif i == 1:
            self.state = "help"
        elif i == 2:
            self.state = "settings"
        else:
            pygame.quit()
            sys.exit()

    # ---- xử lý sự kiện
    def handle(self, ev):
        if ev.type == pygame.QUIT:
            pygame.quit()
            sys.exit()

        if self.state == "menu":
            if ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_UP, pygame.K_w):
                    self.sel = (self.sel - 1) % len(self.buttons)
                elif ev.key in (pygame.K_DOWN, pygame.K_s):
                    self.sel = (self.sel + 1) % len(self.buttons)
                elif ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                    self.activate(self.sel)
            elif ev.type == pygame.MOUSEMOTION:
                for i, b in enumerate(self.buttons):
                    if b.rect.collidepoint(ev.pos):
                        self.sel = i
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for i, b in enumerate(self.buttons):
                    if b.rect.collidepoint(ev.pos):
                        self.activate(i)

        elif self.state in ("help", "settings"):
            if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                self.state = "menu"
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                self.state = "menu"

        elif self.state == "play":
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    self.state = "pause"
                elif ev.key in (pygame.K_SPACE, pygame.K_LSHIFT):
                    self.player.start_dodge(Player.move_input(pygame.key.get_pressed()))
                elif ev.key == pygame.K_j:
                    self.player.start_attack()
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                self.player.start_attack()

        elif self.state == "upgrade":
            choice = self.upgrade_menu.handle(ev)
            if choice:
                choice.take(self.player)
                paths = pending_path(self.player)
                if paths:  # vừa đủ cấp -> chọn path
                    self.upgrade_menu = UpgradeMenu((W, H), paths, title="CHOOSE A PATH")
                else:
                    self.upgrade_menu = None
                    self.projectiles = []
                    self.state = "play"
                    self.start_wave()
 
        elif self.state == "pause":
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    self.state = "play"
                elif ev.key == pygame.K_m:
                    self.state = "menu"

        elif self.state == "over":
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_r:
                    self.new_game()
                elif ev.key in (pygame.K_ESCAPE, pygame.K_m):
                    self.state = "menu"

    # ---- cập nhật
    def update(self, dt):
        if self.state == "upgrade":
            self.upgrade_menu.update(dt)
            return
        if self.state != "play":
            return
        p = self.player
        p.update(dt, pygame.key.get_pressed(), pygame.mouse.get_pos(),
                 pygame.mouse.get_pressed(), self.enemies, self.projectiles)
        for e in self.enemies:
            e.update(dt, p, self.projectiles)
        for b in self.projectiles:
            b.update(dt, p, ARENA, self.enemies)
        self.projectiles = [b for b in self.projectiles if b.alive]

        # tránh chồng lên nhau (kẻ địch với nhau và với người chơi)
        es = self.enemies
        for i, a in enumerate(es):
            for b in es[i + 1:]:
                d = a.pos - b.pos
                dist, m = d.length(), (a.size + b.size) / 2
                if 0 < dist < m:
                    push = d.normalize() * (m - dist) / 2
                    a.pos += push
                    b.pos -= push
            d = a.pos - p.pos
            dist, m = d.length(), (a.size + p.size) / 2
            if 0 < dist < m and p.dodge_t <= 0:
                push = d.normalize() * (m - dist) / 2
                a.pos += push
                p.pos -= push

        # chống out of bound
        clamp_arena(p.pos, p.size)
        for e in es:
            clamp_arena(e.pos, e.size)

        self.enemies = [e for e in es if e.hp > 0]
        self.banner_t = max(0.0, self.banner_t - dt)

        if p.hp <= 0:
            self.state = "over"
        elif not self.enemies:
            p.hp = min(p.max_hp, p.hp + 25)
            self.upgrade_menu = UpgradeMenu((W, H), random_choices(p, 3))
            self.state = "upgrade"
    # ---- vẽ
    def draw_arena(self):
        screen.fill(BG)
        pygame.draw.rect(screen, FLOOR, ARENA)
        for r in (pygame.Rect(0, 0, W, WALL), pygame.Rect(0, H - WALL, W, WALL),
                  pygame.Rect(0, 0, WALL, H), pygame.Rect(W - WALL, 0, WALL, H)):
            pygame.draw.rect(screen, WALL_C, r)

    def draw_hud(self):
        p = self.player
        x, y = WALL + 12, WALL + 12
        for i, (val, mx, col) in enumerate(((p.hp, p.max_hp, RED), (p.st, p.max_st, GREEN))):
            back = pygame.Rect(x, y + i * 20, 220, 14)
            pygame.draw.rect(screen, (50, 50, 60), back)
            fill = back.copy()
            fill.width = max(0, int(back.width * val / mx))
            pygame.draw.rect(screen, col if not (i == 1 and p.guard_broken > 0) else GRAY, fill)
            pygame.draw.rect(screen, WHITE, back, 1)
        text(f"Wave {self.wave}   Remaining enemies: {len(self.enemies)}", 20, WHITE,
             topleft=(x, y + 46))

    def draw(self):
        if self.state == "menu":
            self.draw_arena()
            text("SQUARE ROGUELIKE", 56, WHITE, center=(W // 2, 150))
            pygame.draw.rect(screen, BLUE, square(V(W // 2 - 260, 150), 28))
            pygame.draw.rect(screen, RED, square(V(W // 2 + 260, 150), 28))
            for i, b in enumerate(self.buttons):
                active = i == self.sel
                pygame.draw.rect(screen, (70, 80, 120) if active else (46, 48, 64), b.rect)
                pygame.draw.rect(screen, YELLOW if active else GRAY, b.rect, 2)
                text(b.label, 26, WHITE, center=b.rect.center)
            text("Press ↑/↓ or mouse to choose - Enter to confirm", 16, GRAY, center=(W // 2, H - 56))

        elif self.state == "help":
            self.draw_arena()
            text("How to play", 40, WHITE, center=(W // 2, 90))
            lines = [
                ("Move", "W A S D or phím mũi tên"),
                ("Character Direction", "Di chuyển chuột (nhân vật quay mặt theo chuột)"),
                ("Attack", "Chuột trái or J"),
                ("Dodge", "Space or Shift trái"),
                ("Block", "Chuột phải or K - chỉ chặn được đòn từ phía trước"),
                ("Pause", "Esc"),
            ]
            for i, (a, b) in enumerate(lines):
                text(a, 22, YELLOW, topleft=(110, 170 + i * 46))
                text(b, 22, WHITE, topleft=(380, 170 + i * 46))
            text("Esc to return", 18, GRAY, center=(W // 2, H - 56))

        elif self.state == "settings":
            self.draw_arena()
            text("Settings", 40, WHITE, center=(W // 2, 90))
            text("(There's nothing there)", 24, GRAY, center=(W // 2, H // 2))
            text("Esc to return", 18, GRAY, center=(W // 2, H - 56))

        else:  # play / pause / over
            self.draw_arena()
            for e in self.enemies:
                e.draw(screen)
            for b in self.projectiles:
                b.draw(screen)
            self.player.draw()
            self.draw_hud()
            if self.state == "play":
                if self.banner_t > 0:
                    if is_boss_wave(self.wave):
                        text(f"BOSS WAVE {self.wave}", 44, RED, center=(W // 2, 90))
                    else:
                        text(f"WAVE {self.wave}", 44, YELLOW, center=(W // 2, 90))
            elif self.state == "upgrade":
                self.upgrade_menu.draw(screen, self.player)
            else:
                overlay = pygame.Surface((W, H), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, 150))
                screen.blit(overlay, (0, 0))
                if self.state == "pause":
                    text("PAUSED", 50, WHITE, center=(W // 2, H // 2 - 20))
                    text("Esc: continue    M: main menu", 22, GRAY, center=(W // 2, H // 2 + 36))
                else:
                    text("YOU ARE DEAD", 50, RED, center=(W // 2, H // 2 - 30))
                    text(f"Cleared {self.wave}", 26, WHITE, center=(W // 2, H // 2 + 20))
                    text("R: retry    M: main menu", 22, GRAY, center=(W // 2, H // 2 + 64))
        pygame.display.flip()


def main():
    game = Game()
    while True:
        dt = min(clock.tick(FPS) / 1000, 0.05)
        for ev in pygame.event.get():
            game.handle(ev)
        game.update(dt)
        game.draw()


if __name__ == "__main__":
    main()
