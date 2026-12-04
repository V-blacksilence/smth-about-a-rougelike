"""Hệ thống nâng cấp: sau mỗi màn, game tạm dừng và người chơi chọn 1 trong 3 nâng cấp ngẫu nhiên."""

import random
from dataclasses import dataclass
from typing import Callable

import pygame

WHITE = (240, 240, 240)
GRAY = (140, 140, 155)
YELLOW = (240, 200, 70)
GREEN = (80, 200, 120)

PATH = 5

_fonts = {}


def _font(size):
    if size not in _fonts:
        _fonts[size] = pygame.font.SysFont("arial,dejavusans,tahoma,freesansbold", size)
    return _fonts[size]


def _text(screen, s, size, color, center=None, topleft=None):
    img = _font(size).render(s, True, color)
    r = img.get_rect()
    if center:
        r.center = center
    if topleft:
        r.topleft = topleft
    screen.blit(img, r)


def _wrap(s, size, max_width):
    """Ngắt chữ thành nhiều dòng để vừa chiều rộng thẻ."""
    lines, cur = [], ""
    for word in s.split():
        test = (cur + " " + word).strip()
        if _font(size).size(test)[0] <= max_width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines

# ------------------------------------------------------------------ hiệu ứng
def _hp(p):
    p.base_max_hp += 20
    p.refresh_stats()  # tăng máu tối đa và hồi đúng lượng vừa tăng
 
 
def _damage(p):
    p.damage *= 1.2
 
 
def _speed(p):
    p.speed *= 1.1
 
 
def _dodge(p):
    p.dodge_speed *= 1.15  # thời gian né cố định -> tốc độ lướt tăng = quãng đường tăng
 
 
def _stamina(p):
    p.cost_mult = max(0.3, p.cost_mult * 0.85)  # tối đa giảm 70%
 
 
def _deflect(p):
    p.deflect = True
 
 
def _unbreakable(p):
    p.paths["damage"] = "unbreakable"
 
 
def _hunter(p):
    p.paths["damage"] = "hunter"
 
 
def _tanker(p):
    p.paths["health"] = "tanker"
    p.tank_waves = 0
    p.refresh_stats()
 
 
def _counter(p):
    p.paths["health"] = "counter"
    p.refresh_stats()  # -15% máu tối đa
 

# ------------------------------------------------------------------ nâng cấp
@dataclass
class Upgrade:
    key: str
    name: str
    desc: str
    apply: Callable
    path: str = ""          # "damage" / "health": nâng đủ PATH_LEVEL thì mở path của nhóm này
    unique: bool = False    # True: chỉ chọn được 1 lần, sau đó không xuất hiện nữa
    is_path: bool = False   # True: là lựa chọn trong menu path (không nằm trong kho ngẫu nhiên)
 
    def take(self, player):
        self.apply(player)
        player.levels[self.key] = player.levels.get(self.key, 0) + 1
 
    def available(self, player):
        if self.unique and player.levels.get(self.key, 0) > 0:
            return False
        if self.path and self.path in player.paths:  # đã chọn path -> ngừng cung cấp
            return False
        return True
 
 
UPGRADES = [
    Upgrade("hp", "Health", "+20 Max HP and heal 20 hp.", _hp, path="health"),
    Upgrade("damage", "Damage", "+20% damage.", _damage, path="damage"),
    Upgrade("speed", "Speed", "+10% speed.", _speed),
    Upgrade("dodge", "Dodge", "+15% dodge distance.", _dodge),
    Upgrade("stamina", "Reduce stamina consumption",
            "-15% reduce stamina consumption when blocking and dodge.", _stamina),
    Upgrade("deflect", "Deflect",
            "Your attack knocks enemy bullets back at them. Boss bullets can't be deflected. "
            "One time only.", _deflect, unique=True),
]
 
PATHS = {
    "damage": [
        Upgrade("unbreakable", "Unbreakable",
                "Hold RMB to charge, release for a wide hit: 220% damage. -15% damage taken "
                "while charging. RMB no longer blocks (use K).", _unbreakable, is_path=True),
        Upgrade("hunter", "Hunter",
                "Dodge becomes a slash along its path, hitting every enemy it passes through. "
                "You still dodge through them.", _hunter, is_path=True),
    ],
    "health": [
        Upgrade("tanker", "Tanker",
                "Start: +5% max HP, -5% block stamina cost. Grows each wave up to "
                "+25% HP and -50% block cost.", _tanker, is_path=True),
        Upgrade("counter", "Counter",
                "Blocking perfectly counters every melee attack (not bullets): no damage, "
                "150% damage back. -15% max HP.", _counter, is_path=True),
    ],
}
 
 
def random_choices(player, n=3):
    """n nâng cấp ngẫu nhiên, bỏ những cái không còn được cung cấp."""
    pool = [u for u in UPGRADES if u.available(player)]
    return random.sample(pool, min(n, len(pool)))
 
 
def pending_path(player):
    """2 lựa chọn path nếu người chơi vừa đạt PATH_LEVEL (và chưa chọn path), ngược lại None."""
    for u in UPGRADES:
        if u.path and u.path not in player.paths and player.levels.get(u.key, 0) >= PATH:
            return PATHS[u.path]
    return None
 
 
# ---------------------------------------------------------------------- menu
class UpgradeMenu:
    INPUT_DELAY = 0.35  # chặn bấm nhầm ngay khi menu vừa hiện (vd. đang bấm chuột đánh)
 
    def __init__(self, screen_size, choices, title="CHOOSE AN UPGRADE"):
        self.choices = choices
        self.title = title
        self.sel = 0
        self.delay = self.INPUT_DELAY
        w, h = screen_size
        cw, ch, gap = 260, 340, 30
        x0 = (w - (len(choices) * cw + (len(choices) - 1) * gap)) // 2
        y = h // 2 - ch // 2 + 25
        self.cards = [pygame.Rect(x0 + i * (cw + gap), y, cw, ch) for i in range(len(choices))]
 
    def update(self, dt):
        self.delay = max(0.0, self.delay - dt)
 
    def handle(self, ev):
        """Trả về nâng cấp được chọn, hoặc None nếu chưa chọn."""
        if self.delay > 0:
            return None
        n = len(self.choices)
        if ev.type == pygame.KEYDOWN:
            if ev.key in (pygame.K_LEFT, pygame.K_a):
                self.sel = (self.sel - 1) % n
            elif ev.key in (pygame.K_RIGHT, pygame.K_d):
                self.sel = (self.sel + 1) % n
            elif pygame.K_1 <= ev.key < pygame.K_1 + n:
                return self.choices[ev.key - pygame.K_1]
            elif ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                return self.choices[self.sel]
        elif ev.type == pygame.MOUSEMOTION:
            for i, r in enumerate(self.cards):
                if r.collidepoint(ev.pos):
                    self.sel = i
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for i, r in enumerate(self.cards):
                if r.collidepoint(ev.pos):
                    return self.choices[i]
        return None
 
    def draw(self, screen, player):
        w, h = screen.get_size()
        overlay = pygame.Surface((w, h), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 170))
        screen.blit(overlay, (0, 0))
 
        _text(screen, self.title, 44, YELLOW, center=(w // 2, 80))
        _text(screen, "←/→ or mouse to choose - 1/2/3 or Enter to confirm",
              18, GRAY, center=(w // 2, 125))
 
        for i, (up, r) in enumerate(zip(self.choices, self.cards)):
            active = i == self.sel
            pygame.draw.rect(screen, (70, 80, 120) if active else (46, 48, 64), r)
            pygame.draw.rect(screen, YELLOW if active else GRAY, r, 3 if active else 2)
 
            badge = pygame.Rect(r.x + 14, r.y + 14, 30, 30)
            pygame.draw.rect(screen, YELLOW if active else GRAY, badge)
            _text(screen, str(i + 1), 20, (20, 20, 30), center=badge.center)
 
            _text(screen, up.name, 28, WHITE, center=(r.centerx, r.y + 80))
            for j, line in enumerate(_wrap(up.desc, 18, r.width - 36)):
                _text(screen, line, 18, WHITE, center=(r.centerx, r.y + 125 + j * 23))
 
            lv = player.levels.get(up.key, 0)
            if up.is_path:
                label, col = "PATH", YELLOW
            elif up.unique:
                label, col = "One time only", GRAY
            elif up.path:
                label, col = f"Lvl: {lv}/{PATH} - unlocks a Path", (GREEN if lv else GRAY)
            else:
                label, col = (f"Lvl: {lv}", GREEN) if lv else ("Go get it, dude", GRAY)
            _text(screen, label, 18, col, center=(r.centerx, r.bottom - 26))
 