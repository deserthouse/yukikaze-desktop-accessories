"""Screenshot harness: runs Yukikaze.exe on a PRIVATE desktop (nothing appears on the user's desktop,
no tray icon is created) and captures real rendered pixels for visual review.

    python -I -X utf8 tests/harness/shoot.py <case> [<case> ...]      see CASES below
    python -I -X utf8 tests/harness/shoot.py list

Two kinds of evidence per run:
  * the composed frame of a sprite window with its real alpha (app option --dump, format YKD1), and
  * PrintWindow captures of what the system renders for every top-level window, dialogs and menus.
Neither is what DWM finally puts on a physical screen; one real-desktop sanity check stays mandatory
before delivery.

Pure stdlib (ctypes); the app itself is always given --quit-after as a safety net.
"""
import ctypes
import datetime
import re
import struct
import subprocess
import sys
import time
import zlib
from ctypes import wintypes as wt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT / "build" / "bin" / "Yukikaze.exe"
OUT = ROOT / "tests" / "out" / "shots"

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
msimg = ctypes.WinDLL("msimg32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))       # per-monitor v2: physical pixels
except (AttributeError, OSError):
    pass


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", wt.BYTE), ("BlendFlags", wt.BYTE), ("SourceConstantAlpha", wt.BYTE), ("AlphaFormat", wt.BYTE)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.POINTER(BITMAPINFO), wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.SelectObject.restype = wt.HGDIOBJ
msimg.AlphaBlend.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC,
                             ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, BLENDFUNCTION]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.CreateDesktopW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p]
user32.CreateDesktopW.restype = wt.HANDLE
user32.SetThreadDesktop.argtypes = [wt.HANDLE]
user32.CloseDesktop.argtypes = [wt.HANDLE]
user32.EnumDesktopWindows.argtypes = [wt.HANDLE, WNDENUMPROC, wt.LPARAM]
user32.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.MonitorFromRect.restype = wt.HANDLE


def _ti(func, *types):
    func.argtypes = list(types)


_ti(user32.GetClientRect, wt.HWND, ctypes.POINTER(RECT))
_ti(user32.GetWindowRect, wt.HWND, ctypes.POINTER(RECT))
_ti(user32.IsWindowVisible, wt.HWND)
_ti(gdi32.SetTextColor, wt.HDC, wt.COLORREF)
_ti(gdi32.SetBkMode, wt.HDC, ctypes.c_int)
_ti(gdi32.CreateFontW, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.DWORD, wt.DWORD, wt.DWORD,
    wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.LPCWSTR)
_ti(gdi32.SelectObject, wt.HDC, wt.HGDIOBJ)
_ti(gdi32.TextOutW, wt.HDC, ctypes.c_int, ctypes.c_int, wt.LPCWSTR, ctypes.c_int)
_ti(user32.FillRect, wt.HDC, ctypes.POINTER(RECT), wt.HBRUSH)
_ti(gdi32.CreateSolidBrush, wt.COLORREF)
_ti(gdi32.DeleteObject, wt.HGDIOBJ)
_ti(gdi32.SetStretchBltMode, wt.HDC, ctypes.c_int)
_ti(gdi32.StretchBlt, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, wt.DWORD)
_ti(gdi32.DeleteDC, wt.HDC)
_ti(user32.PostMessageW, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
_ti(user32.SetProcessDpiAwarenessContext, ctypes.c_void_p)

WM_PRINTCLIENT, WM_PRINT, WM_CONTEXTMENU, PRF_CLIENT = 0x0318, 0x0317, 0x007B, 0x4
WM_RBUTTONDOWN, WM_RBUTTONUP = 0x0204, 0x0205
WM_NCRBUTTONDOWN, WM_NCRBUTTONUP = 0x00A4, 0x00A5
PW_CLIENTONLY, PW_RENDERFULLCONTENT = 1, 2


class Surface:
    """A 32-bpp top-down DIB section with its own memory DC."""

    def __init__(self, w, h, fill=0x00FFFFFF):
        self.w, self.h = w, h
        bi = BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.bmiHeader.biWidth, bi.bmiHeader.biHeight = w, -h
        bi.bmiHeader.biPlanes, bi.bmiHeader.biBitCount = 1, 32
        self.bits = ctypes.c_void_p()
        self.bmp = gdi32.CreateDIBSection(None, ctypes.byref(bi), 0, ctypes.byref(self.bits), None, 0)
        self.dc = gdi32.CreateCompatibleDC(None)
        gdi32.SelectObject(self.dc, self.bmp)
        self.clear(fill)

    def clear(self, color):
        rect = RECT(0, 0, self.w, self.h)
        brush = gdi32.CreateSolidBrush(color)
        user32.FillRect(self.dc, ctypes.byref(rect), brush)
        gdi32.DeleteObject(brush)

    def bgra(self):
        return ctypes.string_at(self.bits, self.w * self.h * 4)

    def load(self, bgra_bytes):
        """Raw premultiplied BGRA, top-down, same size."""
        ctypes.memmove(self.bits, bgra_bytes, self.w * self.h * 4)


def from_dump(path):
    """A frame the app wrote with --dump: "YKD1" + u32 width + u32 height (12 bytes) + premultiplied BGRA.
    Returns None while the file is incomplete (the app may still be writing it)."""
    data = Path(path).read_bytes()
    if data[:4] != b"YKD1":
        raise ValueError("not a YKD1 frame: %s" % path)
    w, h = struct.unpack_from("<II", data, 4)
    if len(data) < 12 + w * h * 4:
        return None
    surf = Surface(w, h)
    surf.load(data[12:12 + w * h * 4])
    return surf


def wait_dump(path, timeout=5.0):
    """The app's --dump file once it holds a complete frame."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists():
            surf = None
            try:
                surf = from_dump(path)
            except ValueError:
                surf = None
            if surf is not None:
                return surf
        time.sleep(0.05)
    raise RuntimeError("no complete frame dump at %s" % path)


def composite(src, background=0x00E8E8E8):
    """Flattened, fully opaque copy over a colour (for zooming and PNG output).  The alpha bytes are
    forced to 255: GDI leaves them at 0 or stale, and AlphaBlend turns a channel above alpha into
    bright green - that would be a harness artifact, not the app."""
    dst = Surface(src.w, src.h, background)
    blend(dst, 0, 0, src.w, src.h, src)
    data = bytearray(dst.bgra())
    data[3::4] = b"\xff" * (src.w * src.h)
    dst.load(bytes(data))
    return dst


def zoom(src, x, y, w, h, factor, background=0x00E8E8E8):
    """Integer-magnified crop (nearest neighbour) of a region, flattened over `background`."""
    flat = composite(src, background)
    x, y = max(0, x), max(0, y)
    w, h = min(w, flat.w - x), min(h, flat.h - y)
    dst = Surface(max(1, w * factor), max(1, h * factor), background)
    gdi32.SetStretchBltMode(dst.dc, 1)             # BLACKONWHITE = nearest neighbour for up-scaling
    gdi32.StretchBlt(dst.dc, 0, 0, w * factor, h * factor, flat.dc, x, y, w, h, 0x00CC0020)
    return dst


def png_bytes(width, height, bgra):
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        row = bgra[y * stride:(y + 1) * stride]
        raw.append(0)
        raw += bytes(bytearray(row[i] for x in range(width) for i in (x * 4 + 2, x * 4 + 1, x * 4)))
    def chunk(tag, data):
        return len(data).to_bytes(4, "big") + tag + data + (zlib.crc32(tag + data) & 0xFFFFFFFF).to_bytes(4, "big")
    ihdr = (width).to_bytes(4, "big") + (height).to_bytes(4, "big") + bytes((8, 2, 0, 0, 0))   # 8-bit truecolour
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")


def save_png(path, surface):
    Path(path).write_bytes(png_bytes(surface.w, surface.h, surface.bgra()))


def blend(dst, x, y, w, h, src):
    msimg.AlphaBlend(dst.dc, x, y, w, h, src.dc, 0, 0, src.w, src.h, BLENDFUNCTION(0, 0, 255, 1))


def sheet(items, path, columns=4, cell=(420, 420), title="", background=0x00E8E8E8):
    """Contact sheet: items = [(caption, Surface)].  Captures keep their alpha over `background`."""
    rows = (len(items) + columns - 1) // columns
    head = 34
    dst = Surface(max(1, columns * cell[0]), head + max(1, rows) * cell[1], background)
    font = gdi32.CreateFontW(-15, 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 0, 0, "Microsoft YaHei UI")
    gdi32.SetBkMode(dst.dc, 0)
    gdi32.SetTextColor(dst.dc, 0x000000)
    gdi32.SelectObject(dst.dc, font)
    gdi32.TextOutW(dst.dc, 8, 8, title, len(title))
    small = gdi32.CreateFontW(-13, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, "Microsoft YaHei UI")
    gdi32.SelectObject(dst.dc, small)
    for i, (caption, surf) in enumerate(items):
        cx, cy = (i % columns) * cell[0], head + (i // columns) * cell[1]
        gdi32.TextOutW(dst.dc, cx + 6, cy + 4, caption, len(caption))
        scale = min((cell[0] - 12) / float(surf.w), (cell[1] - 30) / float(surf.h), 1.0)
        w, h = max(1, int(surf.w * scale)), max(1, int(surf.h * scale))
        gdi32.SetStretchBltMode(dst.dc, 3)              # HALFTONE
        if scale < 0.999:
            # AlphaBlend cannot stretch premultiplied data well through StretchBlt; blend via AlphaBlend (it stretches)
            msimg.AlphaBlend(dst.dc, cx + 6, cy + 24, w, h, surf.dc, 0, 0, surf.w, surf.h, BLENDFUNCTION(0, 0, 255, 1))
        else:
            blend(dst, cx + 6, cy + 24, w, h, surf)
    gdi32.DeleteObject(font)
    gdi32.DeleteObject(small)
    save_png(path, dst)
    return dst


SYSTEM_CLASSES = ("CiceroUIWndFrame", "CicLoaderWndClass", "MSCTFIME UI", "IME", "ComboLBox", "tooltips_class32")


def is_app_window(hwnd):
    """The app's own top-level windows: sprites (Yukikaze.*), dialogs (#32770) and menus (#32768).
    The thread's IME / TSF windows live in the same process and must not be mistaken for them."""
    cls = describe(hwnd)[0]
    return cls.startswith("Yukikaze.") or cls in ("#32770", "#32768")


def windows_of(desk, pid, visible_only=True):
    found = []

    def cb(hwnd, _):
        owner = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and is_app_window(hwnd) and (user32.IsWindowVisible(hwnd) or not visible_only):
            found.append(hwnd)
        return True

    user32.EnumDesktopWindows(desk, WNDENUMPROC(cb), 0)
    return found


def describe(hwnd):
    cls, title = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, cls, 128)
    user32.GetWindowTextW(hwnd, title, 256)
    rc = RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    return cls.value, title.value, (rc.right, rc.bottom)


def capture_client(hwnd, background=0x00FFFFFF):
    """WM_PRINTCLIENT into a fresh surface: the app composes its own frame (keeps alpha over `background`)."""
    _cls, _title, (w, h) = describe(hwnd)
    surf = Surface(max(1, w), max(1, h), background)
    result = ctypes.c_size_t()
    user32.SendMessageTimeoutW(hwnd, WM_PRINTCLIENT, surf.dc, PRF_CLIENT, 2, 3000, ctypes.byref(result))
    return surf


def capture_printwindow(hwnd, background=0x00FFFFFF):
    """PrintWindow(PW_RENDERFULLCONTENT): the system marshals the DC into the owning process (a DC
    sent through SendMessage from another process is simply ignored since GDI handles are per-process)."""
    _cls, _title, (w, h) = describe(hwnd)
    surf = Surface(max(1, w), max(1, h), background)
    ok = user32.PrintWindow(hwnd, surf.dc, PW_CLIENTONLY | PW_RENDERFULLCONTENT)
    if not ok:
        user32.PrintWindow(hwnd, surf.dc, PW_CLIENTONLY)
    return surf


class App:
    """One Yukikaze.exe instance on its own private desktop.

    STARTUPINFO.lpDesktop does NOT work from every sandbox (children still land on WinSta0\\Default), so
    the app is told to join the desktop itself (--desktop NAME) and exits instead of falling back to the
    user's desktop.  The tray icon is not created during a test run unless --tray is passed."""

    def __init__(self, args, cwd=None):
        self.name = "YukikazeTest%d" % (time.time_ns() & 0x7FFFFFFF)
        self.desk = user32.CreateDesktopW(self.name, None, None, 0, 0x01FF, None)
        if not self.desk:
            raise OSError("CreateDesktop failed: %d" % ctypes.get_last_error())
        if not user32.SetThreadDesktop(self.desk):
            user32.CloseDesktop(self.desk)
            raise OSError("SetThreadDesktop failed: %d" % ctypes.get_last_error())
        try:
            self.proc = subprocess.Popen([str(EXE), "--desktop", self.name] + list(args) + ["--quit-after", "20000", "--log"],
                                         cwd=str(cwd or ROOT))
        except OSError:
            user32.SetThreadDesktop(HOME_DESKTOP)
            user32.CloseDesktop(self.desk)
            raise

    def wait_windows(self, count=1, timeout=10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            wins = windows_of(self.desk, self.proc.pid)
            if len(wins) >= count and all(describe(w)[2][0] > 1 for w in wins):
                return wins
            if self.proc.poll() is not None:
                raise RuntimeError("app exited early with code %d" % self.proc.returncode)
            time.sleep(0.05)
        raise RuntimeError("timed out waiting for %d window(s)" % count)

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        user32.SetThreadDesktop(HOME_DESKTOP)
        user32.CloseDesktop(self.desk)


user32.GetThreadDesktop.restype = wt.HANDLE
_ti(user32.GetThreadDesktop, wt.DWORD)
_ti(kernel32.GetCurrentThreadId)
HOME_DESKTOP = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())   # the harness process's own desktop


# ------------------------------------------------------------------ cases
def case_clocks(variant_lang_scale):
    """variant, lang, scale -> main window capture"""
    pass


CASES = {}


def register(name):
    def deco(fn):
        CASES[name] = fn
        return fn
    return deco


def text_surface(lines, width=360, background=0x00FFFFFF):
    """A plain panel showing text lines (menu dumps): popup menus cannot open on a private desktop."""
    line_h = 20
    surf = Surface(width, max(1, len(lines)) * line_h + 10, background)
    font = gdi32.CreateFontW(-15, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, "Microsoft YaHei UI")
    gdi32.SetBkMode(surf.dc, 0)
    gdi32.SetTextColor(surf.dc, 0x000000)
    gdi32.SelectObject(surf.dc, font)
    for i, line in enumerate(lines):
        gdi32.TextOutW(surf.dc, 8, 5 + i * line_h, line, len(line))
    gdi32.DeleteObject(font)
    data = bytearray(surf.bgra())
    data[3::4] = b"\xff" * (surf.w * surf.h)
    surf.load(bytes(data))
    return surf


def option(args, name):
    return args[args.index(name) + 1] if name in args else None


def run_case(name, args, want_windows=1, menu=False, settle=0.9, background=0x00FFFFFF):
    """Starts the app with `args`, captures every top-level window, returns [(caption, Surface)] and
    writes individual PNGs under OUT/<name>/.

    The sprite window comes from the app's own --dump file, so it keeps its alpha; dialogs are
    PrintWindow captures (transparent pixels come out black there).  With menu=True the app is asked
    to build its popup menu and log its items instead of opening it (a private desktop has no
    foreground window, so TrackPopupMenu would show nothing); the log lines are returned as a panel."""
    folder = OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    dump = folder / "frame.ykd"
    for stale in (dump, folder / "frame.ykd.part"):
        if stale.exists():
            stale.unlink()
    log_path = folder / "settings" / ("log-%s.txt" % (option(args, "--accessory") or "launcher"))
    if menu:
        args = list(args) + ["--show", "menu"]
        if log_path.exists():
            log_path.unlink()
    app = App(args + ["--dump", str(dump)], cwd=folder)
    items = []
    try:
        wins = app.wait_windows(want_windows)
        time.sleep(settle)
        for i, hwnd in enumerate(windows_of(app.desk, app.proc.pid)):
            cls, title, _size = describe(hwnd)
            if cls.startswith("Yukikaze."):
                surf = wait_dump(dump)                     # composed frame with alpha
            else:
                surf = capture_printwindow(hwnd, background)
            tag = "%02d_%s_%dx%d" % (i, cls.replace("#", "cls_"), surf.w, surf.h)
            save_png(folder / (tag + ".png"), composite(surf))
            items.append(("%s | %s" % (tag, title), surf))
    finally:
        app.close()
    if menu:
        lines = []
        if log_path.exists():
            for line in log_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                m = re.search(r"id=(\d+) state=(0x[0-9a-fA-F]+) text=\"(.*)\"", line)
                if m:
                    lines.append("%-7s %-7s %s" % ("id=" + m.group(1), m.group(2), m.group(3)))
        items.append(("context menu (%d items)" % len(lines), text_surface(lines or ["menu: no items logged"], width=560)))
    return items


_ti(user32.GetWindowLongW, wt.HWND, ctypes.c_int)

BASE = ["--time", "2026-12-09T10:10:30", "--pos", "100,100", "--lang", "ja", "--settings-dir", "settings"]


def clock(kind, variant, scale="1", time_of_day="10:10:30", extra=(), **kw):
    """One clock (kind analog / digital) at a fixed time; -> [(caption, Surface)]."""
    return run_case("%s/v%d_s%s_%s%s" % (kind, variant, str(scale).replace(".", "_"), time_of_day.replace(":", ""),
                                         "".join("_" + e.replace(":", "") for e in extra)),
                    ["--accessory", "%s%d" % (kind, variant), "--time", "2026-12-09T" + time_of_day, "--pos", "100,100",
                     "--scale", str(scale), "--settings-dir", "settings"] + list(extra), **kw)


@register("analog_scales")
def case_analog_scales(_):
    items = []
    for v in range(4):
        for scale in ("1", "1.25", "1.5"):
            items += [(("ANALOG%d scale %s " % (v, scale)) + c, s) for c, s in clock("analog", v, scale)]
    sheet([items[i] for i in range(0, len(items), 3)] + [items[i] for i in range(1, len(items), 3)]
          + [items[i] for i in range(2, len(items), 3)],
          OUT / "analog_scales.png", columns=4, cell=(440, 440),
          title="ANALOG0-3 at 10:10:30 - composed frames over grey: scale 1.0 / 1.25 / 1.5 (rows)")


@register("analog_times")
def case_analog_times(_):
    items = []
    for v, t in ((0, "00:00:00"), (0, "03:00:00"), (0, "07:42:51"), (0, "23:59:59"), (1, "00:00:00"), (1, "03:00:00"),
                 (2, "12:30:15"), (2, "18:37:12"), (3, "00:00:00"), (3, "10:10:30"), (3, "06:15:45"), (3, "21:50:05")):
        items += [(("ANALOG%d %s " % (v, t)) + c, s) for c, s in clock("analog", v, "1", t)]
    sheet(items, OUT / "analog_times.png", columns=4, cell=(440, 440), title="ANALOG needles at fixed times (scale 1.0)")


@register("analog_zoom")
def case_analog_zoom(_):
    """Edge quality of the 1.25x / 1.5x resample against the 1.0x source: wing tip and laurel, 4x."""
    got = {s: clock("analog", 0, s)[0][1] for s in ("1", "1.25", "1.5")}
    regions = ((250, 0, 110, 70), (20, 120, 110, 70), (150, 150, 110, 70))      # wing, laurel, centre (logical px)
    items = []
    for scale, k in (("1", 1.0), ("1.25", 1.25), ("1.5", 1.5)):
        for ri, (x, y, w, h) in enumerate(regions):
            items.append(("scale %s region %d" % (scale, ri), zoom(got[scale], int(x * k), int(y * k), int(w * k), int(h * k), 4)))
    sheet(items, OUT / "analog_zoom.png", columns=3, cell=(470, 310), title="ANALOG0 edges x4: rows = regions, columns = scale 1.0 / 1.25 / 1.5")


@register("analog_dialogs")
def case_analog_dialogs(_):
    items = []
    for lang in ("ja", "zh", "en"):
        items += [("[settings %s] " % lang + c, s) for c, s in
                  run_case("analog/settings_" + lang, ["--accessory", "analog0"] + BASE + ["--scale", "1", "--lang", lang,
                                                        "--show", "settings"], want_windows=2)]
        items += [("[menu %s] " % lang + c, s) for c, s in
                  run_case("analog/menu_" + lang, ["--accessory", "analog0"] + BASE + ["--scale", "1", "--lang", lang], menu=True)
                  if "menu" in c]
    sheet(items, OUT / "analog_dialogs.png", columns=2, cell=(420, 480), title="ANALOG settings dialog and menu: ja / zh / en")


# ------------------------------------------------------------------ digital clocks
# plate size and the rectangle holding the digits, per variant (logical pixels)
DIGITAL = {
    0: ((504, 190), (208, 95, 224, 66)),
    1: ((307, 118), (127, 57, 124, 42)),
    2: ((230, 89), (94, 41, 98, 30)),
    3: ((185, 71), (73, 31, 84, 26)),
}

_bmp_cache = {}


def tools_path():
    """tools/ importable (emu, bmp_colors, golden_vectors): they read the originals and the exported assets."""
    if str(ROOT / "tools") not in sys.path:
        sys.path.insert(0, str(ROOT / "tools"))


def exported_bmp(module, res_id):
    """(r, g, b) rows of an exported original bitmap of a module ("digital0", "calendar1"), exactly as
    the build embeds it."""
    if (module, res_id) not in _bmp_cache:
        tools_path()
        from bmp_colors import read_bmp
        _bmp_cache[(module, res_id)] = read_bmp(ROOT / "src" / "res" / "assets" / module / ("bmp%d.bmp" % res_id))[4]
    return _bmp_cache[(module, res_id)]


def original_frame(variant, start, ticks):
    """What the ORIGINAL DIGITAL<variant> shows after `ticks` consecutive timer ticks, all at the
    time `ticks[0]`: its blit plan recorded by the emulator oracle (tools/emu.py), applied to the
    exported bitmaps with the same boolean operations.  -> (w, h, rows of (b, g, r, a))."""
    tools_path()
    from emu import DigitalOracle
    oracle = DigitalOracle(variant, start)
    for now in ticks:
        plan = oracle.frame(now)
    module = "digital%d" % variant
    plate = exported_bmp(module, 101)
    key = plate[0][0]
    frame = [[None if c == key else c for c in row] for row in plate]         # None = outside the window region
    b = plan[1]                                                                # the colon, SRCCOPY
    colon = exported_bmp(module, b.bmp)
    for j in range(b.h):
        for i in range(b.w):
            if frame[b.y + j][b.x + i] is not None:
                frame[b.y + j][b.x + i] = colon[b.sy + j][b.sx + i]
    for d in range(6):                                                         # (destination AND mask) OR glyph
        mask, glyph = plan[2 + 2 * d], plan[3 + 2 * d]
        m, g = exported_bmp(module, mask.bmp), exported_bmp(module, glyph.bmp)
        for j in range(mask.h):
            for i in range(mask.w):
                p = frame[mask.y + j][mask.x + i]
                if p is None:
                    continue
                mm, gg = m[mask.sy + j][mask.sx + i], g[mask.sy + j][mask.sx + i]
                frame[mask.y + j][mask.x + i] = tuple((p[k] & mm[k]) | gg[k] for k in range(3))
    rows = [[(c[2], c[1], c[0], 255) if c else (0, 0, 0, 0) for c in row] for row in frame]
    return plan[0].w, plan[0].h, rows


def second_before(hms):
    """(h, m, s) one second earlier - where a flip towards `hms` starts."""
    d = datetime.datetime(2026, 12, 9, hms[0], hms[1], hms[2]) - datetime.timedelta(seconds=1)
    return (d.hour, d.minute, d.second)


@register("digital_exact")
def case_digital_exact(_):
    """Pixel-for-pixel: the app's composed frame against the original's blit plan at scale 1.0,
    for settled times and for frozen mid-flip frames.  Needs the originals + unicorn.
    Returns the number of differing pixels (0 = pass)."""
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print("SKIP digital_exact: unicorn not available")
        return 0
    if not (ROOT / "extracted" / "YUKIKAZE" / "CLOCK" / "DIGITAL0.EXE").exists():
        print("SKIP digital_exact: originals not available")
        return 0
    checks = []
    for v in range(4):
        for t in ("00:00:00", "09:59:59", "10:00:00", "12:34:56", "19:59:59", "20:00:00", "23:59:59"):
            checks.append((v, t, None))
        for t in ("12:34:56", "10:00:00", "00:00:00", "12:01:00"):
            for k in range(4):
                checks.append((v, t, k))
    bad_total = 0
    for v, t, k in checks:
        hms = tuple(int(x) for x in t.split(":"))
        got = clock("digital", v, "1", t, () if k is None else ("--frame", str(k)))[0][1]
        if k is None:
            w, h, rows = original_frame(v, hms, [hms] * 5)          # the harness captures well after the 4th repaint
        else:
            w, h, rows = original_frame(v, second_before(hms), [hms] * (k + 1))
        raw = got.bgra()
        bad = [(x, y) for y in range(h) for x in range(w)
               if raw[(y * w + x) * 4:(y * w + x) * 4 + 4] != bytes(rows[y][x])]
        if bad:
            x, y = bad[0]
            bad_total += len(bad)
            print("MISMATCH digital%d %s repaint %s: %d of %d pixels differ; first at (%d,%d): app %s original %s" % (
                v, t, k, len(bad), w * h, x, y, tuple(raw[(y * w + x) * 4:(y * w + x) * 4 + 4]), rows[y][x]))
    print("digital_exact: %d frames compared pixel by pixel, %d differing pixels" % (len(checks), bad_total))
    return bad_total


@register("digital_scales")
def case_digital_scales(_):
    for v in range(4):
        items = []
        for scale in ("1", "1.25", "1.5"):
            items += [(("DIGITAL%d scale %s " % (v, scale)) + c, s) for c, s in clock("digital", v, scale)]
        (pw, ph), _ = DIGITAL[v]
        sheet(items, OUT / ("digital_scales_v%d.png" % v), columns=1, cell=(max(int(pw * 1.5) + 24, 420), int(ph * 1.5) + 44),
              title="DIGITAL%d at 10:10:30: scale 1.0 / 1.25 / 1.5" % v)


@register("digital_times")
def case_digital_times(_):
    """Digits area (x2) of settled frames at times that exercise leading zeros, rolls and 23:59:59."""
    for v in range(4):
        items = []
        for t in ("00:00:00", "01:01:01", "09:59:59", "10:10:10", "12:34:56", "19:59:59", "20:00:00", "23:59:59"):
            surf = clock("digital", v, "1", t)[0][1]
            x, y, w, h = DIGITAL[v][1]
            items.append(("DIGITAL%d %s" % (v, t), zoom(surf, x, y, w, h, 2)))
        sheet(items, OUT / ("digital_times_v%d.png" % v), columns=2,
              cell=(max(DIGITAL[v][1][2] * 2 + 16, 250), DIGITAL[v][1][3] * 2 + 44),
              title="DIGITAL%d digits x2 at settled times" % v)


# (time shown when the flip ends, a short label)
FLIPS = (("12:34:56", "5 -> 6"), ("10:00:00", "09 -> 10"), ("00:00:00", "day flap"), ("12:01:00", "0 -> 1 jump"))


@register("digital_flip")
def case_digital_flip(_):
    """The four repaints of each transition (--frame 0..3), digits area magnified.
    Rows: 12:34:55 -> 56 (ones flap); 09:59:59 -> 10:00:00 (tens and ones flap); 23:59:59 -> 0:00:00
    (the day's 3 -> 0 flap, column 10); 12:00:59 -> 12:01:00 (the ones digit jumps without flapping -
    the original's quirk)."""
    for v in (0, 1, 2, 3):
        items = []
        k4 = v != 0
        for t, what in FLIPS:
            for k in range(4):
                surf = clock("digital", v, "1", t, ("--frame", str(k)))[0][1]
                x, y, w, h = DIGITAL[v][1]
                items.append(("%s %s repaint %d" % (what, t, k), zoom(surf, x, y, w, h, 4 if k4 else 2)))
        cw, ch = DIGITAL[v][1][2] * (4 if k4 else 2), DIGITAL[v][1][3] * (4 if k4 else 2)
        sheet(items, OUT / ("digital_flip_v%d.png" % v), columns=4, cell=(max(cw + 16, 250), ch + 44),
              title="DIGITAL%d flip animation: columns = repaint 0 / 1 / 2 / 3 after the new second" % v)


@register("digital_dialogs")
def case_digital_dialogs(_):
    items = []
    for lang in ("ja", "zh", "en"):
        items += [("[settings %s] " % lang + c, s) for c, s in
                  run_case("digital/settings_" + lang, ["--accessory", "digital1"] + BASE + ["--scale", "1", "--lang", lang,
                                                        "--show", "settings"], want_windows=2)]
        items += [("[menu %s] " % lang + c, s) for c, s in
                  run_case("digital/menu_" + lang, ["--accessory", "digital1"] + BASE + ["--scale", "1", "--lang", lang], menu=True)
                  if "menu" in c]
    sheet(items, OUT / "digital_dialogs.png", columns=2, cell=(420, 480), title="DIGITAL settings dialog and menu: ja / zh / en")


# ------------------------------------------------------------------ calendars
WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON = 0x0201, 0x0202, 0x0001
BUTTON_IDS = (1000, 1001, 1002, 1003, 1004)        # close, previous / next year, previous / next month


def calendar_date(date):
    return "%04d-%02d-%02dT10:10:30" % date


def calendar_session(variant, today, steps=(), scale="1", extra=(), settle=0.3):
    """Runs the calendar on its private desktop with "today" pinned to `today` (year, month, day),
    posts mouse `steps` to its window and returns the last frame the app composed.

    steps: [("click", x, y) | ("down", x, y) | ("up", x, y)] with logical client coordinates (scale 1)."""
    folder = OUT / "calendar" / ("session_%d" % (time.time_ns() & 0x7FFFFFFF))
    folder.mkdir(parents=True, exist_ok=True)
    dump = folder / "frame.ykd"
    app = App(["--accessory", "calendar%d" % variant, "--time", calendar_date(today), "--pos", "100,100", "--scale", str(scale),
               "--settings-dir", "settings"] + list(extra) + ["--dump", str(dump)], cwd=folder)
    try:
        hwnd = app.wait_windows(1)[0]
        time.sleep(settle)
        for step in steps:
            for kind in (("down", "up") if step[0] == "click" else (step[0],)):
                user32.PostMessageW(hwnd, WM_LBUTTONDOWN if kind == "down" else WM_LBUTTONUP,
                                    MK_LBUTTON if kind == "down" else 0, ((step[2] & 0xFFFF) << 16) | (step[1] & 0xFFFF))
                time.sleep(0.12)
        time.sleep(settle)
        return wait_dump(dump)
    finally:
        app.close()


_calendar_oracle = {}


def calendar_oracle(variant):
    """The original CALENDAR<variant>, its window procedure interpreted by tools/emu.py."""
    tools_path()
    from emu import CalendarOracle
    if variant not in _calendar_oracle:
        _calendar_oracle[variant] = CalendarOracle(variant)
    return _calendar_oracle[variant]


def calendar_buttons(variant):
    """{id: (x, y, w, h)} of the original's five button windows: the original's own numbers, read from
    its WM_CREATE through the emulator."""
    return {w["id"]: (w["x"], w["y"], w["w"], w["h"]) for w in calendar_oracle(variant).windows if w["class"] == "BUTTON"}


def centre(rect):
    return rect[0] + rect[2] // 2, rect[1] + rect[3] // 2


def month_walk(buttons, a, b):
    """Clicks on the year and month buttons that take the calendar from month `a` to month `b`."""
    steps = []
    y, m = a
    while y < b[0]:
        steps.append(("click",) + centre(buttons[1002]))      # next year
        y += 1
    while y > b[0]:
        steps.append(("click",) + centre(buttons[1001]))      # previous year
        y -= 1
    while m < b[1]:
        steps.append(("click",) + centre(buttons[1004]))      # next month
        m += 1
    while m > b[1]:
        steps.append(("click",) + centre(buttons[1003]))      # previous month
        m -= 1
    return steps


def calendar_reference(variant, plan, pressed=()):
    """The ORIGINAL's month window for one recorded paint plan: the blits applied to the exported
    bitmaps with the same raster operations - everything outside the plate's key stays transparent,
    as the original's window region had it - and the five buttons (the given ids pressed) on top.
    -> (w, h, rows of (b, g, r, a))."""
    module = "calendar%d" % variant
    oracle = calendar_oracle(variant)
    plate = exported_bmp(module, 101)
    key = plate[0][0]
    height, width = len(plate), len(plate[0])
    frame = [[None if c == key else c for c in row] for row in plate]

    def blit(x, y, w, h, bmp, sx, sy, rop):
        src = exported_bmp(module, bmp)
        for j in range(h):
            for i in range(w):
                ty, tx, ssy, ssx = y + j, x + i, sy + j, sx + i
                if not (0 <= ty < height and 0 <= tx < width and 0 <= ssy < len(src) and 0 <= ssx < len(src[0])):
                    continue                                   # GDI leaves the out-of-bitmap part alone
                p = frame[ty][tx]
                if p is None:
                    continue
                s = src[ssy][ssx]
                if rop == 0xCC0020:
                    frame[ty][tx] = s
                elif rop == 0x8800C6:
                    frame[ty][tx] = tuple(p[k] & s[k] for k in range(3))
                else:
                    frame[ty][tx] = tuple(p[k] | s[k] for k in range(3))

    for b in plan:
        blit(*b)
    buttons = calendar_buttons(variant)
    for ctl_id, (x, y, _w, _h) in sorted(buttons.items()):
        for b in oracle.draw_item(ctl_id, ctl_id in pressed):
            blit(x + b.x, y + b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop)
    rows = [[(c[2], c[1], c[0], 255) if c else (0, 0, 0, 0) for c in row] for row in frame]
    return width, height, rows


def calendar_plans():
    """Every paint plan (P) and selection plan (S) recorded in tests/golden/calendar_grids.txt:
    [(variant, month, today, selected or None, plan)].  In the two frames whose "today" is 6 May
    2008 or 2009 the original drew the day as a weekday, missing the holiday its own law had made
    of it; there the plan is corrected to what the calendar shows (the number in red), and counted."""
    out, corrected = [], 0
    for line in (ROOT / "tests" / "golden" / "calendar_grids.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if parts and parts[0] in ("P", "S") and len(parts) > 2 and parts[1].isdigit():     # not the legend lines
            head = [int(p) for p in parts[1:7]]                   # v y m ty tm td
            selected = None
            rest = parts[7:]
            if parts[0] == "S":
                selected = tuple(int(p) for p in parts[7:10])     # sy sm sd
                rest = parts[10:]
            plan = []
            for item in rest:
                f = item.split(",")
                plan.append(tuple(int(v) for v in f[:7]) + (int(f[7], 16),))
            today = tuple(head[3:6])
            if (head[1], head[2]) == today[:2] and today[2] == 6 and today[0] in (2008, 2009):
                pitch_x, pitch_y = DIGIT_PITCH[head[0]]
                fixed = []
                for b in plan:
                    if b[4] == 102 and b[5] == pitch_x * 5 and b[7] == 0xCC0020:
                        b = b[:6] + (2 * pitch_y,) + b[7:]         # the number of day 6, in the Sunday row
                    fixed.append(b)
                plan = fixed
                corrected += 1
            out.append((head[0], (head[1], head[2]), today, selected, plan))
    return out, corrected


DIGIT_PITCH = {1: (20, 16), 2: (15, 12)}        # day number cell pitch in BMP102, logical pixels


def calendar_app_frame(variant, month, today, selected=None, hold=None):
    """The app's composed frame with `month` shown, "today" pinned to `today`, the day `selected`
    (year, month, day) clicked - in the month it belongs to, then walked away from if need be - and
    the button `hold` (id) still pressed at the end."""
    tools_path()
    from golden_vectors import day_point
    buttons = calendar_buttons(variant)
    start = (max(today[0], 2000), today[1])                 # the month the calendar opens on
    steps = month_walk(buttons, start, selected[:2] if selected else month)
    if selected is not None:
        steps.append(("click",) + day_point(variant, *selected))
        steps += month_walk(buttons, selected[:2], month)
    if hold is not None:
        steps.append(("down",) + centre(buttons[hold]))
    return calendar_session(variant, today, steps)


def compare_frame(got, w, h, rows, what):
    """The app's frame against a reference of (b, g, r, a) rows; -> number of differing pixels."""
    raw = got.bgra()
    bad = [(x, y) for y in range(h) for x in range(w)
           if raw[(y * w + x) * 4:(y * w + x) * 4 + 4] != bytes(rows[y][x])]
    if bad:
        x, y = bad[0]
        print("MISMATCH %s: %d of %d pixels differ; first at (%d,%d): app %s original %s" % (
            what, len(bad), w * h, x, y, tuple(raw[(y * w + x) * 4:(y * w + x) * 4 + 4]), rows[y][x]))
    return len(bad)


@register("calendar_exact")
def case_calendar_exact(_):
    """Pixel-for-pixel: the app's composed frame against the original's recorded paint plans (every
    month, today and selection state the golden vectors hold) and against the five buttons pressed.
    The app is driven through its real buttons and day cells by posted mouse messages.
    Needs the originals + unicorn.  Returns the number of differing pixels (0 = pass)."""
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print("SKIP calendar_exact: unicorn not available")
        return 0
    if not (ROOT / "extracted" / "YUKIKAZE" / "CALENDAR" / "CALENDAR1.EXE").exists():
        print("SKIP calendar_exact: originals not available")
        return 0
    plans, corrected = calendar_plans()
    bad_total = frames = 0
    for variant, month, today, selected, plan in plans:
        got = calendar_app_frame(variant, month, today, selected)
        w, h, rows = calendar_reference(variant, plan)
        bad_total += compare_frame(got, w, h, rows, "calendar%d %04d-%02d today %s selected %s" % (
            variant, month[0], month[1], "-".join(map(str, today)), "-".join(map(str, selected or ()))))
        frames += 1
    for variant in (1, 2):
        plain = [plan for v, m, t, s, plan in plans if v == variant and m == (2003, 2) and t == (2003, 2, 23)][0]
        for ctl_id in BUTTON_IDS:
            got = calendar_app_frame(variant, (2003, 2), (2003, 2, 23), hold=ctl_id)
            w, h, rows = calendar_reference(variant, plain, pressed=(ctl_id,))
            bad_total += compare_frame(got, w, h, rows, "calendar%d button %d pressed" % (variant, ctl_id))
            frames += 1
    print("calendar_exact: %d frames compared pixel by pixel (%d with the original's missed 6 May corrected), "
          "%d differing pixels" % (frames, corrected, bad_total))
    return bad_total


# (caption, "today", day to click or None) - months that show what the model does differently from
# the original or at its edges; the app opens on today's month
CALENDAR_MONTHS = (
    ("today in it", (2026, 12, 9), None),
    ("leap day selected", (2024, 2, 29), 29),
    ("first month", (2000, 1, 1), 3),
    ("6 May 2008 now marked", (2008, 5, 6), 5),
    ("2019: no birthday in February", (2019, 2, 23), 23),
    ("2019: enthronement day", (2019, 5, 1), 4),
    ("2020: the moved holidays", (2020, 7, 23), 24),
    ("2021: the moved holidays", (2021, 7, 22), 23),
    ("new birthday since 2020", (2026, 2, 23), 23),
    ("citizens' holiday 2026", (2026, 5, 4), 6),
    ("mountain day", (2025, 8, 11), 11),
    ("last month", (2099, 12, 31), 31),
)


@register("calendar_months")
def case_calendar_months(_):
    for variant in (1, 2):
        items = []
        for caption, today, click in CALENDAR_MONTHS:
            steps = []
            if click is not None:
                tools_path()
                from golden_vectors import day_point
                x, y = day_point(variant, *today[:2], click)
                steps.append(("click", x, y))
            items.append(("CALENDAR%d %s %04d-%02d-%02d" % ((variant, caption) + today), calendar_session(variant, today, steps)))
        cell = (260, 290) if variant == 1 else (210, 230)
        sheet(items, OUT / ("calendar_months_v%d.png" % variant), columns=6, cell=cell,
              title="CALENDAR%d: pinned dates (today framed), clicked day highlighted" % variant)


@register("calendar_scales")
def case_calendar_scales(_):
    for variant in (1, 2):
        items = []
        for scale in ("1", "1.25", "1.5"):
            surf = calendar_session(variant, (2026, 12, 9), scale=scale)
            items.append(("CALENDAR%d scale %s" % (variant, scale), surf))
        w, h = items[0][1].w, items[0][1].h
        sheet(items, OUT / ("calendar_scales_v%d.png" % variant), columns=1, cell=(int(w * 1.5) + 24, int(h * 1.5) + 44),
              title="CALENDAR%d on 2026-12-09: scale 1.0 / 1.25 / 1.5" % variant)


@register("calendar_dialogs")
def case_calendar_dialogs(_):
    items = []
    for lang in ("ja", "zh", "en"):
        items += [("[menu %s] " % lang + c, s) for c, s in
                  run_case("calendar/menu_" + lang, ["--accessory", "calendar1"] + BASE + ["--scale", "1", "--lang", lang], menu=True)
                  if "menu" in c]
    sheet(items, OUT / "calendar_dialogs.png", columns=1, cell=(600, 160), title="CALENDAR menu: ja / zh / en")


def main():
    names = sys.argv[1:]
    if not names or names == ["list"]:
        print("cases:", ", ".join(sorted(CASES)))
        return 0
    failed = 0
    for name in names:
        fn = CASES.get(name)
        if not fn:
            print("unknown case:", name)
            failed += 1
            continue
        t0 = time.time()
        try:
            result = fn(None)
            # a case may also compare pixels: a non-zero count is a failure
            mismatches = result if isinstance(result, int) else 0
            print("%s %s (%.1fs)" % ("FAIL" if mismatches else "OK  ", name, time.time() - t0))
            failed += 1 if mismatches else 0
        except Exception as ex:
            failed += 1
            print("FAIL %s: %s" % (name, ex))
    return failed


if __name__ == "__main__":
    sys.exit(main())
