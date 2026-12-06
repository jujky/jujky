"""
prank.py —— 朋友间的整蛊小游戏（纯娱乐，无恶意）

运行方式：python prank.py

玩法：
  1. 打开后是个看起来"正常"的窗口，点「点我看看」触发
  2. 照片会出现并满屏乱跑、旋转、缩放，鼠标越追越抓不到
  3. 伴随搞笑文字气泡 + 彩纸特效 + 音效
  4. 抓满 20 次或坚持 15 秒后显示「整蛊成功」
  5. 任何时候按 ESC 都能退出（开始界面直接退，追逐中跳过）

整蛊效果：
  - 照片随机变位、旋转、缩放，靠近鼠标会"逃跑"
  - 搞笑文字："抓不到~" "太慢啦!" 等
  - 彩纸 + 点击音效

注意：仅用于朋友间娱乐，请确保对方也能接受这种玩笑 :)
"""

import os
import math
import random
import pygame

# ---------- 基础设置 ----------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PHOTO_PATH = os.path.join(BASE_DIR, "photo", "DSC_0006.JPG")

SCREEN_W, SCREEN_H = 900, 600

# 配色（暖色活泼风）
C_BG = (28, 32, 48)
C_ACCENT = (233, 69, 96)
C_ACCENT_L = (255, 120, 145)
C_TEXT = (245, 245, 250)
C_SUB = (160, 162, 190)

pygame.init()
try:
    pygame.mixer.init()
    AUDIO_OK = True
except pygame.error:
    AUDIO_OK = False  # 没音频设备也能玩，只是没声音

screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
pygame.display.set_caption("一个普通的小程序")
clock = pygame.time.Clock()

# ---------- 字体（微软雅黑，避开符号乱码坑） ----------
_font_cache = {}


def F(size, bold=False):
    key = (size, bold)
    if key not in _font_cache:
        path = r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc"
        if os.path.exists(path):
            _font_cache[key] = pygame.font.Font(path, size)
        else:
            _font_cache[key] = pygame.font.Font(None, size)
    return _font_cache[key]


def txt(surf, text, x, y, size, color, bold=False, anchor="topleft"):
    s = F(size, bold).render(text, True, color)
    r = s.get_rect()
    if anchor == "center":
        r.center = (x, y)
    elif anchor == "midleft":
        r.midleft = (x, y)
    elif anchor == "topright":
        r.topright = (x, y)
    else:
        r.topleft = (x, y)
    surf.blit(s, r)


# ---------- 加载照片 ----------
def load_photo():
    try:
        img = pygame.image.load(PHOTO_PATH).convert()
        max_w, max_h = 300, 300
        w, h = img.get_size()
        scale = min(max_w / w, max_h / h)
        return pygame.transform.smoothscale(img, (int(w * scale), int(h * scale)))
    except Exception as exc:
        print("照片加载失败：%s" % exc)
        surf = pygame.Surface((280, 200))
        surf.fill((70, 80, 100))
        pygame.draw.rect(surf, (200, 200, 220), surf.get_rect(), 2)
        txt(surf, "照片加载失败", 140, 100, 20, C_TEXT, anchor="center")
        return surf


photo_base = load_photo()

# ---------- 音效（程序生成，无需外部文件） ----------
def make_beep(freq=440, duration=0.1, volume=0.3):
    if not AUDIO_OK:
        return None
    try:
        sample_rate = 22050
        n = int(sample_rate * duration)
        buf = bytearray(n)
        for i in range(n):
            val = int(120 * math.sin(2 * math.pi * freq * i / sample_rate) * (1 - i / n))
            buf[i] = max(0, min(255, 128 + val))
        sound = pygame.mixer.Sound(bytes(buf))
        sound.set_volume(volume)
        return sound
    except Exception:
        return None


sound_click = make_beep(680, 0.08, 0.25)
sound_pop = make_beep(880, 0.18, 0.2)

# ---------- 彩纸粒子 ----------
class Confetti:
    COLORS = [(233, 69, 96), (70, 150, 150), (255, 200, 80),
              (120, 180, 220), (180, 120, 220), (255, 255, 255)]

    def __init__(self):
        self.particles = []

    def burst(self, x, y, count=30):
        for _ in range(count):
            self.particles.append({
                "x": float(x), "y": float(y),
                "vx": random.uniform(-6, 6), "vy": random.uniform(-9, -2),
                "size": random.randint(4, 10), "color": random.choice(self.COLORS),
                "rot": random.uniform(0, 360), "vr": random.uniform(-12, 12),
            })

    def rain(self):
        self.particles.append({
            "x": float(random.randint(0, SCREEN_W)), "y": -12.0,
            "vx": random.uniform(-1.5, 1.5), "vy": random.uniform(2, 5),
            "size": random.randint(4, 10), "color": random.choice(self.COLORS),
            "rot": random.uniform(0, 360), "vr": random.uniform(-6, 6),
        })

    def update(self):
        for p in self.particles:
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["vy"] += 0.15
            p["rot"] += p["vr"]
        self.particles = [p for p in self.particles if p["y"] < SCREEN_H + 20]

    def draw(self, surf):
        for p in self.particles:
            s = pygame.Surface((p["size"], p["size"]), pygame.SRCALPHA)
            s.fill(p["color"])
            rotated = pygame.transform.rotate(s, p["rot"])
            surf.blit(rotated, (int(p["x"]), int(p["y"])))


confetti = Confetti()

# ---------- 游戏状态 ----------
class PrankGame:
    def __init__(self):
        self.state = "start"  # start / chase / end
        self.photo_x = SCREEN_W // 2
        self.photo_y = SCREEN_H // 2
        self.photo_angle = 0
        self.photo_scale = 1.0
        self.target_scale = 1.0
        self.vx = random.uniform(-3, 3)
        self.vy = random.uniform(-3, 3)
        self.click_count = 0
        self.start_time = 0
        self.bubbles = []
        self.btn_start = pygame.Rect(SCREEN_W // 2 - 110, 380, 220, 52)
        self.btn_end = pygame.Rect(SCREEN_W // 2 - 90, 430, 180, 46)

    def move_photo(self, mx, my):
        dx = self.photo_x - mx
        dy = self.photo_y - my
        dist = math.hypot(dx, dy)
        if 0 < dist < 160:  # 鼠标靠近就加速跑开
            self.vx += dx / dist * 2.6
            self.vy += dy / dist * 2.6

        speed = math.hypot(self.vx, self.vy)
        if speed > 7:
            self.vx = self.vx / speed * 7
            self.vy = self.vy / speed * 7

        self.photo_x += self.vx
        self.photo_y += self.vy

        pw, ph = photo_base.get_size()
        margin = 20
        if self.photo_x - pw // 2 < margin or self.photo_x + pw // 2 > SCREEN_W - margin:
            self.vx *= -1
            self.photo_x = max(margin + pw // 2, min(SCREEN_W - margin - pw // 2, self.photo_x))
        if self.photo_y - ph // 2 < margin + 50 or self.photo_y + ph // 2 > SCREEN_H - margin:
            self.vy *= -1
            self.photo_y = max(margin + ph // 2 + 50, min(SCREEN_H - margin - ph // 2, self.photo_y))

        if random.random() < 0.02:
            self.vx += random.uniform(-2, 2)
            self.vy += random.uniform(-2, 2)

        self.photo_angle += 2
        self.photo_scale += (self.target_scale - self.photo_scale) * 0.1
        if random.random() < 0.01:
            self.target_scale = random.uniform(0.7, 1.25)

    def on_click(self, mx, my):
        pw, ph = photo_base.get_size()
        pw = int(pw * self.photo_scale)
        ph = int(ph * self.photo_scale)
        rect = pygame.Rect(self.photo_x - pw // 2, self.photo_y - ph // 2, pw, ph)
        if rect.collidepoint(mx, my):
            self.click_count += 1
            self.photo_x = random.randint(220, SCREEN_W - 220)
            self.photo_y = random.randint(160, SCREEN_H - 160)
            self.vx = random.uniform(-5, 5)
            self.vy = random.uniform(-5, 5)
            confetti.burst(mx, my, 20)
            words = ["抓不到~", "太慢啦!", "嘿嘿", "再来!", "抓我呀~", "手速不行哦"]
            self.bubbles.append({"text": random.choice(words), "x": mx, "y": my - 30, "life": 1.0})
            if sound_click:
                sound_click.play()
            return True
        return False

    def draw(self, surf):
        mx, my = pygame.mouse.get_pos()

        if self.state == "start":
            txt(surf, "一个普通的小程序", SCREEN_W // 2, 175, 38, C_TEXT, True, anchor="center")
            txt(surf, "听说你想看看我的相册？", SCREEN_W // 2, 255, 20, C_SUB, anchor="center")
            hover = self.btn_start.collidepoint(mx, my)
            color = C_ACCENT if hover else (52, 58, 80)
            pygame.draw.rect(surf, color, self.btn_start, border_radius=26)
            pygame.draw.rect(surf, C_ACCENT_L, self.btn_start, 2, border_radius=26)
            txt(surf, "点 我 看 看", self.btn_start.centerx, self.btn_start.centery,
                20, C_TEXT if hover else C_ACCENT_L, True, anchor="center")
            txt(surf, "按 ESC 退出", SCREEN_W // 2, 525, 14, (110, 112, 140), anchor="center")

        elif self.state == "chase":
            rotated = pygame.transform.rotate(photo_base, self.photo_angle)
            scaled = pygame.transform.scale(
                rotated,
                (max(1, int(rotated.get_width() * self.photo_scale)),
                 max(1, int(rotated.get_height() * self.photo_scale))),
            )
            rect = scaled.get_rect(center=(int(self.photo_x), int(self.photo_y)))
            surf.blit(scaled, rect)

            for b in self.bubbles:
                b["y"] -= 1.2
                b["life"] -= 0.015
                txt(surf, b["text"], b["x"], b["y"], 22, C_ACCENT_L, True, anchor="center")
            self.bubbles = [b for b in self.bubbles if b["life"] > 0]

            txt(surf, "抓到我呀！", SCREEN_W // 2, 26, 24, C_TEXT, True, anchor="center")
            txt(surf, "点击次数：%d / 20" % self.click_count, SCREEN_W - 20, 28, 16,
                C_SUB, anchor="topright")
            txt(surf, "按 ESC 认输", 20, SCREEN_H - 28, 14, (110, 112, 140))

        elif self.state == "end":
            txt(surf, "整 蛊 成 功 !", SCREEN_W // 2, 190, 48, C_ACCENT, True, anchor="center")
            txt(surf, "开个玩笑，别打我~", SCREEN_W // 2, 270, 22, C_SUB, anchor="center")
            txt(surf, "你点了 %d 次都没抓到我" % self.click_count,
                SCREEN_W // 2, 330, 18, C_TEXT, anchor="center")
            hover = self.btn_end.collidepoint(mx, my)
            pygame.draw.rect(surf, C_ACCENT if hover else (52, 58, 80),
                             self.btn_end, border_radius=23)
            txt(surf, "放 过 我", self.btn_end.centerx, self.btn_end.centery,
                18, C_TEXT, True, anchor="center")
            txt(surf, "或按 ESC 退出", SCREEN_W // 2, 515, 14, (110, 112, 140), anchor="center")


game = PrankGame()

# ---------- 主循环 ----------
running = True
while running:
    clock.tick(60)
    mx, my = pygame.mouse.get_pos()

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if game.state == "start" or game.state == "end":
                    running = False
                else:
                    game.state = "end"  # 追逐中按 ESC 直接认输跳过
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if game.state == "start":
                if game.btn_start.collidepoint(mx, my):
                    game.state = "chase"
                    game.start_time = pygame.time.get_ticks()
                    confetti.burst(SCREEN_W // 2, SCREEN_H // 2, 60)
                    if sound_pop:
                        sound_pop.play()
            elif game.state == "chase":
                game.on_click(mx, my)
            elif game.state == "end":
                if game.btn_end.collidepoint(mx, my):
                    running = False

    if game.state == "chase":
        game.move_photo(mx, my)
        if random.random() < 0.12:
            confetti.rain()
        if game.click_count >= 20 or pygame.time.get_ticks() - game.start_time > 15000:
            game.state = "end"
            confetti.burst(SCREEN_W // 2, 190, 80)
            if sound_pop:
                sound_pop.play()

    confetti.update()

    # 绘制
    screen.fill(C_BG)
    for x in range(0, SCREEN_W, 60):
        pygame.draw.line(screen, (38, 43, 62), (x, 0), (x, SCREEN_H))
    for y in range(0, SCREEN_H, 60):
        pygame.draw.line(screen, (38, 43, 62), (0, y), (SCREEN_W, y))

    game.draw(screen)
    confetti.draw(screen)
    pygame.display.flip()

pygame.quit()
