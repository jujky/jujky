# -*- coding: utf-8 -*-
"""
Erroring.py —— 全局防报错 / 优雅错误提示模块

设计目标：
    让程序发给朋友时，即使内部出现异常，也不会弹出难看的 Python 报错窗口
    （traceback / 红色报错弹窗），而是：
      1. 全局拦截所有未捕获异常（sys.excepthook + threading.excepthook）
      2. 把错误信息静默写入 error_log.txt，方便开发者排查
      3. 在界面上显示一个友好的"冒泡"提示条，程序继续运行或优雅退出
      4. 支持在 Settings 设置面板里开启 / 关闭此保护

对外接口：
    install()                 安装全局异常钩子（程序启动时调用一次）
    capture(exc, context)     主动捕获一个异常（用在局部 try/except）
    guard_enabled()           当前是否开启保护
    set_guard(enabled)        开启 / 关闭保护（设置面板调用）
    draw_error_toast(screen, x, y, width, force)
                              在界面上绘制友好错误提示（主循环调用）
    get_error_history()       获取错误历史（设置面板展示用）
"""
import os
import sys
import time
import traceback
import threading

# ==================== 配置持久化 ====================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, "error_log.txt")
# 打包成 exe 后目录可能不可写，回退到用户目录
if not os.access(BASE_DIR, os.W_OK):
    LOG_PATH = os.path.join(os.path.expanduser("~"), "music_player_error_log.txt")

_ENABLE_FILE = os.path.join(os.path.dirname(LOG_PATH), "error_guard.state")


def _writable_dir(directory, probe_name="probe.tmp"):
    """返回真正可写的目录：优先给定目录，失败回退到 %APPDATA%/MusicPlayer。

    用「实际写入探测文件」判断可写性，而不是 os.access——
    Windows 上 os.access 对只读目录仍可能返回 True，会导致误判。
    """
    candidates = [directory,
                  os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                               "MusicPlayer"),
                  os.path.expanduser("~")]
    for d in candidates:
        if not d:
            continue
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, probe_name)
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
            return d
        except Exception:
            continue
    return os.path.expanduser("~")


def set_config_dir(directory):
    """把日志与状态文件改写到指定目录（打包后传 exe 所在目录）。

    若目录不可写（例如装在 Program Files），回退到 %APPDATA%/MusicPlayer，
    否则异常日志会彻底消失，失去排障能力。
    """
    global LOG_PATH, _ENABLE_FILE
    target = _writable_dir(directory, "error_log.txt")
    LOG_PATH = os.path.join(target, "error_log.txt")
    _ENABLE_FILE = os.path.join(target, "error_guard.state")

# ==================== 状态 ====================
_guard_enabled = True       # 保护总开关
_history = []               # 错误历史 [(time, type, message, brief)]
_last_toast = None          # (brief, expire_ticks)
MAX_HISTORY = 50
_old_excepthook = None
_old_thread_hook = None
_installed = False


def _friendly(message):
    """把底层报错翻译成朋友能看懂的温和提示"""
    m = (message or "").lower()
    if "audio" in m or "wasapi" in m or "mixer" in m or "endpoint" in m:
        return "声音设备开小差了，插好耳机后按 R 键就能恢复哦"
    if "video" in m or "ffpy" in m or "media" in m or "codec" in m:
        return "这个视频暂时读不动，换个视频试试吧"
    if "file" in m or "path" in m or "no such" in m or "not found" in m:
        return "有个文件找不到啦，已经帮你跳过"
    if "font" in m:
        return "字体加载出了点小问题，界面照常能用"
    if "permission" in m:
        return "没有权限访问这个文件，已经跳过"
    return "遇到一点小状况，已经悄悄记下，不影响继续玩"


def _record(exc_type, exc_value, exc_tb, context=""):
    """记录异常：写日志 + 存历史，永不外抛"""
    global _last_toast
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    etype = getattr(exc_type, "__name__", str(exc_type))
    message = str(exc_value)
    brief = _friendly(message)
    detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))

    # 1) 静默写日志（无论保护是否开启都记录，方便排查）
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("=" * 64 + "\n")
            f.write("[%s] %s: %s\n" % (now, etype, message))
            if context:
                f.write("场景: %s\n" % context)
            f.write(detail + "\n")
    except Exception:
        pass

    # 2) 存历史
    _history.append((now, etype, message, brief))
    if len(_history) > MAX_HISTORY:
        del _history[:-MAX_HISTORY]

    # 3) 弹出友好提示（仅保护开启时）
    if _guard_enabled:
        try:
            import pygame
            _last_toast = (brief, pygame.time.get_ticks() + 4200)
        except Exception:
            _last_toast = (brief, None)


def _global_excepthook(exc_type, exc_value, exc_tb):
    """全局异常处理：保护开启则吞掉报错，关闭则交回系统默认行为"""
    if _guard_enabled:
        _record(exc_type, exc_value, exc_tb, "主循环")
    elif _old_excepthook:
        _old_excepthook(exc_type, exc_value, exc_tb)


def _thread_excepthook(args):
    """子线程异常处理（pygame 的音频/解码线程可能用到）"""
    if _guard_enabled:
        _record(args.exc_type, args.exc_value, args.exc_traceback, "子线程")
    elif _old_thread_hook:
        _old_thread_hook(args)


def install():
    """安装全局异常钩子。程序启动后尽早调用，越早保护越完整。"""
    global _installed, _old_excepthook, _old_thread_hook
    if _installed:
        return
    _load_state()
    _old_excepthook = sys.excepthook
    sys.excepthook = _global_excepthook
    if hasattr(threading, "excepthook"):
        _old_thread_hook = threading.excepthook
        threading.excepthook = _thread_excepthook
    _installed = True


def capture(exc, context=""):
    """主动捕获异常（用在局部 try/except），不会让程序崩溃"""
    _record(type(exc), exc, getattr(exc, "__traceback__", None), context)


def guard_enabled():
    return _guard_enabled


def set_guard(enabled):
    """开启/关闭防报错保护，并持久化"""
    global _guard_enabled
    _guard_enabled = bool(enabled)
    try:
        with open(_ENABLE_FILE, "w", encoding="utf-8") as f:
            f.write("1" if _guard_enabled else "0")
    except Exception:
        pass


def _load_state():
    global _guard_enabled
    try:
        with open(_ENABLE_FILE, "r", encoding="utf-8") as f:
            _guard_enabled = f.read().strip() != "0"
    except Exception:
        pass


def get_error_history():
    return list(_history)


def clear_error_history():
    _history.clear()
    try:
        if os.path.exists(LOG_PATH):
            os.remove(LOG_PATH)
    except Exception:
        pass


def show_toast(brief, duration=4200):
    """手动弹一个友好提示条"""
    global _last_toast
    try:
        import pygame
        _last_toast = (brief, pygame.time.get_ticks() + duration)
    except Exception:
        _last_toast = (brief, None)


# ==================== 界面绘制 ====================
_font_cache = {}


def _font(size, bold=False):
    key = (size, bold)
    if key not in _font_cache:
        path = r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc"
        try:
            import pygame
            if os.path.exists(path):
                _font_cache[key] = pygame.font.Font(path, size)
            else:
                _font_cache[key] = pygame.font.SysFont("microsoftyahei", size, bold=bold)
        except Exception:
            import pygame
            _font_cache[key] = pygame.font.Font(None, size)
    return _font_cache[key]


def draw_error_toast(screen, x=30, y=540, width=560, force=False):
    """在界面底部绘制友好的错误提示条（冒泡式，几秒后自动消失）。
    返回是否正在显示。"""
    global _last_toast
    if not _last_toast:
        return False
    brief, expire = _last_toast
    try:
        import pygame
        now = pygame.time.get_ticks()
        if not force and expire is not None and now > expire:
            _last_toast = None          # 过期后释放，避免对象长期驻留
            return False
        if not _guard_enabled and not force:
            return False

        bar = pygame.Rect(x, y, width, 34)
        surf = pygame.Surface((bar.width, bar.height), pygame.SRCALPHA)
        surf.fill((120, 50, 45, 225))
        screen.blit(surf, bar.topleft)
        pygame.draw.rect(screen, (232, 108, 102), bar, 1, border_radius=8)

        # 左侧小圆点（避免用字体符号）
        pygame.draw.circle(screen, (255, 190, 150), (bar.x + 16, bar.centery), 5)
        label = _font(15).render(brief, True, (255, 240, 235))
        screen.blit(label, (bar.x + 30, bar.centery - label.get_height() // 2))
        return True
    except Exception:
        return False
