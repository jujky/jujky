# -*- coding: utf-8 -*-
"""
Settings.py —— VSCode 风格的设置面板

特点：
    * 齿轮设置按钮，点击打开覆盖式设置面板
    * 左侧分类导航（类似 VSCode 设置的活动栏）
    * 顶部搜索框，实时过滤设置项
    * 常用设置在上，"高级"里的不常用设置默认折叠
    * 每个设置项可直接开关 / 调节，修改即时生效并持久化到 settings.json

对外接口：
    SettingsPanel(screen, on_change)   创建面板（screen=pygame 显示面, on_change(key,value) 回调）
    panel.handle_event(event)          处理事件，返回 True 表示事件被消费
    panel.draw()                       绘制设置面板（打开时）
    panel.is_open                      是否打开
    panel.open() / panel.close()       打开 / 关闭
    panel.get(key)                     读取某个设置值
"""
import os
import json
import pygame

# ==================== 配色（与 mian.py 一致） ====================
C_RED = (190, 70, 70)
C_RED_L = (232, 108, 102)
C_TEAL = (70, 110, 110)
C_TEAL_L = (110, 166, 163)
C_NAVY = (30, 50, 70)
C_BG1 = (16, 30, 42)
C_BG2 = (8, 16, 26)
C_PANEL = (24, 42, 58)
C_PANEL2 = (38, 62, 80)
C_TEXT = (245, 244, 240)
C_SUB = (150, 172, 180)
C_LINE = (62, 96, 110)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(BASE_DIR, "settings.json")
if not os.access(BASE_DIR, os.W_OK):
    SETTINGS_PATH = os.path.join(os.path.expanduser("~"), "music_player_settings.json")


def set_config_dir(directory):
    """把配置文件改写到指定目录（打包后传 exe 所在目录）；
    不可写时回退到 %APPDATA%/MusicPlayer，保证设置能持久化。"""
    global SETTINGS_PATH
    try:
        import Erroring
        target = Erroring._writable_dir(directory, "settings_probe.tmp")
    except Exception:
        target = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                              "MusicPlayer")
        try:
            os.makedirs(target, exist_ok=True)
        except Exception:
            target = os.path.expanduser("~")
    SETTINGS_PATH = os.path.join(target, "settings.json")

# ==================== 字体 ====================
_font_cache = {}


def F(size, bold=False):
    key = (size, bold)
    if key not in _font_cache:
        path = r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc"
        try:
            if os.path.exists(path):
                _font_cache[key] = pygame.font.Font(path, size)
            else:
                _font_cache[key] = pygame.font.SysFont("microsoftyahei", size, bold=bold)
        except Exception:
            _font_cache[key] = pygame.font.Font(None, size)
    return _font_cache[key]


# ==================== 设置项定义 ====================
# type: toggle(开关) / slider(滑块) / choice(多选一) / action(按钮) / info(只读信息)
# group: 分类；advanced=True 的分组默认折叠
SCHEMA = [
    # ---- 常用 ----
    {"key": "error_guard", "type": "toggle", "default": True,
     "label": "防报错保护", "group": "常用",
     "desc": "出错时显示友好提示而非代码报错（发给朋友建议开启）"},
    {"key": "autoplay", "type": "toggle", "default": True,
     "label": "选歌即播放", "group": "常用",
     "desc": "在列表里点一首歌，是否立即开始播放"},
    {"key": "volume", "type": "slider", "default": 0.7, "min": 0.0, "max": 1.0,
     "label": "音量", "group": "常用",
     "desc": "播放音量，范围 0 - 100%"},
    # ---- 播放 ----
    {"key": "loop_mode", "type": "choice", "default": 0,
     "options": ["列表循环", "单曲循环", "随机播放"], "group": "播放",
     "label": "播放模式", "desc": "一首歌播完后如何继续"},
    {"key": "prank", "type": "toggle", "default": True,
     "label": "整蛊彩蛋", "group": "播放",
     "desc": "播放「穷开心」时自动触发整蛊小游戏"},
    # ---- 外观 ----
    {"key": "panel_alpha", "type": "slider", "default": 150, "min": 60, "max": 235,
     "label": "面板透明度", "group": "外观",
     "desc": "数值越小，背景照片透出越多"},
    {"key": "show_hints", "type": "toggle", "default": True,
     "label": "快捷键提示", "group": "外观",
     "desc": "在窗口底部显示操作提示文字"},
    # ---- 高级（默认折叠）----
    {"key": "error_count", "type": "info", "default": None, "group": "高级",
     "label": "已拦截报错", "desc": "防报错功能已悄悄处理的异常次数"},
    {"key": "clear_log", "type": "action", "default": None, "group": "高级",
     "label": "清空错误日志", "desc": "删除 error_log.txt 记录", "action": "clear_log"},
    {"key": "reset", "type": "action", "default": None, "group": "高级",
     "label": "恢复默认设置", "desc": "所有设置回到初始值", "action": "reset"},
]

GROUPS = ["常用", "播放", "外观", "高级"]
DEFAULT_COLLAPSED = set(GROUPS) - {"常用"}   # 默认只展开"常用"，其余收纳


def default_values():
    return {s["key"]: s["default"] for s in SCHEMA if s["type"] != "action"}


def coerce_value(item, value):
    """按 SCHEMA 的类型/范围把外部值转成合法值；非法时退回 default。

    配置可能被手动编辑或来自旧版本，直接用原始值会导致：
      volume="高" -> TypeError；loop_mode=99 -> 播放模式越界；
      panel_alpha="x" -> 每帧 int() 异常被 Erroring 吞掉后程序静默退出。
    """
    default = item.get("default")
    kind = item.get("type")
    try:
        if kind == "toggle":
            # JSON 里一般是 bool；同时兼容 0/1 与常见字符串写法
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)):
                return bool(value)
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "yes", "on")
            return default
        if kind == "slider":
            lo, hi = item["min"], item["max"]
            return max(lo, min(hi, float(value)))
        if kind == "choice":
            n = len(item["options"])
            idx = int(value)
            return idx if 0 <= idx < n else default
    except (TypeError, ValueError, OverflowError):
        pass
    return default


def schema_item(key):
    return next((s for s in SCHEMA if s["key"] == key), None)


class SettingsPanel:
    def __init__(self, screen, on_change=None, panel_rect=(150, 42, 620, 512)):
        self.screen = screen
        self.on_change = on_change or (lambda k, v: None)
        self.values = default_values()
        self._load()
        self.is_open = False
        self.rect = pygame.Rect(panel_rect)
        self.search = ""
        self.active_group = "常用"
        self.collapsed = set(DEFAULT_COLLAPSED)   # 折叠的不常用分组
        self.scroll = 0.0
        self._slider_drag = None
        self._nav_rects = {}
        self._item_rects = []
        self._search_rect = None
        self._close_rect = None
        self._max_scroll = 0
        self._action_feedback = ""

    # ---------- 持久化 ----------
    def _load(self):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            for k, v in data.items():
                item = schema_item(k)
                if item and item["type"] not in ("info", "action"):
                    self.values[k] = coerce_value(item, v)
        except Exception:
            pass

    def _save(self):
        try:
            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump(self.values, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def get(self, key, fallback=None):
        return self.values.get(key, fallback)

    def set(self, key, value, notify=True, save=True):
        item = schema_item(key)
        if item:
            value = coerce_value(item, value)
        self.values[key] = value
        if save:
            self._save()
        if notify:
            try:
                self.on_change(key, value)
            except Exception:
                pass

    # ---------- 开关 ----------
    def open(self):
        self.is_open = True
        self.search = ""
        self.scroll = 0.0

    def close(self):
        if self._slider_drag:
            self._save()          # 面板被 ESC/点击外部关掉时兜底保存
        self.is_open = False
        self._slider_drag = None

    # ---------- 事件 ----------
    def handle_event(self, event):
        """返回 True 表示事件被面板消费"""
        if not self.is_open:
            return False
        mx, my = pygame.mouse.get_pos()

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
                return True
            if event.key == pygame.K_BACKSPACE:
                self.search = self.search[:-1]
                self.scroll = 0.0
                return True
            # 搜索框输入（可打印字符）
            if event.unicode and event.unicode.isprintable() and len(self.search) < 30:
                self.search += event.unicode
                self.scroll = 0.0
                return True
            return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            # 关闭按钮
            if self._close_rect and self._close_rect.collidepoint(mx, my):
                self.close()
                return True
            # 搜索框聚焦
            if self._search_rect and self._search_rect.collidepoint(mx, my):
                return True
            # 左侧分类：点击即切换到该分组并展开它
            for g, r in self._nav_rects.items():
                if r.collidepoint(mx, my):
                    self.collapsed.discard(g)
                    self.active_group = g
                    self.scroll = 0.0
                    return True
            # 设置项
            for key, rect, kind, item in self._item_rects:
                if not rect.collidepoint(mx, my):
                    continue
                if kind == "toggle":
                    self.set(key, not self.values[key])
                elif kind == "choice":
                    opts = item["options"]
                    cur = self.values[key]
                    self.set(key, (cur + 1) % len(opts))
                elif kind == "action":
                    self._do_action(item["action"])
                elif kind == "slider":
                    self._slider_drag = key
                    self._apply_slider(key, mx)
                return True
            # 点击面板外关闭
            if not self.rect.collidepoint(mx, my):
                self.close()
                return True
            return True

        if event.type == pygame.MOUSEMOTION and self._slider_drag:
            self._apply_slider(self._slider_drag, mx)
            return True

        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self._slider_drag:
                self._slider_drag = None
                self._save()       # 一次拖动只写一次磁盘
                return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button in (4, 5):
            step = 30
            if event.button == 4:
                self.scroll = max(0, self.scroll - step)
            else:
                self.scroll = min(self._max_scroll, self.scroll + step)
            return True

        return False

    def _apply_slider(self, key, mx):
        item = next((s for s in SCHEMA if s["key"] == key), None)
        if not item:
            return
        # 滑块轨道位置与 draw 保持一致
        track_x = self.rect.x + 300
        track_w = self.rect.width - 300 - 34
        ratio = max(0.0, min(1.0, (mx - track_x) / track_w))
        lo, hi = item["min"], item["max"]
        val = lo + ratio * (hi - lo)
        if item.get("step"):
            val = round(val / item["step"]) * item["step"]
        self.set(key, val, notify=True, save=False)  # 拖动中不落盘，mouseup 时统一保存

    def _do_action(self, action):
        if action == "reset":
            for k, v in default_values().items():
                self.values[k] = v
            self._save()
            for k, v in self.values.items():
                try:
                    self.on_change(k, v)
                except Exception:
                    pass
            self._action_feedback = "已恢复默认设置"
        elif action == "clear_log":
            try:
                import Erroring
                Erroring.clear_error_history()
                self._action_feedback = "错误日志已清空"
            except Exception:
                self._action_feedback = "清空失败"
            self.values["error_count"] = 0
            self._save()

    # ---------- 绘制齿轮图标 ----------
    @staticmethod
    def draw_gear(surf, cx, cy, radius, color=C_TEXT, hole=C_NAVY, teeth=8):
        """用几何图形画齿轮图标，不依赖字体符号"""
        import math
        pts = []
        steps = teeth * 4
        for i in range(steps):
            a = (2 * math.pi * i) / steps - math.pi / 2
            # 每 4 步一个齿：外-外-内-内
            phase = i % 4
            r = radius if phase in (0, 1) else radius * 0.78
            pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
        pygame.draw.polygon(surf, color, pts)
        pygame.draw.circle(surf, hole, (int(cx), int(cy)), int(radius * 0.42))

    # ---------- 绘制面板 ----------
    def draw(self):
        if not self.is_open:
            return
        s = self.screen
        # 半透明遮罩
        overlay = pygame.Surface(s.get_size(), pygame.SRCALPHA)
        overlay.fill((6, 12, 20, 170))
        s.blit(overlay, (0, 0))

        # 面板主体
        panel = pygame.Surface((self.rect.width, self.rect.height), pygame.SRCALPHA)
        panel.fill((*C_PANEL, 250))
        s.blit(panel, self.rect.topleft)
        pygame.draw.rect(s, C_LINE, self.rect, 1, border_radius=14)
        # 顶部标题栏
        pygame.draw.rect(s, (*C_NAVY, 230),
                         (self.rect.x, self.rect.y, self.rect.width, 52),
                         border_radius=14)
        pygame.draw.rect(s, C_NAVY, (self.rect.x, self.rect.y + 40, self.rect.width, 12))

        # 齿轮 + 标题
        self.draw_gear(s, self.rect.x + 34, self.rect.y + 26, 11, C_TEAL_L, C_NAVY)
        s.blit(F(21, True).render("设置", True, C_TEXT), (self.rect.x + 54, self.rect.y + 13))

        # 关闭按钮
        self._close_rect = pygame.Rect(self.rect.right - 42, self.rect.y + 13, 28, 28)
        pygame.draw.rect(s, C_PANEL2, self._close_rect, border_radius=6)
        cx, cy, r = self._close_rect.centerx, self._close_rect.centery, 6
        pygame.draw.line(s, C_SUB, (cx - r, cy - r), (cx + r, cy + r), 2)
        pygame.draw.line(s, C_SUB, (cx + r, cy - r), (cx - r, cy + r), 2)

        # 搜索框
        self._search_rect = pygame.Rect(self.rect.x + 20, self.rect.y + 60,
                                        self.rect.width - 40, 36)
        pygame.draw.rect(s, C_BG2, self._search_rect, border_radius=8)
        pygame.draw.rect(s, C_LINE, self._search_rect, 1, border_radius=8)
        # 放大镜（几何）
        gx, gy = self._search_rect.x + 20, self._search_rect.centery
        pygame.draw.circle(s, C_SUB, (gx - 3, gy - 2), 6, 2)
        pygame.draw.line(s, C_SUB, (gx + 2, gy + 3), (gx + 8, gy + 9), 2)
        search_text = self.search or "搜索设置..."
        color = C_TEXT if self.search else C_SUB
        s.blit(F(15).render(search_text, True, color),
               (self._search_rect.x + 36, self._search_rect.centery - 9))

        # 左侧分类导航
        nav_x = self.rect.x + 14
        nav_y = self.rect.y + 108
        nav_w = 132
        self._nav_rects = {}
        for i, g in enumerate(GROUPS):
            r = pygame.Rect(nav_x, nav_y + i * 42, nav_w, 36)
            self._nav_rects[g] = r
            active = (g == self.active_group)
            if active:
                pygame.draw.rect(s, C_PANEL2, r, border_radius=7)
                pygame.draw.rect(s, C_TEAL_L, (r.x, r.y + 6, 3, r.height - 12),
                                 border_radius=2)
            # 折叠三角（几何）
            tx, ty = r.x + 13, r.centery
            if g in self.collapsed:
                pygame.draw.polygon(s, C_SUB, [(tx - 3, ty - 4), (tx - 3, ty + 4), (tx + 4, ty)])
            else:
                pygame.draw.polygon(s, C_SUB, [(tx - 4, ty - 3), (tx + 4, ty - 3), (tx, ty + 4)])
            s.blit(F(15, active).render(g, True, C_TEXT if active else C_SUB),
                   (r.x + 26, r.centery - 9))
        pygame.draw.line(s, C_LINE, (self.rect.x + 158, nav_y),
                         (self.rect.x + 158, self.rect.bottom - 16))

        # 右侧设置项（搜索过滤 + 折叠分组）
        content_x = self.rect.x + 174
        content_y = self.rect.y + 106
        content_w = self.rect.width - 174 - 18
        content_h = self.rect.height - 106 - 18
        clip = pygame.Rect(content_x, content_y, content_w, content_h)

        kw = self.search.strip().lower()
        visible = []
        current_group_hint = None
        for item in SCHEMA:
            g = item["group"]
            if kw and (kw not in item["label"].lower() and kw not in item["desc"].lower()):
                continue
            if not kw and g in self.collapsed and g != self.active_group:
                continue
            if not kw and g not in self.collapsed and g == self.active_group:
                pass
            visible.append(item)

        self._max_scroll = max(0, len(visible) * 76 - content_h + 10)
        self.scroll = max(0, min(self.scroll, self._max_scroll))

        old_clip = s.get_clip()
        s.set_clip(clip)
        self._item_rects = []
        y = content_y - int(self.scroll)
        for item in visible:
            if item["group"] != current_group_hint:
                current_group_hint = item["group"]
                gh = F(13, True).render(current_group_hint, True, C_TEAL_L)
                s.blit(gh, (content_x + 4, y + 2))
                y += 24
            rh = 64
            row = pygame.Rect(content_x, y, content_w, rh)
            if row.bottom >= content_y and row.top <= content_y + content_h:
                pygame.draw.rect(s, (*C_PANEL2, 160), row, border_radius=8)
                self._draw_setting_row(s, row, item)
            self._item_rects.append((item["key"], row, item["type"], item))
            y += rh + 8
        s.set_clip(old_clip)

        # 反馈提示
        if self._action_feedback:
            fb = F(14).render(self._action_feedback, True, C_TEAL_L)
            s.blit(fb, (self.rect.x + 20, self.rect.bottom - 26))

    def _draw_setting_row(self, s, row, item):
        key, kind = item["key"], item["type"]
        label = F(16, True).render(item["label"], True, C_TEXT)
        s.blit(label, (row.x + 14, row.y + 9))
        desc = F(12).render(item["desc"], True, C_SUB)
        s.blit(desc, (row.x + 14, row.y + 34))

        if kind == "toggle":
            tw, th = 46, 24
            t = pygame.Rect(row.right - tw - 14, row.centery - th // 2, tw, th)
            on = bool(self.values.get(key))
            pygame.draw.rect(s, C_TEAL if on else C_PANEL, t, border_radius=12)
            pygame.draw.rect(s, C_LINE, t, 1, border_radius=12)
            knob_x = t.right - 12 if on else t.x + 12
            pygame.draw.circle(s, C_TEXT if on else C_SUB, (knob_x, t.centery), 9)

        elif kind == "slider":
            track_x = self.rect.x + 300
            track_w = self.rect.width - 300 - 34
            ty = row.centery
            pygame.draw.rect(s, C_BG2, (track_x, ty - 4, track_w, 8), border_radius=4)
            lo, hi = item["min"], item["max"]
            ratio = (self.values.get(key, lo) - lo) / (hi - lo) if hi > lo else 0
            ratio = max(0.0, min(1.0, ratio))
            pygame.draw.rect(s, C_TEAL, (track_x, ty - 4, track_w * ratio, 8), border_radius=4)
            pygame.draw.circle(s, C_TEAL_L, (track_x + track_w * ratio, ty), 8)
            pct = "%d%%" % int(ratio * 100)
            s.blit(F(13).render(pct, True, C_SUB), (row.right - 46, row.y + 9))

        elif kind == "choice":
            opts = item["options"]
            cur = self.values.get(key, 0)
            cw, ch = 108, 26
            c = pygame.Rect(row.right - cw - 14, row.centery - ch // 2, cw, ch)
            pygame.draw.rect(s, C_BG2, c, border_radius=6)
            pygame.draw.rect(s, C_LINE, c, 1, border_radius=6)
            s.blit(F(13).render(opts[cur], True, C_TEXT),
                   (c.centerx - F(13).render(opts[cur], True, C_TEXT).get_width() // 2,
                    c.centery - 9))

        elif kind == "action":
            bw, bh = 96, 28
            b = pygame.Rect(row.right - bw - 14, row.centery - bh // 2, bw, bh)
            hover = b.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(s, C_RED if hover else C_PANEL, b, border_radius=6)
            pygame.draw.rect(s, C_RED_L, b, 1, border_radius=6)
            at = F(13).render(item["label"], True, C_TEXT)
            s.blit(at, (b.centerx - at.get_width() // 2, b.centery - 9))

        elif kind == "info":
            if key == "error_count":
                try:
                    import Erroring
                    val = str(len(Erroring.get_error_history())) + " 次"
                except Exception:
                    val = "0 次"
            else:
                val = str(self.values.get(key, 0))
            t = F(16, True).render(val, True, C_TEAL_L)
            s.blit(t, (row.right - t.get_width() - 16, row.centery - 9))
