"""Hiệu ứng phản hồi khi chiến đấu: hitstop, rung màn hình, particle.

Module giữ trạng thái ở cấp module (một game, một màn hình) nên các tệp khác
chỉ cần `import effects` rồi gọi hàm, không phải truyền đối tượng đi khắp nơi.
"""

import math
import random

import pygame

V = pygame.math.Vector2

_particles = []
_hitstop = 0.0
_shake_t = 0.0
_shake_dur = 0.01
_shake_mag = 0.0


class _Particle:
    __slots__ = ("pos", "vel", "life", "total", "color", "size")

    def __init__(self, pos, vel, life, color, size):
        self.pos = V(pos)
        self.vel = V(vel)
        self.life = self.total = life
        self.color = color
        self.size = size


def clear():
    """Xoá mọi hiệu ứng đang chạy (đầu ván mới, sang wave mới)."""
    global _hitstop, _shake_t
    _particles.clear()
    _hitstop = 0.0
    _shake_t = 0.0


def hitstop(duration):
    """Đóng băng thế giới game trong `duration` giây (lấy giá trị lớn nhất nếu gọi nhiều lần)."""
    global _hitstop
    _hitstop = max(_hitstop, duration)


def shake(magnitude, duration=0.18):
    """Rung màn hình `magnitude` pixel, giảm dần trong `duration` giây."""
    global _shake_t, _shake_dur, _shake_mag
    if magnitude >= _shake_mag * (_shake_t / _shake_dur if _shake_dur else 0):
        _shake_mag, _shake_dur, _shake_t = magnitude, duration, duration


def burst(pos, color, n=6, speed=180, life=0.35, size=4, direction=None, spread=360):
    """Bắn `n` mảnh vuông. direction=None -> mọi hướng; ngược lại trong góc `spread` độ quanh direction."""
    base = None
    if direction is not None:
        d = V(direction)
        if d.length() > 0:
            base = math.atan2(d.y, d.x)
    for _ in range(n):
        if base is None:
            a = random.uniform(0, 2 * math.pi)
        else:
            a = base + math.radians(random.uniform(-spread / 2, spread / 2))
        v = V(math.cos(a), math.sin(a)) * speed * random.uniform(0.4, 1.0)
        shade = random.uniform(0.75, 1.0)
        col = tuple(min(255, int(c * shade + 25 * (1 - shade))) for c in color)
        _particles.append(_Particle(pos, v, life * random.uniform(0.7, 1.2), col,
                                    max(2, round(size * random.uniform(0.6, 1.2)))))


def step(dt):
    """Gọi mỗi frame ở trạng thái chơi. Trả về False nếu thế giới đang bị hitstop (bỏ qua update game)."""
    global _hitstop, _shake_t
    if _hitstop > 0:
        _hitstop -= dt
        return False
    _shake_t = max(0.0, _shake_t - dt)
    for p in _particles:
        p.life -= dt
        p.pos += p.vel * dt
        p.vel *= max(0.0, 1 - 6 * dt)
    _particles[:] = [p for p in _particles if p.life > 0]
    return True


def shake_offset():
    if _shake_t <= 0:
        return (0, 0)
    m = _shake_mag * (_shake_t / _shake_dur)
    r = int(round(m))
    if r <= 0:
        return (0, 0)
    return (random.randint(-r, r), random.randint(-r, r))


def draw(screen):
    """Vẽ particle: ô vuông nhỏ dần theo thời gian sống (giữ phong cách pixel)."""
    for p in _particles:
        s = max(1, round(p.size * (p.life / p.total)))
        pygame.draw.rect(screen, p.color, (round(p.pos.x - s / 2), round(p.pos.y - s / 2), s, s))
