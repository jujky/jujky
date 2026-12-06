# -*- coding: utf-8 -*-
"""
Music Player —— 基于 pygame / pygame.mixer.music 的音乐播放器（支持视频）

依赖：pygame、mutagen（读时长）、ffpyplayer（视频解码，支持 MKV/MP4 等）
    pip install pygame mutagen ffpyplayer

目录结构：
    music_play/
        mian.py      本程序（主入口）
        music/       把音乐/视频文件放这里
                     音频：mp3 / wav / ogg / m4a / flac / aac
                     视频：mkv / mp4 / avi / mov / wmv / flv / webm
        photo/       照片（自动作为可切换背景）：
                     · cover.jpg / cover.png     默认封面
                     · 其他图片自动作为背景，点「切换背景」循环

操作说明：
    鼠标：点列表切歌、拖动进度条和音量条、点击控制按钮、切换背景
    空格：播放 / 暂停      ← →：上一曲 / 下一曲
    ↑ ↓ ：音量 + / -        L ：切换播放模式       R ：重连音频设备
    也可以直接把音频/视频文件拖进窗口添加
    彩蛋：播放「穷开心」会自动触发整蛊小游戏（ESC 退出）
"""
import os
import sys
import time
import random
import math

import pygame

# ==================== 全局防报错保护（最先安装，越早越全） ====================
import Erroring
import Settings

# 打包成 exe 后，资源在临时解压目录，但配置/日志要写到 exe 所在目录
IS_FROZEN = getattr(sys, "frozen", False)
USER_CONFIG_DIR = os.path.dirname(sys.executable) if IS_FROZEN else os.path.dirname(os.path.abspath(__file__))
Erroring.set_config_dir(USER_CONFIG_DIR)
Settings.set_config_dir(USER_CONFIG_DIR)
Erroring.install()   # 之后所有未捕获异常都会被友好接管

# 可选依赖：用于精确读取音频时长；没有也能运行（回退到 Sound）
try:
    from mutagen import File as MutagenFile
except ImportError:
    MutagenFile = None

# 可选依赖：视频解码（ffpyplayer 自带 FFmpeg，支持 MKV/MP4 等）
try:
    from ffpyplayer.player import MediaPlayer
    HAS_VIDEO = True
except ImportError:
    MediaPlayer = None
    HAS_VIDEO = False

# ==================== 基础设置 ====================
# 打包后资源被解压到 sys._MEIPASS，让 BASE_DIR 指向那里读取焊入的歌曲和图片
if IS_FROZEN:
    BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MUSIC_DIR = os.path.join(BASE_DIR, "music")
PHOTO_DIR = os.path.join(BASE_DIR, "photo")
# 打包后允许在 exe 旁边放一个 music 文件夹追加自己的歌（可选）
EXTERNAL_MUSIC_DIR = os.path.join(USER_CONFIG_DIR, "music") if IS_FROZEN else None
AUDIO_FORMATS = (".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac")
VIDEO_FORMATS = (".mkv", ".mp4", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v")
FORMATS = AUDIO_FORMATS + VIDEO_FORMATS  # 扫描时包含音频和视频


def is_video(path):
    """判断文件是否为视频"""
    return path.lower().endswith(VIDEO_FORMATS)
for _d in (MUSIC_DIR, PHOTO_DIR):
    try:
        os.makedirs(_d, exist_ok=True)
    except OSError:
        pass  # 只读环境下用内置资源继续运行

pygame.init()


def init_audio():
    """初始化音频设备；找不到输出设备时返回 False，不崩溃"""
    try:
        if pygame.mixer.get_init():
            pygame.mixer.quit()
        pygame.mixer.init()
        return True
    except pygame.error as exc:
        print("音频初始化失败：%s" % exc)
        return False


AUDIO_OK = init_audio()   # 音频设备是否可用
SCREEN_W, SCREEN_H = 920, 600
screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
pygame.display.set_caption("Music Player  -  pygame")
clock = pygame.time.Clock()
MUSIC_END = pygame.USEREVENT + 1  # 音乐播放结束的自定义事件

# ==================== 配色（取自 photo 照片主色调） ====================
# 校服红 #BE4646 / 窗帘青 #466E6E / 藏青 #1E3246
C_RED = (190, 70, 70)          # 主强调色：校服红
C_RED_L = (232, 108, 102)      # 亮红：hover
C_TEAL = (70, 110, 110)        # 青色：窗帘青（辅助色）
C_TEAL_L = (110, 166, 163)     # 亮青
C_NAVY = (30, 50, 70)          # 藏青：面板底色
C_BG1 = (16, 30, 42)           # 背景渐变（藏青偏黑）
C_BG2 = (8, 16, 26)
C_PANEL = (24, 42, 58)         # 玻璃面板底色
C_PANEL2 = (38, 62, 80)
C_ACCENT = C_RED               # 兼容原变量名
C_ACCENT_L = C_RED_L
C_TEXT = (245, 244, 240)       # 暖白文字
C_SUB = (150, 172, 180)        # 青灰色次级文字
C_LINE = (62, 96, 110)         # 装饰描边

_font_cache = {}
# 优先使用 Windows 自带中文字体，保证中文正常显示
FONT_REGULAR = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_FALLBACK = r"C:\Windows\Fonts\simhei.ttf"


def F(size, bold=False):
    """缓存字体，避免每帧重复创建"""
    key = (size, bold)
    if key not in _font_cache:
        font = None
        candidates = ([FONT_BOLD, FONT_REGULAR, FONT_FALLBACK] if bold
                      else [FONT_REGULAR, FONT_FALLBACK])
        for path in candidates:
            if os.path.exists(path):
                try:
                    font = pygame.font.Font(path, size)
                    break
                except Exception:
                    pass
        if font is None:
            try:
                font = pygame.font.SysFont("microsoftyahei", size, bold=bold)
            except Exception:
                font = pygame.font.Font(None, size)
        _font_cache[key] = font
    return _font_cache[key]


def txt(surface, s, x, y, size=18, color=C_TEXT, bold=False, anchor="topleft"):
    """绘制一行文字，anchor 可用 topleft / center / midright 等 Rect 属性"""
    img = F(size, bold).render(str(s), True, color)
    rect = img.get_rect()
    setattr(rect, anchor, (x, y))
    surface.blit(img, rect)
    return rect


def duration_of(path):
    """读取音频总时长（秒），优先 mutagen，失败回退 pygame.mixer.Sound"""
    if MutagenFile is not None:
        try:
            a = MutagenFile(path)
            if a is not None and getattr(a, "info", None) is not None:
                return max(0, int(a.info.length))
        except Exception:
            pass
    try:
        return max(0, int(pygame.mixer.Sound(path).get_length()))
    except Exception:
        return 0


def fmt_time(sec):
    sec = max(0, int(sec))
    return "%02d:%02d" % (sec // 60, sec % 60)


def collect_backgrounds():
    """收集 photo 文件夹里所有图片作为背景候选（排除封面图）"""
    images = []
    if not os.path.isdir(PHOTO_DIR):
        return images
    for name in sorted(os.listdir(PHOTO_DIR)):
        lower = name.lower()
        if lower.startswith("cover") or lower.startswith("background"):
            continue
        if lower.endswith((".jpg", ".jpeg", ".png", ".bmp")):
            images.append(os.path.join(PHOTO_DIR, name))
    return images


def build_background(path, veil_alpha=105):
    """把指定照片处理成窗口背景：居中裁剪 + 轻度暗化（alpha 越低照片越清晰）"""
    bg = pygame.Surface((SCREEN_W, SCREEN_H))
    # 底色渐变兜底
    for y in range(SCREEN_H):
        t = y / SCREEN_H
        color = tuple(int(C_BG1[i] * (1 - t) + C_BG2[i] * t) for i in range(3))
        pygame.draw.line(bg, color, (0, y), (SCREEN_W, y))

    if path and os.path.exists(path):
        try:
            # 居中裁剪成窗口比例
            photo = pygame.image.load(path).convert()
            pw, ph = photo.get_size()
            target_ratio = SCREEN_W / SCREEN_H
            if pw / ph > target_ratio:
                new_w = int(ph * target_ratio)
                photo = pygame.transform.smoothscale(photo, (new_w, ph)).subsurface(
                    ((new_w - SCREEN_W) // 2, 0), (SCREEN_W, SCREEN_H))
            else:
                new_h = int(pw / target_ratio)
                photo = pygame.transform.smoothscale(photo, (pw, new_h)).subsurface(
                    (0, (new_h - SCREEN_H) // 2), (SCREEN_W, SCREEN_H))
            photo = pygame.transform.smoothscale(photo, (SCREEN_W, SCREEN_H))
            # 轻度暗化 + 藏青色滤镜（透明度降低，照片更清晰）
            veil = pygame.Surface((SCREEN_W, SCREEN_H))
            veil.fill(C_BG2)
            veil.set_alpha(veil_alpha)
            photo.blit(veil, (0, 0))
            bg.blit(photo, (0, 0))
        except (pygame.error, ValueError):
            pass
    return bg


BG_IMAGES = collect_backgrounds()
BG_SURFACES = [build_background(p) for p in BG_IMAGES] or [build_background(None)]
BG_INDEX = 0


def current_background():
    """当前背景 Surface"""
    return BG_SURFACES[BG_INDEX % len(BG_SURFACES)]


def load_cover(song, size=(150, 150)):
    """封面优先级：同名图片 > photo/cover.* > 默认音符图案"""
    candidates = []
    if song:
        base = os.path.splitext(song)[0]
        for ext in (".jpg", ".png", ".jpeg", ".bmp"):
            candidates.extend((base + ext, base + ext.upper()))
    for name in ("cover.jpg", "cover.png", "cover.jpeg", "cover.bmp"):
        candidates.append(os.path.join(PHOTO_DIR, name))
    for p in candidates:
        if os.path.exists(p):
            try:
                return pygame.transform.scale(pygame.image.load(p).convert(), size)
            except pygame.error:
                pass
    # 默认封面：藏青渐变 + 红青撞色音符
    surf = pygame.Surface(size)
    for y in range(size[1]):
        t = y / size[1]
        pygame.draw.line(
            surf,
            (int(C_NAVY[0] + 20 * t), int(C_NAVY[1] + 30 * t), int(C_NAVY[2] + 28 * t)),
            (0, y), (size[0], y),
        )
    note = C_RED_L
    pygame.draw.circle(surf, note, (size[0] // 2, size[1] // 2 + 18), 26)
    pygame.draw.circle(surf, note, (size[0] // 2 + 18, size[1] // 2 + 30), 18)
    pygame.draw.rect(surf, note, (size[0] // 2 + 2, size[1] // 2 - 28, 8, 52))
    # 青色装饰弧线
    pygame.draw.arc(surf, C_TEAL_L, (10, 10, size[0] - 20, size[1] - 20), 3.5, 5.9, 2)
    return surf


# ==================== 视频播放核心（ffpyplayer） ====================
class VideoPlayer:
    """封装 ffpyplayer，提供与音频播放器一致的控制接口"""

    def __init__(self):
        self.mp = None
        self.frame_surface = None   # 当前视频帧（pygame Surface）
        self.frame_rect = None      # 视频原始尺寸
        self.duration = 0
        self.ended = False
        self.scale_cache = None     # SWScale 缓存（非 rgb24 格式时用）

    def load(self, path, volume=0.7):
        """加载视频文件并播放"""
        self.close()
        if not HAS_VIDEO:
            return False
        try:
            # 保留音频输出（真实环境有声）；ff_opts 里指定音量
            self.mp = MediaPlayer(path, ff_opts={"volume": volume})
            meta = self.mp.get_metadata()
            self.duration = meta.get("duration") or 0
            self.frame_surface = None
            self.frame_rect = None
            self.scale_cache = None
            self.ended = False
            return True
        except Exception as exc:
            print("视频加载失败：%s" % exc)
            self.mp = None
            return False

    def update(self):
        """取最新视频帧并转成 Surface；返回是否到达结尾"""
        if not self.mp:
            return False
        # ffpyplayer 的元数据需要片刻才加载完，首次更新时补读时长
        if not self.duration:
            meta = self.mp.get_metadata()
            self.duration = meta.get("duration") or 0
        try:
            frame, val = self.mp.get_frame()
        except Exception:
            return False
        if val == "eof":
            self.ended = True
            return True
        if frame is None:
            return False
        img, pts = frame
        try:
            w, h = img.get_size()
            pix_fmt = img.get_pixel_format()
            if pix_fmt == "rgb24":
                rgb = img.to_bytearray()[0]
                self.frame_surface = pygame.image.frombuffer(rgb, (w, h), "RGB")
            else:
                # 其他像素格式用 SWScale 转成 rgb24
                from ffpyplayer.pic import SWScale
                if self.scale_cache is None or self.scale_cache[0] != (w, h, pix_fmt):
                    self.scale_cache = ((w, h, pix_fmt), SWScale(w, h, pix_fmt, ofmt="rgb24"))
                scaled = self.scale_cache[1].scale(img)
                self.frame_surface = pygame.image.frombuffer(scaled.to_bytearray()[0], (w, h), "RGB")
            self.frame_rect = (w, h)
        except Exception as exc:
            print("视频帧转换失败：%s" % exc)
        return False

    def play(self):
        if self.mp:
            self.mp.set_pause(False)
            self.ended = False

    def pause(self):
        if self.mp:
            self.mp.set_pause(True)

    def resume(self):
        if self.mp:
            self.mp.set_pause(False)

    def stop(self):
        self.close()

    def seek(self, sec):
        if self.mp:
            try:
                self.mp.seek(max(0, sec), relative=False)
                # seek 后必须清除 eof 标志：否则单曲循环重播时每帧都会触发 on_end
                self.ended = False
            except Exception:
                pass

    def set_volume(self, value):
        if self.mp:
            try:
                self.mp.set_volume(max(0.0, min(1.0, value)))
            except Exception:
                pass

    def get_pos(self):
        if not self.mp:
            return 0
        try:
            return max(0, int(self.mp.get_pts()))
        except Exception:
            return 0

    def close(self):
        if self.mp:
            try:
                self.mp.close_player()
            except Exception:
                pass
            self.mp = None
        self.frame_surface = None
        self.frame_rect = None      # 释放尺寸状态，避免切歌瞬间显示上一部的信息
        self.scale_cache = None
        self.duration = 0
        self.ended = False


# ==================== 整蛊覆盖层（播放「穷开心」时触发） ====================
PRANK_TRIGGER = "穷开心"          # 文件名包含此关键词时触发整蛊
PRANK_PHOTO = os.path.join(PHOTO_DIR, "DSC_0006.JPG")  # 整蛊用的照片


class PrankOverlay:
    """满屏乱跑躲鼠标的整蛊覆盖层，播放「穷开心」时启动。

    作为覆盖层画在主界面之上，视频仍照常播放。
    state: "off" 关闭 / "chase" 追逐 / "success" 揭晓
    """

    def __init__(self):
        self.state = "off"
        self.photo = None
        self.x = self.y = 0
        self.vx = self.vy = 0
        self.angle = 0
        self.scale = 1.0
        self.target_scale = 1.0
        self.clicks = 0
        self.bubbles = []
        self.particles = []
        self.start_time = 0
        self.success_time = 0
        self.btn_exit = pygame.Rect(SCREEN_W // 2 - 80, 448, 160, 44)
        self._load_photo()

    def _load_photo(self):
        try:
            img = pygame.image.load(PRANK_PHOTO).convert()
            w, h = img.get_size()
            scale = min(300 / w, 300 / h)
            self.photo = pygame.transform.smoothscale(img, (int(w * scale), int(h * scale)))
        except Exception as exc:
            print("整蛊照片加载失败：%s" % exc)
            self.photo = None

    def start(self):
        if self.photo is None:
            self._load_photo()
        self.state = "chase"
        self.x, self.y = SCREEN_W // 2, SCREEN_H // 2
        self.vx, self.vy = random.uniform(-4, 4), random.uniform(-4, 4)
        self.angle = 0
        self.scale = self.target_scale = 1.0
        self.clicks = 0
        self.bubbles = []
        self.particles = []
        self.start_time = pygame.time.get_ticks()
        for _ in range(60):
            self._add_particle(SCREEN_W // 2, SCREEN_H // 2)

    def stop(self):
        self.state = "off"

    def is_active(self):
        return self.state != "off"

    def _add_particle(self, x, y):
        colors = [(233, 69, 96), (70, 150, 150), (255, 200, 80),
                  (120, 180, 220), (180, 120, 220), (255, 255, 255)]
        self.particles.append({
            "x": float(x), "y": float(y),
            "vx": random.uniform(-6, 6), "vy": random.uniform(-9, -2),
            "size": random.randint(4, 10), "color": random.choice(colors),
            "rot": random.uniform(0, 360), "vr": random.uniform(-12, 12),
        })

    def update(self, mx, my):
        if self.state == "off":
            return
        now = pygame.time.get_ticks()

        if self.state == "chase":
            # 照片逃跑逻辑
            dx, dy = self.x - mx, self.y - my
            dist = math.hypot(dx, dy)
            if 0 < dist < 170:
                self.vx += dx / dist * 2.8
                self.vy += dy / dist * 2.8
            speed = math.hypot(self.vx, self.vy)
            if speed > 8:
                self.vx = self.vx / speed * 8
                self.vy = self.vy / speed * 8
            self.x += self.vx
            self.y += self.vy

            pw, ph = self.photo.get_size() if self.photo else (300, 300)
            margin = 15
            if self.x - pw // 2 < margin or self.x + pw // 2 > SCREEN_W - margin:
                self.vx *= -1
                self.x = max(margin + pw // 2, min(SCREEN_W - margin - pw // 2, self.x))
            if self.y - ph // 2 < margin + 44 or self.y + ph // 2 > SCREEN_H - margin:
                self.vy *= -1
                self.y = max(margin + ph // 2 + 44, min(SCREEN_H - margin - ph // 2, self.y))

            if random.random() < 0.02:
                self.vx += random.uniform(-2, 2)
                self.vy += random.uniform(-2, 2)
            self.angle += 2
            self.scale += (self.target_scale - self.scale) * 0.1
            if random.random() < 0.01:
                self.target_scale = random.uniform(0.7, 1.25)

            if random.random() < 0.12:
                self._add_particle(random.randint(0, SCREEN_W), -12)
            for b in self.bubbles:
                b["y"] -= 1.2
                b["life"] -= 0.015
            self.bubbles = [b for b in self.bubbles if b["life"] > 0]

            if self.clicks >= 20 or now - self.start_time > 15000:
                self.state = "success"
                self.success_time = now
                for _ in range(80):
                    self._add_particle(SCREEN_W // 2, 190)

        elif self.state == "success":
            if now - self.success_time > 5000:   # 5 秒后自动关闭
                self.state = "off"

        # 粒子更新
        for p in self.particles:
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["vy"] += 0.15
            p["rot"] += p["vr"]
        self.particles = [p for p in self.particles if p["y"] < SCREEN_H + 20]

    def on_click(self, mx, my):
        if self.state == "chase":
            pw, ph = self.photo.get_size() if self.photo else (300, 300)
            pw, ph = int(pw * self.scale), int(ph * self.scale)
            rect = pygame.Rect(self.x - pw // 2, self.y - ph // 2, pw, ph)
            if rect.collidepoint(mx, my):
                self.clicks += 1
                self.x = random.randint(220, SCREEN_W - 220)
                self.y = random.randint(160, SCREEN_H - 160)
                self.vx, self.vy = random.uniform(-5, 5), random.uniform(-5, 5)
                for _ in range(20):
                    self._add_particle(mx, my)
                words = ["抓不到~", "太慢啦!", "嘿嘿", "再来!", "抓我呀~", "手速不行哦"]
                self.bubbles.append({"text": random.choice(words), "x": mx, "y": my - 30, "life": 1.0})
                return True
        elif self.state == "success":
            if self.btn_exit.collidepoint(mx, my):
                self.state = "off"
            return True
        return False

    def draw(self, surf):
        if self.state == "off":
            return
        mx, my = pygame.mouse.get_pos()

        if self.state == "chase":
            if self.photo:
                rotated = pygame.transform.rotate(self.photo, self.angle)
                scaled = pygame.transform.scale(
                    rotated,
                    (max(1, int(rotated.get_width() * self.scale)),
                     max(1, int(rotated.get_height() * self.scale))),
                )
                rect = scaled.get_rect(center=(int(self.x), int(self.y)))
                surf.blit(scaled, rect)

            for b in self.bubbles:
                txt(surf, b["text"], b["x"], b["y"], 22, C_ACCENT_L, True, anchor="center")

            # 顶部提示条
            bar = pygame.Rect(0, 0, SCREEN_W, 46)
            shade = pygame.Surface((SCREEN_W, 46), pygame.SRCALPHA)
            shade.fill((20, 24, 40, 210))
            surf.blit(shade, (0, 0))
            txt(surf, "抓 到 我 呀 ！", SCREEN_W // 2, 23, 24, C_TEXT, True, anchor="center")
            txt(surf, "点击 %d / 20" % self.clicks, SCREEN_W - 20, 23, 16, C_ACCENT_L,
                anchor="topright")
            txt(surf, "ESC 认输", 20, 23, 15, C_SUB, anchor="midleft")
        else:
            shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
            shade.fill((20, 24, 40, 170))
            surf.blit(shade, (0, 0))
            txt(surf, "整 蛊 成 功 !", SCREEN_W // 2, 175, 48, C_ACCENT, True, anchor="center")
            txt(surf, "开个玩笑，别打我~", SCREEN_W // 2, 255, 22, C_SUB, anchor="center")
            txt(surf, "你点了 %d 次都没抓到我" % self.clicks,
                SCREEN_W // 2, 320, 18, C_TEXT, anchor="center")
            hover = self.btn_exit.collidepoint(mx, my)
            pygame.draw.rect(surf, C_ACCENT if hover else (52, 58, 80),
                             self.btn_exit, border_radius=22)
            txt(surf, "放 过 我", self.btn_exit.centerx, self.btn_exit.centery,
                18, C_TEXT, True, anchor="center")

        # 彩纸画在最上层
        for p in self.particles:
            s = pygame.Surface((p["size"], p["size"]), pygame.SRCALPHA)
            s.fill(p["color"])
            surf.blit(pygame.transform.rotate(s, p["rot"]), (int(p["x"]), int(p["y"])))


prank = PrankOverlay()


# ==================== 播放核心 ====================
class MusicPlayer:
    MODE_NAMES = ("列表循环", "单曲循环", "随机播放")

    def __init__(self):
        self.songs = []
        self.index = -1
        self.mode = 0          # 0 列表循环 / 1 单曲循环 / 2 随机
        self.volume = 0.7
        self.state = "stopped"  # stopped / playing / paused
        self.duration = 0
        self.cover = None
        self.video = VideoPlayer()      # 视频播放器
        self.is_video_playing = False   # 当前是否在播视频
        self._loaded_at = 0.0           # 最近一次 load 的时间，用于过滤残留结束事件
        if AUDIO_OK:
            pygame.mixer.music.set_volume(self.volume)
            pygame.mixer.music.set_endevent(MUSIC_END)
        self.scan()

    def audio_ready(self):
        """音频设备是否就绪（全局状态 + mixer 已初始化）"""
        return AUDIO_OK and pygame.mixer.get_init() is not None

    def scan(self):
        """扫描内置 music 文件夹（打包后焊在 exe 内）+ exe 旁的外部 music 文件夹"""
        dirs = [MUSIC_DIR]
        if EXTERNAL_MUSIC_DIR and os.path.isdir(EXTERNAL_MUSIC_DIR) \
                and os.path.abspath(EXTERNAL_MUSIC_DIR) != os.path.abspath(MUSIC_DIR):
            dirs.append(EXTERNAL_MUSIC_DIR)
        for folder in dirs:
            try:
                for name in sorted(os.listdir(folder)):
                    if name.lower().endswith(FORMATS):
                        p = os.path.join(folder, name)
                        if p not in self.songs:
                            self.songs.append(p)
            except OSError:
                pass
        if self.songs:
            self.load(0)

    def add_songs(self, paths):
        added = 0
        for p in paths:
            p = os.path.abspath(p)
            if (os.path.isfile(p) and p.lower().endswith(FORMATS)
                    and p not in self.songs):
                self.songs.append(p)
                added += 1
        if added and self.index < 0:
            self.load(0)
        return added

    def load(self, index, autoplay=True):
        """加载指定曲目。autoplay=False 时只选中不播放（供「选歌即播放」关闭时使用）"""
        if not 0 <= index < len(self.songs):
            return
        # 先停掉当前播放
        if self.is_video_playing:
            self.video.close()
        elif self.audio_ready():
            pygame.mixer.music.stop()

        # 关键：stop() 会 post 一个残留的 MUSIC_END，若不清除，
        # 下一帧会被误判成"新歌播放完毕"而立刻又切歌（表现为刚播一帧就跳走）。
        pygame.event.clear(MUSIC_END)
        self._loaded_at = time.time()

        self.index = index
        path = self.songs[index]
        self.cover = load_cover(path)

        # 彩蛋：播放「穷开心」时触发整蛊（可在设置里关闭），切到别的歌则关闭
        # 用 globals().get 防御：__init__ 首次 scan 时 settings 尚未创建
        _settings = globals().get("settings")
        _prank_on = _settings.get("prank", True) if _settings else True
        if PRANK_TRIGGER in os.path.basename(path) and _prank_on:
            prank.start()
        else:
            prank.stop()

        if is_video(path):
            # ---- 视频 ----
            if not HAS_VIDEO:
                print("视频播放需要 ffpyplayer：pip install ffpyplayer")
                self.state = "stopped"
                return
            if self.video.load(path, self.volume):
                self.duration = self.video.duration or duration_of(path)
                self.is_video_playing = True
                if autoplay:
                    self.state = "playing"
                else:
                    self.video.pause()      # ffpyplayer 创建后自动播放，需主动暂停
                    self.state = "paused"
            else:
                self.is_video_playing = False
                self.duration = 0
                self.state = "stopped"
        else:
            # ---- 音频 ----
            self.is_video_playing = False
            self.duration = duration_of(path)
            if not self.audio_ready():
                self.state = "stopped"
                return
            try:
                pygame.mixer.music.load(path)
            except pygame.error as exc:
                print("加载失败：%s -> %s" % (path, exc))
                self.state = "stopped"
                return
            if autoplay:
                self.play()
            else:
                self.state = "stopped"   # 已 load 但未 play，按空格从头播放

    def play(self):
        if not self.songs:
            return
        if self.is_video_playing:
            self.video.play()
            self.state = "playing"
            return
        if not self.audio_ready():
            return
        try:
            pygame.mixer.music.play()
            self.state = "playing"
        except pygame.error as exc:
            print("播放失败：%s" % exc)
            self.state = "stopped"

    def toggle(self):
        if not self.songs:
            return
        if self.is_video_playing:
            if self.state == "playing":
                self.video.pause()
                self.state = "paused"
            else:
                self.video.resume()
                self.state = "playing"
            return
        if not self.audio_ready():
            return
        if self.state == "playing":
            pygame.mixer.music.pause()
            self.state = "paused"
        elif self.state == "paused":
            pygame.mixer.music.unpause()
            self.state = "playing"
        else:
            self.play()

    def stop(self):
        if self.is_video_playing:
            self.video.stop()
        elif self.songs and self.audio_ready():
            pygame.mixer.music.stop()
        self.state = "stopped"

    def update_video(self):
        """每帧调用：取视频最新画面，返回是否播放结束"""
        if self.is_video_playing and self.state == "playing":
            return self.video.update()
        return False

    def next_song(self, auto=False):
        if not self.songs:
            return
        # 单曲循环只在“自然播放结束”时生效，手动点下一曲仍然切歌
        if auto and self.mode == 1:
            if self.is_video_playing:
                self.video.seek(0)          # 视频到末尾后需回到开头才能重播（seek 内已清 ended）
                self.video.play()           # 显式解除 eof 暂停态并复位标志
                self.state = "playing"
            else:
                self.play()
            return
        if self.mode == 2:
            idx = random.randrange(len(self.songs))
            if idx == self.index and len(self.songs) > 1:
                idx = (idx + 1) % len(self.songs)
        else:
            idx = (self.index + 1) % len(self.songs)
        self.load(idx)

    def prev_song(self):
        if self.songs:
            self.load((self.index - 1) % len(self.songs))

    def cycle_mode(self):
        self.mode = (self.mode + 1) % 3

    def set_volume(self, value):
        self.volume = max(0.0, min(1.0, value))
        if self.is_video_playing:
            self.video.set_volume(self.volume)
        elif self.audio_ready():
            pygame.mixer.music.set_volume(self.volume)

    def get_pos(self):
        """已播放秒数"""
        if self.is_video_playing:
            return self.video.get_pos()
        if not self.audio_ready():
            return 0
        return max(0, pygame.mixer.music.get_pos() // 1000)

    def seek(self, sec):
        if not self.songs:
            return
        if self.is_video_playing:
            self.video.seek(sec)
            return
        if not self.audio_ready():
            return
        try:
            pygame.mixer.music.set_pos(max(0, sec))
        except pygame.error:
            pass  # 部分格式（如某些 MP3）不支持精确定位

    def on_end(self):
        # 去抖：切歌后极短时间内到达的结束事件多为上一首的残留，忽略掉，
        # 否则会出现"刚播一帧就自动切歌"的连环跳歌。
        if time.time() - self._loaded_at < 0.35:
            return
        self.state = "stopped"
        self.next_song(auto=True)


player = MusicPlayer()

# ==================== 设置面板（VSCode 风格） ====================
def _apply_setting(key, value):
    """设置项改变时的即时联动"""
    if key == "error_guard":
        Erroring.set_guard(value)
    elif key == "volume":
        player.set_volume(value)
    elif key == "loop_mode":
        try:
            _m = int(value)
            player.mode = _m if 0 <= _m <= 2 else 0
        except (TypeError, ValueError):
            player.mode = 0
    elif key == "panel_alpha":
        pass  # 绘制时直接读 settings.get，无需额外动作
    # prank / autoplay / show_hints 在对应逻辑处读取 settings.get


settings = Settings.SettingsPanel(screen, on_change=_apply_setting)
# 启动时应用一次已保存的设置（Settings 内部已做类型钳制，这里再兜一层底）
try:
    Erroring.set_guard(settings.get("error_guard", True))
    player.set_volume(settings.get("volume", 0.7))
    _mode = int(settings.get("loop_mode", 0) or 0)
    player.mode = _mode if 0 <= _mode <= 2 else 0
except Exception:
    Erroring.set_guard(True)
    player.set_volume(0.7)
    player.mode = 0

# ==================== 界面布局 ====================
LIST_RECT = pygame.Rect(20, 72, 340, 502)
DETAIL_RECT = pygame.Rect(380, 72, 520, 502)
COVER_RECT = pygame.Rect(410, 102, 150, 150)
VIDEO_RECT = pygame.Rect(410, 100, 460, 180)   # 视频显示区（保持比例黑边填充）
PROGRESS_RECT = pygame.Rect(410, 288, 460, 8)
VOLUME_RECT = pygame.Rect(410, 438, 160, 8)
BTN_PREV = pygame.Rect(468, 344, 56, 56)
BTN_PLAY = pygame.Rect(548, 334, 76, 76)
BTN_NEXT = pygame.Rect(648, 344, 56, 56)
BTN_STOP = pygame.Rect(730, 352, 40, 40)
BTN_MODE = pygame.Rect(700, 424, 160, 36)
BTN_ADD = pygame.Rect(790, 18, 108, 36)
BTN_BG = pygame.Rect(660, 18, 116, 36)
BTN_SETTINGS = pygame.Rect(600, 18, 46, 36)  # 齿轮设置按钮
BTN_QUIT = pygame.Rect(SCREEN_W - 34, SCREEN_H - 34, 26, 26)  # 右下角隐藏关闭按钮
ITEM_H = 38
LIST_TOP = 122
LIST_CLIP = pygame.Rect(26, 118, 328, 442)
VISIBLE_ITEMS = LIST_CLIP.height // ITEM_H

ui = {"scroll": 0, "drag_progress": False, "pending_seek": None, "drag_volume": False,
      "audio_message": "", "audio_message_time": 0, "bg_message": "", "bg_message_time": 0}


def draw_note(surf, x, y, color, scale=1.0):
    """用几何图形画音符（避免字体不支持特殊字符）"""
    s = scale
    # 两个实心符头（倾斜的椭圆）
    pygame.draw.ellipse(surf, color, (int(x - 10 * s), int(y - 21 * s), int(14 * s), int(11 * s)))
    pygame.draw.ellipse(surf, color, (int(x + 2 * s), int(y - 28 * s), int(14 * s), int(11 * s)))
    # 符干（连接两个符头）
    pygame.draw.rect(surf, color, (int(x + 12 * s), int(y - 27 * s), int(3 * s), int(26 * s)))
    pygame.draw.rect(surf, color, (int(x - 10 * s), int(y - 20 * s), int(3 * s), int(25 * s)))
    # 符尾连线
    pygame.draw.rect(surf, color, (int(x - 10 * s), int(y - 21 * s), int(22 * s), int(3 * s)))


def draw_pause_bars(surf, x, y, color, scale=1.0):
    """画暂停的双竖条"""
    s = scale
    pygame.draw.rect(surf, color, (int(x - 8 * s), int(y - 10 * s), int(5 * s), int(20 * s)), border_radius=2)
    pygame.draw.rect(surf, color, (int(x + 3 * s), int(y - 10 * s), int(5 * s), int(20 * s)), border_radius=2)


def draw_stop_square(surf, x, y, color, size=12):
    pygame.draw.rect(surf, color, (x - size // 2, y - size // 2, size, size), border_radius=2)


def draw_loop(surf, x, y, color, scale=1.0):
    """画循环箭头标志（两段圆弧 + 箭头）"""
    s = scale
    r = int(9 * s)
    pygame.draw.arc(surf, color, (x - r - 2, y - r, r * 2, r * 2), 0.4, 5.4, 2)
    pygame.draw.arc(surf, color, (x - r + 2, y - r + 3, r * 2, r * 2), 3.5, 2.5, 2)
    pygame.draw.polygon(surf, color, [(x + r, y - r + 1), (x + r - 6 * s, y - r - 2), (x + r - 5 * s, y - r + 6)])


def draw_plus(surf, x, y, color, size=11):
    pygame.draw.rect(surf, color, (x - 1, y - size // 2, 2, size))
    pygame.draw.rect(surf, color, (x - size // 2, y - 1, size, 2))


def draw_rect_icon(surf, x, y, color):
    """画一个相框图标（背景切换按钮用）"""
    pygame.draw.rect(surf, color, (x - 8, y - 7, 16, 13), 1, border_radius=2)
    pygame.draw.circle(surf, color, (x - 4, y - 3), 2)
    pygame.draw.line(surf, color, (x - 7, y + 5), (x - 2, y + 1), 1)


def glass_panel(surf, rect, radius=16, alpha=205, border=C_LINE):
    """半透明玻璃质感面板 + 柔和阴影 + 顶部高光描边"""
    shadow = pygame.Surface((rect.width + 8, rect.height + 8), pygame.SRCALPHA)
    shadow.fill((0, 0, 0, 60))
    surf.blit(shadow, (rect.x - 4, rect.y - 2))
    layer = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    layer.fill((*C_PANEL, alpha))
    surf.blit(layer, rect.topleft)
    pygame.draw.rect(surf, border, rect, 1, border_radius=radius)
    # 顶部高光条
    highlight = pygame.Surface((rect.width - 24, 2), pygame.SRCALPHA)
    highlight.fill((*C_TEAL_L, 45))
    surf.blit(highlight, (rect.x + 12, rect.y + 1))


def draw_button(surf, rect, label="", active=False, radius=10, size=17):
    hover = rect.collidepoint(pygame.mouse.get_pos())
    color = C_RED if (hover or active) else C_PANEL2
    if hover or active:
        glow = pygame.Surface((rect.width + 10, rect.height + 10), pygame.SRCALPHA)
        glow.fill((*C_RED, 45))
        surf.blit(glow, (rect.x - 5, rect.y - 5))
    pygame.draw.rect(surf, color, rect, border_radius=radius)
    pygame.draw.rect(surf, C_TEAL_L if (hover or active) else C_LINE,
                     rect, 1, border_radius=radius)
    if label:
        txt(surf, label, rect.centerx, rect.centery, size,
            (255, 255, 255) if (hover or active) else C_TEXT, anchor="center")
    return hover


def draw_icon_button(surf, rect, kind, hover):
    center = rect.center
    color = C_RED_L if hover else C_RED
    if kind == "play":
        # 发光光晕
        glow = pygame.Surface((96, 96), pygame.SRCALPHA)
        pygame.draw.circle(glow, (*C_RED, 70 if hover else 40), (48, 48), 46)
        surf.blit(glow, (center[0] - 48, center[1] - 48))
        pygame.draw.circle(surf, color, center, 36)
        pygame.draw.circle(surf, C_TEAL_L, center, 36, 2)
        if player.state == "playing":
            pygame.draw.rect(surf, (255, 255, 255), (center[0] - 11, center[1] - 13, 7, 26), border_radius=2)
            pygame.draw.rect(surf, (255, 255, 255), (center[0] + 4, center[1] - 13, 7, 26), border_radius=2)
        else:
            pygame.draw.polygon(surf, (255, 255, 255), [
                (center[0] - 9, center[1] - 14),
                (center[0] - 9, center[1] + 14),
                (center[0] + 14, center[1]),
            ])
    elif kind in ("prev", "next"):
        pygame.draw.circle(surf, color, center, 26)
        if kind == "prev":
            pygame.draw.rect(surf, (255, 255, 255), (center[0] - 12, center[1] - 10, 5, 20), border_radius=2)
            pts = [(center[0] + 10, center[1] - 11), (center[0] - 4, center[1]), (center[0] + 10, center[1] + 11)]
        else:
            pygame.draw.rect(surf, (255, 255, 255), (center[0] + 7, center[1] - 10, 5, 20), border_radius=2)
            pts = [(center[0] - 10, center[1] - 11), (center[0] + 4, center[1]), (center[0] - 10, center[1] + 11)]
        pygame.draw.polygon(surf, (255, 255, 255), pts)


def draw_ui():
    mx, my = pygame.mouse.get_pos()
    screen.blit(current_background(), (0, 0))

    # ---- 顶部标题栏 ----
    # 左侧装饰竖条（青色）
    pygame.draw.rect(screen, C_TEAL_L, (22, 18, 4, 40), border_radius=2)
    txt(screen, "Music Player", 36, 16, 30, C_TEXT, True)
    draw_note(screen, 43, 60, C_TEAL_L, 0.55)
    txt(screen, "听见美好", 58, 54, 14, C_TEAL_L)
    # 背景切换按钮
    draw_button(screen, BTN_BG, "  切换背景", radius=10, size=15)
    draw_rect_icon(screen, BTN_BG.x + 14, BTN_BG.centery, C_TEXT)
    draw_button(screen, BTN_ADD, "  添加音乐")
    draw_plus(screen, BTN_ADD.x + 16, BTN_ADD.centery, C_TEXT, 10)
    # 齿轮设置按钮（悬停时高亮）
    gear_hover = BTN_SETTINGS.collidepoint(mx, my)
    if gear_hover:
        pygame.draw.rect(screen, C_PANEL2, BTN_SETTINGS, border_radius=8)
    Settings.SettingsPanel.draw_gear(screen, BTN_SETTINGS.centerx, BTN_SETTINGS.centery,
                                     11, C_TEAL_L if gear_hover else C_SUB, C_PANEL)

    # 面板（玻璃质感，透明度由设置面板控制）
    try:
        panel_alpha = int(settings.get("panel_alpha", 150))
    except (TypeError, ValueError):
        panel_alpha = 150
    panel_alpha = max(60, min(235, panel_alpha))
    glass_panel(screen, LIST_RECT, radius=16, alpha=panel_alpha)
    glass_panel(screen, DETAIL_RECT, radius=16, alpha=panel_alpha)

    # ---- 播放列表 ----
    txt(screen, "播放列表", 38, 84, 19, C_TEXT, True)
    txt(screen, "%d 首" % len(player.songs), LIST_RECT.right - 38, 87, 15, C_TEAL_L, anchor="topright")
    pygame.draw.line(screen, C_LINE, (38, 113), (LIST_RECT.right - 38, 113))
    old_clip = screen.get_clip()
    screen.set_clip(LIST_CLIP)
    for i, path in enumerate(player.songs):
        y = LIST_TOP + i * ITEM_H - ui["scroll"] * ITEM_H
        if y + ITEM_H < LIST_CLIP.top or y > LIST_CLIP.bottom:
            continue
        row = pygame.Rect(28, y, 324, ITEM_H - 4)
        is_current = (i == player.index)
        hover = row.collidepoint(mx, my)
        if is_current:
            # 当前歌曲：左侧红条 + 红底
            pygame.draw.rect(screen, C_RED, row, border_radius=8)
            pygame.draw.rect(screen, C_RED_L, (row.x, row.y + 5, 3, row.height - 10), border_radius=2)
        elif hover:
            pygame.draw.rect(screen, C_PANEL2, row, border_radius=8)
        name = os.path.splitext(os.path.basename(path))[0]
        if len(name) > 19:
            name = name[:18] + "…"
        text_x = 42
        if is_video(path):
            # 视频文件：画一个小播放器图标
            icon_color = (255, 255, 255) if is_current else C_TEAL_L
            pygame.draw.rect(screen, icon_color, (42, row.centery - 7, 14, 14), 1, border_radius=3)
            pygame.draw.polygon(screen, icon_color, [(47, row.centery - 4), (47, row.centery + 4), (53, row.centery)])
            text_x = 62
            if len(name) > 16:
                name = name[:15] + "…"
        txt(screen, name, text_x, row.centery, 16,
            (255, 255, 255) if is_current else (C_TEXT if hover else C_SUB),
            bold=is_current, anchor="midleft")
        if is_current:
            if player.state == "playing":
                draw_note(screen, row.right - 20, row.centery + 8, (255, 255, 255), 0.8)
            else:
                draw_pause_bars(screen, row.right - 18, row.centery, (255, 255, 255), 0.6)
    if not player.songs:
        draw_note(screen, LIST_CLIP.centerx, LIST_CLIP.centery - 14, C_TEAL, 2.0)
        txt(screen, "music 文件夹还是空的", LIST_CLIP.centerx, LIST_CLIP.centery + 14,
            18, C_SUB, anchor="center")
        txt(screen, "放入音乐文件，或点右上角「添加音乐」", LIST_CLIP.centerx,
            LIST_CLIP.centery + 42, 14, C_TEAL_L, anchor="center")
    screen.set_clip(old_clip)

    # ---- 详情区：视频画面 或 封面 ----
    song_name = os.path.splitext(os.path.basename(player.songs[player.index]))[0] if player.songs else "暂无歌曲"
    if len(song_name) > 22:
        song_name = song_name[:21] + "…"
    current_is_video = player.songs and is_video(player.songs[player.index])

    if current_is_video:
        # 视频模式：画一个黑色屏幕，把视频帧按比例缩放居中显示
        pygame.draw.rect(screen, (6, 8, 12), VIDEO_RECT, border_radius=6)
        frame = player.video.frame_surface
        if frame is not None:
            fw, fh = frame.get_size()
            scale = min(VIDEO_RECT.width / fw, VIDEO_RECT.height / fh)
            nw, nh = int(fw * scale), int(fh * scale)
            if nw > 0 and nh > 0:
                fitted = pygame.transform.smoothscale(frame, (nw, nh))
                screen.blit(fitted, (VIDEO_RECT.centerx - nw // 2, VIDEO_RECT.centery - nh // 2))
        elif not HAS_VIDEO:
            txt(screen, "缺少 ffpyplayer，无法播放视频", VIDEO_RECT.centerx,
                VIDEO_RECT.centery, 16, C_SUB, anchor="center")
        # 左上角"视频"标签
        tag = pygame.Rect(VIDEO_RECT.x + 8, VIDEO_RECT.y + 8, 56, 22)
        pygame.draw.rect(screen, C_RED, tag, border_radius=5)
        txt(screen, "视频", tag.centerx, tag.centery, 13, (255, 255, 255), True, anchor="center")
        # 画面底部半透明信息条（视频播放器常见样式）
        info_bar = pygame.Surface((VIDEO_RECT.width - 4, 30), pygame.SRCALPHA)
        info_bar.fill((0, 0, 0, 150))
        screen.blit(info_bar, (VIDEO_RECT.x + 2, VIDEO_RECT.bottom - 32))
        ext = os.path.splitext(player.songs[player.index])[1].upper().lstrip(".")
        txt(screen, song_name, VIDEO_RECT.x + 12, VIDEO_RECT.bottom - 17, 15,
            (255, 255, 255), True, anchor="midleft")
        txt(screen, fmt_time(player.duration), VIDEO_RECT.right - 12, VIDEO_RECT.bottom - 17, 14,
            (200, 230, 230), anchor="midright")
        pygame.draw.rect(screen, C_TEAL_L, VIDEO_RECT, 2, border_radius=6)
    else:
        # 音频模式：封面 + 歌曲信息
        if player.cover:
            glow = pygame.Surface((COVER_RECT.width + 12, COVER_RECT.height + 12), pygame.SRCALPHA)
            glow.fill((*C_TEAL, 60))
            screen.blit(glow, (COVER_RECT.x - 6, COVER_RECT.y - 6))
            screen.blit(player.cover, COVER_RECT.topleft)
            pygame.draw.rect(screen, C_TEAL_L, COVER_RECT, 2, border_radius=6)
        txt(screen, song_name, 582, 108, 25, C_TEXT, True)
        pygame.draw.rect(screen, C_RED, (582, 142, 36, 3), border_radius=2)
        txt(screen, "文件：" + (os.path.basename(player.songs[player.index]) if player.songs else "—"),
            582, 156, 15, C_SUB)
        ext = os.path.splitext(player.songs[player.index])[1].upper().lstrip(".") if player.songs else "—"
        txt(screen, "格式：" + (ext if ext else "—") + "    时长：" + fmt_time(player.duration),
            582, 180, 15, C_SUB)

    # ---- 进度条（红→青渐变） ----
    pos = ui["pending_seek"] if ui["pending_seek"] is not None else player.get_pos()
    ratio = min(1.0, pos / player.duration) if player.duration else 0
    pygame.draw.rect(screen, (14, 26, 36), PROGRESS_RECT, border_radius=4)
    pygame.draw.rect(screen, C_LINE, PROGRESS_RECT, 1, border_radius=4)
    if ratio > 0:
        filled_w = max(3, int(PROGRESS_RECT.width * ratio))
        # 渐变填充
        for px in range(filled_w):
            t = px / max(1, PROGRESS_RECT.width - 1)
            color = (int(C_RED[0] * (1 - t) + C_TEAL_L[0] * t),
                     int(C_RED[1] * (1 - t) + C_TEAL_L[1] * t),
                     int(C_RED[2] * (1 - t) + C_TEAL_L[2] * t))
            pygame.draw.line(screen, color,
                             (PROGRESS_RECT.x + px, PROGRESS_RECT.y + 1),
                             (PROGRESS_RECT.x + px, PROGRESS_RECT.bottom - 1))
    hx = PROGRESS_RECT.x + PROGRESS_RECT.width * ratio
    pygame.draw.circle(screen, C_BG2, (hx, PROGRESS_RECT.centery), 9)
    pygame.draw.circle(screen, C_RED_L, (hx, PROGRESS_RECT.centery), 6)
    txt(screen, fmt_time(pos), PROGRESS_RECT.x, PROGRESS_RECT.bottom + 10, 14, C_TEAL_L)
    txt(screen, fmt_time(player.duration), PROGRESS_RECT.right, PROGRESS_RECT.bottom + 10,
        14, C_SUB, anchor="topright")

    # ---- 控制按钮 ----
    draw_icon_button(screen, BTN_PREV, "prev", BTN_PREV.collidepoint(mx, my))
    draw_icon_button(screen, BTN_PLAY, "play", BTN_PLAY.collidepoint(mx, my))
    draw_icon_button(screen, BTN_NEXT, "next", BTN_NEXT.collidepoint(mx, my))
    stop_hover = BTN_STOP.collidepoint(mx, my)
    pygame.draw.rect(screen, C_PANEL2 if not stop_hover else C_RED, BTN_STOP, border_radius=10)
    pygame.draw.rect(screen, C_LINE if not stop_hover else C_TEAL_L, BTN_STOP, 1, border_radius=10)
    draw_stop_square(screen, BTN_STOP.centerx, BTN_STOP.centery, C_TEXT, 13)

    # ---- 音量 ----
    txt(screen, "音量", VOLUME_RECT.x, VOLUME_RECT.y - 26, 15, C_TEAL_L)
    pygame.draw.rect(screen, (14, 26, 36), VOLUME_RECT, border_radius=4)
    vw = int(VOLUME_RECT.width * player.volume)
    if vw > 2:
        pygame.draw.rect(screen, C_TEAL, (VOLUME_RECT.x, VOLUME_RECT.y, vw, VOLUME_RECT.height), border_radius=4)
    pygame.draw.circle(screen, C_TEAL_L,
                       (VOLUME_RECT.x + vw, VOLUME_RECT.centery), 7)
    txt(screen, "%d%%" % int(player.volume * 100), VOLUME_RECT.right + 16, VOLUME_RECT.centery,
        15, C_SUB, anchor="midleft")

    # ---- 模式 ----
    mode_hover = BTN_MODE.collidepoint(mx, my)
    pygame.draw.rect(screen, C_PANEL2 if not mode_hover else C_RED, BTN_MODE, border_radius=12)
    pygame.draw.rect(screen, C_LINE if not mode_hover else C_TEAL_L, BTN_MODE, 1, border_radius=12)
    draw_loop(screen, BTN_MODE.x + 24, BTN_MODE.centery, C_TEAL_L, 0.9)
    txt(screen, MusicPlayer.MODE_NAMES[player.mode], BTN_MODE.x + 44, BTN_MODE.centery,
        16, C_TEXT, anchor="midleft")

    # ---- 底部：音频状态提示 与 快捷键提示 互斥显示 ----
    now = pygame.time.get_ticks()
    bar = pygame.Rect(30, 578, 860, 26)
    if not player.audio_ready():
        banner = "未检测到音频输出设备，请插好耳机/音箱后按 R 键重连"
        pygame.draw.rect(screen, (120, 50, 40), bar, border_radius=8)
        pygame.draw.rect(screen, C_RED_L, bar, 1, border_radius=8)
        txt(screen, banner, bar.centerx, bar.centery, 14, (255, 235, 225), bold=True, anchor="center")
    elif ui["audio_message"] and now - ui["audio_message_time"] < 3000:
        pygame.draw.rect(screen, (40, 100, 80), bar, border_radius=8)
        pygame.draw.rect(screen, C_TEAL_L, bar, 1, border_radius=8)
        txt(screen, ui["audio_message"], bar.centerx, bar.centery, 14, (230, 255, 245),
            bold=True, anchor="center")
    elif ui["bg_message"] and now - ui["bg_message_time"] < 2500:
        pygame.draw.rect(screen, (40, 70, 90), bar, border_radius=8)
        pygame.draw.rect(screen, C_TEAL_L, bar, 1, border_radius=8)
        txt(screen, ui["bg_message"], bar.centerx, bar.centery, 14, (225, 245, 250),
            bold=True, anchor="center")
    else:
        if settings.get("show_hints", True):
            txt(screen, "空格 播放/暂停   |   左右 切歌   |   上下 音量   |   L 模式   |   R 重连音频   |   可拖入音乐文件",
                30, 582, 13, C_SUB)

    # ---- 右下角透明关闭按钮：平时隐形，鼠标悬停时淡淡浮现 ----
    if BTN_QUIT.collidepoint(mx, my):
        hint = pygame.Surface((BTN_QUIT.width, BTN_QUIT.height), pygame.SRCALPHA)
        hint.fill((255, 90, 90, 40))
        screen.blit(hint, BTN_QUIT.topleft)
        pygame.draw.rect(screen, (255, 120, 120, 90), BTN_QUIT, 1, border_radius=6)
        cx, cy, r = BTN_QUIT.centerx, BTN_QUIT.centery, 5
        pygame.draw.line(screen, (255, 150, 150), (cx - r, cy - r), (cx + r, cy + r), 2)
        pygame.draw.line(screen, (255, 150, 150), (cx + r, cy - r), (cx - r, cy + r), 2)


def point_on_control(x, y):
    """判断坐标是否落在播放器可交互控件上（整蛊激活时用来避让）"""
    regions = (BTN_PLAY, BTN_PREV, BTN_NEXT, BTN_STOP, BTN_MODE,
               BTN_ADD, BTN_BG, BTN_SETTINGS, BTN_QUIT,
               PROGRESS_RECT.inflate(0, 24), VOLUME_RECT.inflate(0, 24), LIST_CLIP)
    return any(r.collidepoint(x, y) for r in regions)


def switch_background():
    """切换到下一张背景图"""
    global BG_INDEX
    BG_INDEX = (BG_INDEX + 1) % len(BG_SURFACES)


def reconnect_audio(player):
    """重新检测音频设备（插上耳机后按 R 调用）"""
    global AUDIO_OK
    AUDIO_OK = init_audio()
    if AUDIO_OK:
        pygame.mixer.music.set_volume(player.volume)
        pygame.mixer.music.set_endevent(MUSIC_END)
        if player.songs:
            player.load(player.index)
        return "音频已连接"
    return "仍未检测到音频设备，请检查耳机"


def set_from_progress(mx):
    ratio = max(0.0, min(1.0, (mx - PROGRESS_RECT.x) / PROGRESS_RECT.width))
    ui["pending_seek"] = int(ratio * player.duration)


def set_from_volume(mx):
    ratio = max(0.0, min(1.0, (mx - VOLUME_RECT.x) / VOLUME_RECT.width))
    player.set_volume(ratio)


def list_index_at(my):
    return ui["scroll"] + (my - LIST_TOP) // ITEM_H


def open_files():
    """优先用系统文件对话框；无 tkinter 时回退到 pygame 内置文件浏览器"""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        files = filedialog.askopenfilenames(
            title="选择音乐文件",
            filetypes=[("音频文件", "*.mp3 *.wav *.ogg *.m4a *.flac *.aac"), ("所有文件", "*.*")],
        )
        root.destroy()
        return files
    except Exception:
        return pygame_file_browser(BASE_DIR)


def pygame_file_browser(start_dir):
    """纯 pygame 简易文件浏览器：单击文件夹进入，单击歌曲多选，支持滚轮滚动"""
    current = start_dir
    selected = []

    def entries():
        try:
            names = sorted(os.listdir(current), key=lambda n: (not os.path.isdir(os.path.join(current, n)), n.lower()))
        except OSError:
            return []
        items = []
        for name in names:
            full = os.path.join(current, name)
            if os.path.isdir(full):
                items.append((full, True))
            elif name.lower().endswith(FORMATS):
                items.append((full, False))
        return items

    panel = pygame.Rect(70, 60, 780, 480)
    list_area = pygame.Rect(90, 120, 740, 350)
    btn_ok = pygame.Rect(690, 490, 130, 36)
    btn_cancel = pygame.Rect(830, 490, 90, 36)
    btn_up = pygame.Rect(90, 490, 90, 36)
    item_h, scroll = 32, 0

    while True:
        mx, my = pygame.mouse.get_pos()
        items = entries()
        max_scroll = max(0, len(items) - list_area.height // item_h)
        scroll = max(0, min(scroll, max_scroll))

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return []
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                return []
            elif event.type == pygame.MOUSEWHEEL:
                scroll = max(0, min(scroll - event.y, max_scroll))
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if btn_ok.collidepoint(mx, my):
                    return selected
                if btn_cancel.collidepoint(mx, my):
                    return []
                if btn_up.collidepoint(mx, my):
                    parent = os.path.dirname(current)
                    if parent != current:
                        current = parent
                        selected = []
                        scroll = 0
                elif list_area.collidepoint(mx, my):
                    idx = scroll + (my - list_area.top) // item_h
                    if 0 <= idx < len(items):
                        path, is_dir = items[idx]
                        if is_dir:
                            current = path
                            scroll = 0
                        elif path in selected:
                            selected.remove(path)
                        else:
                            selected.append(path)

        screen.blit(current_background(), (0, 0))
        pygame.draw.rect(screen, C_PANEL, panel, border_radius=16)
        txt(screen, "添加音乐（单击文件夹进入 | 单击歌曲选中）", 90, 76, 22, C_TEXT, True)
        shown_path = current if len(current) < 72 else "…" + current[-69:]
        txt(screen, shown_path, 90, 105, 14, C_SUB)
        pygame.draw.rect(screen, C_BG2, list_area, border_radius=8)
        old_clip = screen.get_clip()
        screen.set_clip(list_area)
        for i, (path, is_dir) in enumerate(items):
            y = list_area.y + i * item_h - scroll * item_h
            if y + item_h < list_area.top or y > list_area.bottom:
                continue
            row = pygame.Rect(list_area.x, y, list_area.width, item_h - 2)
            if path in selected:
                pygame.draw.rect(screen, C_ACCENT, row, border_radius=6)
            elif row.collidepoint(mx, my):
                pygame.draw.rect(screen, C_PANEL2, row, border_radius=6)
            label = ("[文件夹] " if is_dir else "") + os.path.basename(path)
            label = label if len(label) < 50 else label[:48] + "…"
            tx = row.x + 12
            if not is_dir:
                draw_note(screen, tx + 6, row.centery + 4, C_TEAL_L, 0.5)
                tx += 22
            txt(screen, label, tx, row.centery, 16, C_TEXT, anchor="midleft")
        screen.set_clip(old_clip)
        draw_button(screen, btn_up, "上级")
        draw_button(screen, btn_ok, "确定 (%d)" % len(selected), active=bool(selected))
        draw_button(screen, btn_cancel, "取消")
        txt(screen, " Esc 取消", 90, 462, 14, C_SUB)
        pygame.display.flip()
        clock.tick(60)


# ==================== 主循环 ====================
running = True
while running:
    clock.tick(60)
    mx, my = pygame.mouse.get_pos()

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
            continue

        # 这两个事件与面板无关，必须优先处理，否则面板打开时会被 if/elif 链吞掉
        if event.type == MUSIC_END:
            player.on_end()
            continue
        if event.type == pygame.DROPFILE:
            added = player.add_songs([event.file])
            print("拖入并添加 %d 首歌曲" % added)
            continue

        # 设置面板打开时：所有事件优先交给设置面板处理
        if settings.is_open:
            if settings.handle_event(event):
                continue

        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                # 齿轮按钮：打开设置面板（优先级最高，整蛊也拦不住）
                if BTN_SETTINGS.collidepoint(mx, my):
                    settings.open()
                # 整蛊激活时：点在控件上交给播放器，点在其他地方才交给整蛊
                elif prank.is_active() and not point_on_control(mx, my):
                    prank.on_click(mx, my)
                elif BTN_QUIT.collidepoint(mx, my):
                    running = False                       # 右下角透明按钮：关闭程序
                elif prank.is_active() and prank.state == "success" \
                        and prank.btn_exit.collidepoint(mx, my):
                    # btn_exit 与音量条 inflate 区有重叠，这一支负责重叠部分的点击
                    prank.on_click(mx, my)
                elif BTN_PLAY.collidepoint(mx, my):
                    player.toggle()
                elif BTN_PREV.collidepoint(mx, my):
                    player.prev_song()
                elif BTN_NEXT.collidepoint(mx, my):
                    player.next_song()
                elif BTN_STOP.collidepoint(mx, my):
                    player.stop()
                elif BTN_MODE.collidepoint(mx, my):
                    player.cycle_mode()
                elif BTN_BG.collidepoint(mx, my):
                    if len(BG_IMAGES) > 1:
                        switch_background()
                        ui["bg_message"] = "背景 %d/%d：%s" % (
                            BG_INDEX + 1, len(BG_SURFACES), os.path.basename(BG_IMAGES[BG_INDEX]))
                    else:
                        ui["bg_message"] = "photo 文件夹中只有一张背景图"
                    ui["bg_message_time"] = pygame.time.get_ticks()
                elif BTN_ADD.collidepoint(mx, my):
                    added = player.add_songs(open_files())
                    print("已添加 %d 首歌曲" % added)
                elif PROGRESS_RECT.inflate(0, 24).collidepoint(mx, my) and player.songs:
                    ui["drag_progress"] = True
                    set_from_progress(mx)
                elif VOLUME_RECT.inflate(0, 24).collidepoint(mx, my):
                    ui["drag_volume"] = True
                    set_from_volume(mx)
                elif LIST_CLIP.collidepoint(mx, my) and player.songs:
                    idx = list_index_at(my)
                    if 0 <= idx < len(player.songs):
                        # 「选歌即播放」开关：关闭时只选中，不自动开始播放
                        player.load(idx, autoplay=settings.get("autoplay", True))
            elif event.button == 4:  # 滚轮向上
                ui["scroll"] = max(0, ui["scroll"] - 1)
            elif event.button == 5:  # 滚轮向下
                ui["scroll"] = min(max(0, len(player.songs) - VISIBLE_ITEMS), ui["scroll"] + 1)

        elif event.type == pygame.MOUSEMOTION:
            if ui["drag_progress"]:
                set_from_progress(mx)
            elif ui["drag_volume"]:
                set_from_volume(mx)

        elif event.type == pygame.MOUSEBUTTONUP:
            if ui["drag_progress"] and ui["pending_seek"] is not None:
                player.seek(ui["pending_seek"])
            ui["drag_progress"] = False
            ui["drag_volume"] = False
            ui["pending_seek"] = None

        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE and prank.is_active():
                prank.stop()                              # ESC 关闭整蛊
            elif event.key == pygame.K_SPACE:
                player.toggle()
            elif event.key == pygame.K_LEFT:
                player.prev_song()
            elif event.key == pygame.K_RIGHT:
                player.next_song()
            elif event.key == pygame.K_UP:
                player.set_volume(player.volume + 0.05)
            elif event.key == pygame.K_DOWN:
                player.set_volume(player.volume - 0.05)
            elif event.key == pygame.K_l:
                player.cycle_mode()
            elif event.key == pygame.K_r:
                # 重新检测音频设备（插上耳机后按 R 即可恢复）
                ui["audio_message"] = reconnect_audio(player)
                ui["audio_message_time"] = pygame.time.get_ticks()

    # 滚动位置校正（切歌后防止越界）
    ui["scroll"] = max(0, min(ui["scroll"], max(0, len(player.songs) - VISIBLE_ITEMS)))
    # 视频：取最新帧 + 播放结束检测
    if player.is_video_playing:
        eof = player.update_video()   # 只在 playing 状态取帧，返回 True 表示到达结尾
        # 同步视频时长（元数据延迟加载的情况）
        if player.video.duration and player.duration != player.video.duration:
            player.duration = player.video.duration
        if eof or player.video.ended:
            player.video.ended = False   # 立即清标志，避免每帧重复 on_end
            player.on_end()
    draw_ui()
    # 整蛊层：更新 + 覆盖绘制（画在正常界面之上）；设置面板打开时暂停整蛊
    if settings.is_open:
        prank.stop()
    elif prank.is_active():
        prank.update(mx, my)
        prank.draw(screen)
    # 设置面板（最上层，覆盖整蛊和播放器）
    settings.draw()
    # 防报错的友好提示条（设置在底部提示之上；设置面板打开时不画，避免遮挡）
    if not settings.is_open:
        Erroring.draw_error_toast(screen, x=30, y=544, width=560)
    pygame.display.flip()

player.video.close()   # 释放视频解码资源
pygame.quit()
