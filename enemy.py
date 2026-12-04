import pygame
import math, random
V = pygame.math.Vector2
RED = (210, 60, 60)
ORANGE = (255, 150, 40)
CYAN = (80, 220, 230)
WHITE = (240, 240, 240)

BOSS_EVERY = 5              
MIN_BOSS_WAVE_ENEMIES = 20   


def square(pos, size):
    r = pygame.Rect(0, 0, size, size)
    r.center = (round(pos.x), round(pos.y))
    return r


# --------------------------------------------------------------------- kẻ địch
ENEMY_TYPES = {
    # range: khoảng với tới tính từ mép; windup: thời gian báo đòn
    "medium": dict(size=28, hp=40, speed=110, damage=10, range=22, windup=0.45,
                   cooldown=1.1, recover=0.35, color=(220, 90, 80), armor=False, kb=260),
    "big": dict(size=54, hp=160, speed=60, damage=28, range=34, windup=0.9,
                cooldown=2.2, recover=0.7, color=(150, 55, 165), armor=True, kb=90),
    "ranged": dict(size=24, hp=30, speed=85, damage=12, windup=0.7, cooldown=2.6,
                   recover=0.4, color=(60, 170, 190), armor=False, kb=300, ai="ranged",
                   keep_min=190, keep_max=300, proj_speed=320),
    "boss": dict(size=84, hp=500, speed=65, damage=40, range=46, windup=1.0, cooldown=2.2,
                 recover=0.8, color=(235, 140, 40), armor=True, kb=25, ai="boss",
                 burst_cd=5.0, burst_windup=0.9, burst_count=12,
                 proj_speed=230, proj_damage=14),
}
def is_boss_wave(wave):
    return wave % BOSS_EVERY == 0


def wave_composition(wave):
    """Danh sách (loại kẻ địch, hệ số máu) sẽ xuất hiện ở wave này."""
    medium = 2 + wave
    big = wave // 2
    ranged = 0
    if wave > BOSS_EVERY:  # chỉ có sau khi đã hoàn thành wave boss đầu tiên
        ranged = 1 + (wave - BOSS_EVERY - 1) // 3
        ranged = min(ranged, max(0, big - 1))  # luôn ít hơn kẻ to (và kẻ trung bình)
 
    comp = ([("medium", 1.0)] * medium + [("big", 1.0)] * big
            + [("ranged", 1.0)] * ranged)
 
    if is_boss_wave(wave):
        tier = wave // BOSS_EVERY  # boss lần sau trâu hơn lần trước
        comp.insert(0, ("boss", 1 + 0.5 * (tier - 1)))
        while len(comp) < MIN_BOSS_WAVE_ENEMIES:
            comp.append(("medium", 1.0))
    return comp
 
 
class Projectile:
    size = 12
 
    def __init__(self, pos, direction, speed, damage, reflectable=True):
        self.pos = V(pos)
        self.vel = V(direction).normalize() * speed
        self.damage = damage
        self.alive = True
        self.owner = "enemy"          
        self.reflectable = reflectable  
 
    def reflect(self, direction, damage):
        """Phản đạn theo hướng `direction`; từ giờ đạn gây sát thương cho kẻ địch."""
        self.vel = V(direction).normalize() * self.vel.length() * 1.3
        self.damage = damage
        self.owner = "player"
 
    def update(self, dt, player, bounds, enemies=()):
        self.pos += self.vel * dt
        r = square(self.pos, self.size)
        if not bounds.contains(r):  # chạm tường thì biến mất
            self.alive = False
            return
        if self.owner == "player":
            for e in enemies:
                if r.colliderect(square(e.pos, e.size)):
                    e.take_hit(self.damage, self.pos)
                    self.alive = False
                    return
        elif player.dodge_t <= 0 and r.colliderect(square(player.pos, player.size)):
            player.take_damage(self.damage, self.pos)  # chặn đúng hướng vẫn giảm sát thương
            self.alive = False

    def draw(self, screen):
        if self.owner == "player":
            color = CYAN
        else:
            color = ORANGE if self.reflectable else RED
        pygame.draw.rect(screen, color, square(self.pos, self.size))


class Enemy:
    def __init__(self, kind, pos, hp_mult=1.0):
        self.kind = kind
        self.cfg = ENEMY_TYPES[kind]
        self.ai = self.cfg.get("ai", "melee")
        self.size = self.cfg["size"]
        self.pos = V(pos)
        self.hp = self.max_hp = self.cfg["hp"] * hp_mult
        self.state = "chase"  # chase -> windup -> recover -> chase
        self.attack = None    # "melee" | "shot" | "burst"
        self.timer = 0.0
        self.total = 1.0      # tổng thời gian báo đòn hiện tại
        self.cd = random.uniform(0.3, 1.0)
        self.burst_cd = self.cfg.get("burst_cd", 0) * 0.6
        self.vel = V(0, 0)
        self.flash = 0.0
 
    def reach(self, target_size):
        return self.cfg["range"] + (self.size + target_size) / 2
 
    def begin(self, attack, windup):
        self.state, self.attack = "windup", attack
        self.timer = self.total = windup
 
    def update(self, dt, player, projectiles):
        self.cd = max(0.0, self.cd - dt)
        self.burst_cd = max(0.0, self.burst_cd - dt)
        self.flash = max(0.0, self.flash - dt)
        self.pos += self.vel * dt
        self.vel *= max(0.0, 1 - 8 * dt)
 
        to = player.pos - self.pos
        dist = to.length()
 
        if self.state == "chase":
            self.think(dt, player, to, dist)
        elif self.state == "windup":
            self.timer -= dt
            if self.timer <= 0:
                self.finish_attack(player, projectiles, dist)
        else:  # recover
            self.timer -= dt
            if self.timer <= 0:
                self.state = "chase"
 
    def think(self, dt, player, to, dist):
        c = self.cfg
        if dist <= 0:
            return
        direction = to / dist
        if self.ai == "ranged":
            if dist > c["keep_max"]:
                self.pos += direction * c["speed"] * dt
            elif dist < c["keep_min"]:
                self.pos -= direction * c["speed"] * dt
            if self.cd <= 0 and dist <= c["keep_max"] + 80:
                self.begin("shot", c["windup"])
            return
 
        reach = self.reach(player.size)
        if dist > reach * 0.9:
            self.pos += direction * c["speed"] * dt
        if dist <= reach and self.cd <= 0:
            self.begin("melee", c["windup"])
        elif self.ai == "boss" and self.burst_cd <= 0:
            self.begin("burst", c["burst_windup"])
 
    def finish_attack(self, player, projectiles, dist):
        c = self.cfg
        if self.attack == "melee":
            if dist <= self.reach(player.size) * 1.1:
                player.take_damage(c["damage"], self.pos, self)
            self.cd = c["cooldown"]
        elif self.attack == "shot":
            d = player.pos - self.pos
            if d.length() > 0:
                projectiles.append(Projectile(self.pos, d, c["proj_speed"], c["damage"], reflectable = True))
            self.cd = c["cooldown"]
        elif self.attack == "burst":
            n = c["burst_count"]
            offset = random.uniform(0, 2 * math.pi / n)
            for i in range(n):
                a = offset + 2 * math.pi * i / n
                projectiles.append(Projectile(self.pos, V(math.cos(a), math.sin(a)),
                                              c["proj_speed"], c["proj_damage"], reflectable = False))
            self.burst_cd = c["burst_cd"]
            self.cd = max(self.cd, 0.8)  # tránh vừa bắn vòng đạn vừa đập ngay
        self.attack = None
        self.state, self.timer = "recover", c["recover"]
 
    def take_hit(self, dmg, from_pos):
        self.hp -= dmg
        self.flash = 0.12
        d = self.pos - from_pos
        if d.length() > 0:
            self.vel += d.normalize() * self.cfg["kb"] * 3
        if not self.cfg["armor"] and self.state == "windup":  # kẻ to/boss không bị ngắt đòn
            self.state, self.timer = "recover", 0.3
            self.attack = None
 
    def draw(self, screen):
        color = self.cfg["color"]
        if self.state == "windup":
            color = (255, 230, 90)
        if self.flash > 0:
            color = WHITE
        pygame.draw.rect(screen, color, square(self.pos, self.size))
 
        if self.state == "windup":  # khung ngoài + khung trong thu lớn dần = báo đòn
            progress = 1 - self.timer / self.total
            if self.attack == "melee":
                outer, col = self.size + 2 * self.cfg["range"], RED
            elif self.attack == "burst":
                outer, col = self.size * 1.8, ORANGE
            else:
                outer, col = self.size + 16, CYAN
            pygame.draw.rect(screen, col, square(self.pos, outer), 2)
            pygame.draw.rect(screen, col, square(self.pos, self.size + (outer - self.size) * progress), 1)
 
        # thanh máu
        bw = self.size
        bar = pygame.Rect(0, 0, bw, 5)
        bar.midbottom = (round(self.pos.x), round(self.pos.y - self.size / 2 - 6))
        pygame.draw.rect(screen, (60, 20, 20), bar)
        fill = bar.copy()
        fill.width = max(0, int(bw * self.hp / self.max_hp))
        pygame.draw.rect(screen, RED, fill)
 