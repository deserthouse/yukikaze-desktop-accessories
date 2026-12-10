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
import shutil
import socket
import struct
import subprocess
import sys
import threading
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
_ti(kernel32.CreateFileW, wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE)
kernel32.CreateFileW.restype = wt.HANDLE
_ti(kernel32.ReadFile, wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p)
kernel32.GetFileSize.restype = wt.DWORD
_ti(kernel32.CloseHandle, wt.HANDLE)

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

WM_PRINTCLIENT, WM_PRINT, WM_CONTEXTMENU, PRF_CLIENT = 0x0318, 0x0317, 0x007B, 0x4
WM_RBUTTONDOWN, WM_RBUTTONUP = 0x0204, 0x0205
WM_NCRBUTTONDOWN, WM_NCRBUTTONUP = 0x00A4, 0x00A5
PW_CLIENTONLY, PW_RENDERFULLCONTENT = 1, 2


class Surface:
    """A 32-bpp top-down DIB section with its own memory DC.  Freed (DC and bitmap) with the object:
    every frame read makes one, and without that they piled up until the process had its 10000 GDI
    objects and CreateDIBSection answered NULL."""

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

    def __del__(self):
        if getattr(self, "dc", None):
            gdi32.DeleteDC(self.dc)
        if getattr(self, "bmp", None):
            gdi32.DeleteObject(self.bmp)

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


def read_shared(path):
    """A file's bytes, opened sharing delete as well - or None while there is no such file.  The app
    replaces its --dump file by renaming a new one over it; a reader that does not share the delete
    makes that rename fail, and is refused itself when it opens during the replace.  (Measured, both
    sides hammering at once, 80000 renames: with plain open() 3458 renames failed and 13202 reads were
    refused; sharing delete, 8 reads were refused.  The app retries its rename besides: 40000 renames
    under a reader that shares delete, none lost, at most 4 tries.  On a busy host - another session's
    emulator booting on the machine - the app's rendering shifts until it meets the harness's reading.)"""
    handle = kernel32.CreateFileW(str(path), 0x80000000, 0x7, None, 3, 0x80, None)   # read; read + write + delete shared; existing
    if handle is None or handle == INVALID_HANDLE_VALUE:
        error = ctypes.get_last_error()
        if error in (2, 3):                                         # no such file, no such path: not written yet
            return None
        raise ctypes.WinError(error)
    try:
        size = kernel32.GetFileSize(handle, None)
        data = ctypes.create_string_buffer(max(1, size))
        got = wt.DWORD()
        if size and not kernel32.ReadFile(handle, data, size, ctypes.byref(got), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return data.raw[:got.value]
    finally:
        kernel32.CloseHandle(handle)


def from_dump(path):
    """A frame the app wrote with --dump: "YKD1" + u32 width + u32 height (12 bytes) + premultiplied BGRA
    + u32 serial (surf.serial; None for a file without one).  Returns None while the file is incomplete
    or not there yet (the app may still be writing it)."""
    data = read_shared(path)
    if data is None:
        return None
    if data[:4] != b"YKD1":
        raise ValueError("not a YKD1 frame: %s" % path)
    w, h = struct.unpack_from("<II", data, 4)
    if len(data) < 12 + w * h * 4:
        return None
    surf = Surface(w, h)
    surf.load(data[12:12 + w * h * 4])
    surf.serial = struct.unpack_from("<I", data, 12 + w * h * 4)[0] if len(data) >= 16 + w * h * 4 else None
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


def settled(dump, read_states, want=None, least=0, quiet=0.12, timeout=6.0):
    """(frame, state) of an app once it has stopped answering what was last posted to it: its last frame,
    and the account of itself it wrote right after that frame, nothing new for `quiet` seconds - and with
    `want`, an account that satisfies it, at least `least` accounts in all.  Read on a fixed sleep
    instead, a busy host (an emulator booting on it, say) now and then handed out the key still held, or
    a digit ahead of the log.  read_states: () -> [state dicts] from the app's log.  Past `timeout` it
    answers with what there is, and the comparison that follows reports it."""
    deadline = time.time() + timeout
    last, frame, now = None, wait_dump(dump, timeout), None
    while True:
        states = read_states()
        frame = wait_dump(dump, timeout=max(0.1, deadline - time.time()))
        now = (states[-1] if states else None, frame.serial, len(states))
        if len(states) >= least and now == last and (want is None or (now[0] is not None and want(now[0]))):
            return frame, now[0]
        if time.time() >= deadline:
            return frame, now[0]
        last = now
        time.sleep(quiet)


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
_ti(user32.FindWindowExW, wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
user32.FindWindowExW.restype = wt.HWND
_ti(user32.GetWindowRgn, wt.HWND, wt.HANDLE)
_ti(gdi32.CreateRectRgn, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)
gdi32.CreateRectRgn.restype = wt.HANDLE
_ti(gdi32.PtInRegion, wt.HANDLE, ctypes.c_int, ctypes.c_int)
_ti(gdi32.DeleteObject, wt.HANDLE)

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
WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, MK_LBUTTON = 0x0201, 0x0202, 0x0200, 0x0001
BUTTON_IDS = (1000, 1001, 1002, 1003, 1004)        # close, previous / next year, previous / next month


def calendar_date(date):
    return "%04d-%02d-%02dT10:10:30" % date


def post_steps(hwnd, steps, pause=0.12, scale=1.0):
    """Posts mouse `steps` to a window: [("click", x, y) | ("down", x, y) | ("up", x, y) | ("move", x, y)]
    with logical client coordinates (scaled to the window's by `scale`)."""
    for step in steps:
        for kind in (("down", "up") if step[0] == "click" else (step[0],)):
            msg = {"down": WM_LBUTTONDOWN, "up": WM_LBUTTONUP, "move": WM_MOUSEMOVE}[kind]
            x, y = int(round(step[1] * scale)), int(round(step[2] * scale))
            user32.PostMessageW(hwnd, msg, MK_LBUTTON if kind == "down" else 0, ((y & 0xFFFF) << 16) | (x & 0xFFFF))
            if pause:
                time.sleep(pause)
    if pause:
        time.sleep(pause)


def calendar_session(variant, today, steps=(), scale="1", extra=(), settle=0.3, lang="ja"):
    """Runs the calendar on its private desktop with "today" pinned to `today` (year, month, day),
    posts mouse `steps` to its window and returns the last frame the app composed.

    steps: [("click", x, y) | ("down", x, y) | ("up", x, y)] with logical client coordinates (scale 1).
    lang: the UI language - it decides which art the calendar shows, so it is always said."""
    folder = OUT / "calendar" / ("session_%d" % (time.time_ns() & 0x7FFFFFFF))
    folder.mkdir(parents=True, exist_ok=True)
    dump = folder / "frame.ykd"
    app = App(["--accessory", "calendar%d" % variant, "--time", calendar_date(today), "--pos", "100,100", "--scale", str(scale),
               "--settings-dir", "settings", "--lang", lang] + list(extra) + ["--dump", str(dump)], cwd=folder)
    try:
        hwnd = app.wait_windows(1)[0]
        time.sleep(settle)
        post_steps(hwnd, steps)
        frame, _state = settled(dump, list)           # once the calendar has stopped answering the steps
    finally:
        app.close()
    shutil.rmtree(folder, ignore_errors=True)             # the frame is read: the session's scratch goes
    return frame


_calendar_oracle = {}


def calendar_oracle(variant):
    """The original CALENDAR<variant>, its window procedure interpreted by tools/emu.py."""
    tools_path()
    from emu import CalendarOracle
    if variant not in _calendar_oracle:
        _calendar_oracle[variant] = CalendarOracle(variant)
    return _calendar_oracle[variant]


def calendar_buttons(variant):
    """{id: (x, y, w, h)} of the original's five month-window buttons: the original's own numbers, read
    from its WM_CREATE through the emulator."""
    return {w["id"]: (w["x"], w["y"], w["w"], w["h"]) for w in calendar_oracle(variant).windows
            if w["class"] == "BUTTON" and w["id"] in BUTTON_IDS}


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


def keyed_frame(module, res_id):
    """One of the originals' chroma-keyed bitmaps as its window saw it: the key colour transparent (None)."""
    plate = exported_bmp(module, res_id)
    key = plate[0][0]
    return [[None if c == key else c for c in row] for row in plate]


# The calendars' plate (101) and plaque sheet (103) as exported again with their English words in
# Chinese, for the Simplified Chinese UI (tools/localize_calendar.py): the blit plans name the
# originals' ids, the Chinese UI draws the same plans from these.
CHINESE_BMP = {101: 301, 103: 303}


def blit_into(frame, module, b, chinese=False):
    """One blit (x, y, w, h, bmp, sx, sy, rop) of a recorded plan, applied to the exported bitmap with the
    same raster operation, clipped as GDI clips it: outside the frame's keyed region and outside the
    source nothing changes.  `chinese`: the plate and the plaque sheet are the Chinese exports."""
    x, y, w, h, bmp, sx, sy, rop = b
    src = exported_bmp(module, CHINESE_BMP.get(bmp, bmp) if chinese else bmp)
    height, width = len(frame), len(frame[0])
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


def frame_rows(frame):
    """(w, h, rows of (b, g, r, a)): a keyed frame with its transparency made explicit."""
    return len(frame[0]), len(frame), [[(c[2], c[1], c[0], 255) if c else (0, 0, 0, 0) for c in row] for row in frame]


def calendar_reference(variant, plan, pressed=(), chinese=False):
    """The ORIGINAL's month window for one recorded paint plan: the blits applied to the exported
    bitmaps with the same raster operations - everything outside the plate's key stays transparent,
    as the original's window region had it - and the five buttons (the given ids pressed) on top.
    `chinese`: the same plan drawn from the Chinese exports of the plate and the plaque sheet.
    -> (w, h, rows of (b, g, r, a))."""
    module = "calendar%d" % variant
    oracle = calendar_oracle(variant)
    frame = keyed_frame(module, CHINESE_BMP.get(101, 101) if chinese else 101)
    for b in plan:
        blit_into(frame, module, b, chinese)
    buttons = calendar_buttons(variant)
    for ctl_id, (x, y, _w, _h) in sorted(buttons.items()):
        for b in oracle.draw_item(ctl_id, ctl_id in pressed):
            blit_into(frame, module, (x + b.x, y + b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop), chinese)
    return frame_rows(frame)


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


def oracle_paint_plan(variant, month, today):
    """The ORIGINAL's paint plan for any month - asked of the emulator on the spot, where the recorded
    vectors do not go - in the form the recorded ones are read: [(x, y, w, h, bmp, sx, sy, rop)]."""
    oracle = calendar_oracle(variant)
    assert oracle.show(*month), (variant, month)
    oracle.set_today(*today)
    plan = [b for b in oracle.paint() if b.bmp is not None]
    assert not oracle.gdi.out_of_bounds and not oracle.gdi.odd, (variant, month)
    return [tuple(int(getattr(b, f)) for f in ("x", "y", "w", "h", "bmp", "sx", "sy")) + (b.rop,) for b in plan]


def calendar_app_frame(variant, month, today, selected=None, hold=None, lang="ja"):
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
    return calendar_session(variant, today, steps, lang=lang)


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
    The same plans are then asked of the Simplified Chinese UI, whose plate and plaque sheet are the
    Chinese exports (the reference is built from those the same way), and of the English UI, which
    shows the originals' art like the Japanese one.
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
    bad_total = frames = chinese = 0
    for variant, month, today, selected, plan in plans:
        got = calendar_app_frame(variant, month, today, selected)
        w, h, rows = calendar_reference(variant, plan)
        bad_total += compare_frame(got, w, h, rows, "calendar%d %04d-%02d today %s selected %s" % (
            variant, month[0], month[1], "-".join(map(str, today)), "-".join(map(str, selected or ()))))
        frames += 1
    # every month's plaque, once per calendar, in Simplified Chinese: the plan asked of the emulator on
    # the spot (the recorded vectors hold seven months), the reference built from the Chinese exports
    for variant in (1, 2):
        for m in range(1, 13):
            month, today = (2003, m), (2003, m, 15)
            got = calendar_app_frame(variant, month, today, lang="zh")
            w, h, rows = calendar_reference(variant, oracle_paint_plan(variant, month, today), chinese=True)
            bad_total += compare_frame(got, w, h, rows, "zh calendar%d %04d-%02d" % (variant, 2003, m))
            frames += 1
            chinese += 1
    for variant in (1, 2):
        plain = [plan for v, m, t, s, plan in plans if v == variant and m == (2003, 2) and t == (2003, 2, 23)][0]
        for ctl_id in BUTTON_IDS:
            got = calendar_app_frame(variant, (2003, 2), (2003, 2, 23), hold=ctl_id)
            w, h, rows = calendar_reference(variant, plain, pressed=(ctl_id,))
            bad_total += compare_frame(got, w, h, rows, "calendar%d button %d pressed" % (variant, ctl_id))
            frames += 1
        got = calendar_app_frame(variant, (2003, 2), (2003, 2, 23), hold=BUTTON_IDS[0], lang="zh")
        w, h, rows = calendar_reference(variant, plain, pressed=(BUTTON_IDS[0],), chinese=True)
        bad_total += compare_frame(got, w, h, rows, "zh calendar%d button %d pressed" % (variant, BUTTON_IDS[0]))
        frames += 1
        chinese += 1
        got = calendar_app_frame(variant, (2003, 2), (2003, 2, 23), lang="en")
        w, h, rows = calendar_reference(variant, plain)
        bad_total += compare_frame(got, w, h, rows, "en calendar%d 2003-02" % variant)
        frames += 1
    print("calendar_exact: %d frames compared pixel by pixel (%d in Simplified Chinese, %d with the original's "
          "missed 6 May corrected), %d differing pixels" % (frames, chinese, corrected, bad_total))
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


@register("calendar_langs")
def case_calendar_langs(_):
    """The two calendars in the three UI languages, as the app shows them on 2026-12-09: at 1:1 in one
    sheet; then x3 each, and at scale 1.5 in Chinese (x2: the same size on the sheet).  The plate's
    weekday header and the month plaque are the originals' English art under ja / en and the Chinese
    exports under zh."""
    frames = {}
    for variant in (1, 2):
        for lang in ("ja", "zh", "en"):
            frames[(variant, lang)] = calendar_session(variant, (2026, 12, 9), lang=lang)
        frames[(variant, "zh1.5")] = calendar_session(variant, (2026, 12, 9), scale="1.5", lang="zh")
    langs = ("ja", "zh", "en")
    sheet([("CALENDAR%d %s" % (v, lang), frames[(v, lang)]) for v in (1, 2) for lang in langs],
          OUT / "calendar_langs.png", columns=3, cell=(230, 260),
          title="CALENDAR1 (top) and CALENDAR2 (bottom): ja / zh / en, 2026-12-09")
    for variant in (1, 2):
        w, h = frames[(variant, "ja")].w, frames[(variant, "ja")].h
        big = [("CALENDAR%d %s x3" % (variant, lang), zoom(frames[(variant, lang)], 0, 0, w, h, 3)) for lang in langs]
        big.append(("CALENDAR%d zh at scale 1.5, x2" % variant, zoom(frames[(variant, "zh1.5")], 0, 0, w * 3 // 2, h * 3 // 2, 2)))
        sheet(big, OUT / ("calendar_langs_zoom_v%d.png" % variant), columns=4, cell=(w * 3 + 24, h * 3 + 44),
              title="CALENDAR%d: ja / zh / en x3, and zh at scale 1.5" % variant)


# ------------------------------------------------------------------ the memo pad
WM_CHAR, WM_GETTEXT, WM_GETTEXTLENGTH, EM_SETSEL, WM_COMMAND = 0x0102, 0x000D, 0x000E, 0x00B1, 0x0111
_ti(user32.SetWindowTextW, wt.HWND, wt.LPCWSTR)
EM_LINESCROLL, EM_GETLINECOUNT, EM_GETFIRSTVISIBLELINE = 0x00B6, 0x00BA, 0x00CE
CB_GETCOUNT, CB_GETLBTEXT = 0x0146, 0x0148
ES_READONLY, WS_VSCROLL = 0x0800, 0x00200000            # read from the edit's style: see Pad.edit_readonly
MEMO_SAVE, MEMO_EXIT, MEMO_EDIT = 1010, 1011, 1012        # the original's control ids
MEMO_NAME = {MEMO_SAVE: "SAVE", MEMO_EXIT: "EXIT"}
_ti(gdi32.BitBlt, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC, ctypes.c_int, ctypes.c_int,
    wt.DWORD)


def memo_serialize(year, month, days):
    """The memo file of a month as this harness writes it - a second implementation of the format
    calendar_memo.cpp documents, so that each side is read by the other.  days: {day: text}; a line
    break in a text is written as one whatever it is in memory."""
    out = "# Yukikaze calendar memo %d-%02d\n" % (year, month)
    for day in sorted(days):
        if days[day]:
            lines = days[day].replace("\r\n", "\n").split("\n")
            out += ":%d\n" % day + "".join("\t" + line + "\n" for line in lines)
    return out.encode("utf-8")


def memo_parse(data):
    """{day: text with \\r\\n} of the bytes of a memo file."""
    days, current = {}, 0
    for line in data.decode("utf-8").split("\n"):
        if not line or line.startswith("#"):
            continue
        if line.startswith(":"):
            current = int(line[1:])
            days[current] = ""
            continue
        assert line.startswith("\t") and current, "not a memo line: %r" % line
        if days[current]:
            days[current] += "\r\n"
        days[current] += line[1:]
    return days


def memo_plans():
    """The memo pads' paint plans recorded in tests/golden/calendar_grids.txt:
    [(variant, (year, month, day), blits)]."""
    out = []
    for line in (ROOT / "tests" / "golden" / "calendar_grids.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if parts and parts[0] == "M" and len(parts) > 5 and parts[1].isdigit():       # not the legend line
            plan = []
            for item in parts[5:]:
                f = item.split(",")
                plan.append(tuple(int(v) for v in f[:7]) + (int(f[7], 16),))
            out.append((int(parts[1]), (int(parts[2]), int(parts[3]), int(parts[4])), plan))
    return out


def memo_layout(variant):
    """{id: (x, y, w, h)} of the original memo pad's SAVE, EXIT and edit at the places its WM_CREATE made
    them: the emulator's record of the original."""
    oracle = calendar_oracle(variant)
    if not any(w["class"] == "EDIT" and w["id"] == MEMO_EDIT for w in oracle.windows):
        oracle.memo_create()
    return {w["id"]: (w["x"], w["y"], w["w"], w["h"]) for w in oracle.windows
            if w["class"] in ("BUTTON", "EDIT") and w["id"] in (MEMO_SAVE, MEMO_EXIT, MEMO_EDIT)}


def memo_reference(variant, plan, pressed=()):
    """The ORIGINAL's memo pad for one recorded WM_PAINT plan - paper, then the date - with SAVE / EXIT
    (the given ids pressed) at the places it made them.  -> (w, h, rows of (b, g, r, a))."""
    module = "calendar%d" % variant
    assert all(b[7] == 0xCC0020 for b in plan), "the pad's paint is plain copies"
    frame = keyed_frame(module, 104)
    for b in plan[1:]:
        blit_into(frame, module, b)
    layout, oracle = memo_layout(variant), calendar_oracle(variant)
    for ctl_id in (MEMO_SAVE, MEMO_EXIT):
        x, y = layout[ctl_id][:2]
        for b in oracle.memo_draw(ctl_id, ctl_id in pressed):
            blit_into(frame, module, (x + b.x, y + b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop))
    return frame_rows(frame)


def capture_region_window(hwnd):
    """PrintWindow of a window that has a window region (the memo pad): the pixels as the system renders
    them, the alpha from the region."""
    surf = capture_printwindow(hwnd, 0x00000000)
    region = gdi32.CreateRectRgn(0, 0, 0, 0)
    user32.GetWindowRgn(hwnd, region)
    data = bytearray(surf.bgra())
    for y in range(surf.h):
        for x in range(surf.w):
            data[(y * surf.w + x) * 4 + 3] = 255 if gdi32.PtInRegion(region, x, y) else 0
    gdi32.DeleteObject(region)
    surf.load(bytes(data))
    return surf


def pad_pair_shot(pad):
    """One picture of the calendar and its pad where they stand relative to each other, as on screen:
    the calendar from its composed frame (a layered window is not printed), the pad as the system
    renders it (also left in pad.pad_surf)."""
    rc_cal, rc_pad = RECT(), RECT()
    user32.GetWindowRect(pad.cal, ctypes.byref(rc_cal))
    user32.GetWindowRect(pad.memo, ctypes.byref(rc_pad))
    x0, y0 = min(rc_cal.left, rc_pad.left), min(rc_cal.top, rc_pad.top)
    w, h = max(rc_cal.right, rc_pad.right) - x0, max(rc_cal.bottom, rc_pad.bottom) - y0
    dst = Surface(max(1, w), max(1, h), 0x00E8E8E8)
    cal = wait_dump(pad.dump)
    blend(dst, rc_cal.left - x0, rc_cal.top - y0, cal.w, cal.h, cal)
    pad.pad_surf = capture_region_window(pad.memo)
    gdi32.BitBlt(dst.dc, rc_pad.left - x0, rc_pad.top - y0, pad.pad_surf.w, pad.pad_surf.h, pad.pad_surf.dc, 0, 0,
                 0x00CC0020)
    data = bytearray(dst.bgra())
    data[3::4] = b"\xff" * (dst.w * dst.h)
    dst.load(bytes(data))
    return dst


class Pad:
    """The calendar and its memo pad on a private desktop, both driven by posted messages.  Every frame
    the app dumps carries a serial, so an action waits for the frame it makes: a frame written anew is
    told from the previous one even when the two look alike.  `failures` collects what check() found."""

    def __init__(self, variant, today, memos=None, scale="1", extra=(), lang="ja"):
        self.variant, self.today, self.month, self.lang = variant, today, (today[0], today[1]), lang
        self.scale = float(scale)
        self.failures, self.seen, self.cal, self.memo = [], {}, None, None
        self.pad_frame = None
        self.folder = OUT / "calendar" / ("memo_%d" % (time.time_ns() & 0x7FFFFFFF))
        self.folder.mkdir(parents=True, exist_ok=True)
        self.dump = self.folder / "frame.ykd"
        for (year, month), days in (memos or {}).items():
            self.put_file(year, month, memo_serialize(year, month, days))
        self.app = App(["--accessory", "calendar%d" % variant, "--time", calendar_date(today), "--pos", "100,100",
                        "--scale", str(scale), "--settings-dir", "settings"] + list(extra) + ["--dump", str(self.dump)],
                       cwd=self.folder)

    def put_file(self, year, month, data):
        """A month's memo file in the session's settings folder, as it is (bytes)."""
        path = self.folder / "settings" / "memo" / ("%04d%02d.txt" % (year, month))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def files(self):
        """{file name: bytes} of the memo files on disk right now.  Read the way the frame dumps are
        (sharing delete): the app saves a month by replacing its file, and a plain reader - or the
        app's replace - was refused now and then."""
        out = {}
        for p in sorted((self.folder / "settings" / "memo").glob("*.txt")):
            try:
                data = read_shared(p)
            except OSError:
                data = None
            if data is not None:
                out[p.name] = data
        return out

    def close(self):
        try:
            self.app.close()
        finally:
            shutil.rmtree(self.folder, ignore_errors=True)       # this session's scratch, nothing else

    def check(self, ok, what):
        if not ok:
            print("FAIL memo (%s): %s" % (self.lang, what))
            self.failures.append(what)

    # ---- windows and frames ----
    def path(self, which):
        return self.dump if which == "cal" else str(self.dump) + ".memo"

    def frame(self, which="cal", timeout=5.0):
        """The window's frame once the app has dumped a new one."""
        time.sleep(0.15)                                       # let what the last step started land
        path = self.path(which)
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                surf = from_dump(path)
            except (ValueError, OSError):
                surf = None
            if surf is not None and surf.serial != self.seen.get(path):
                self.seen[path] = surf.serial
                return surf
            time.sleep(0.03)
        raise RuntimeError("no new frame from the %s at %s" % (which, path))

    def window(self, cls):
        for hwnd in windows_of(self.app.desk, self.app.proc.pid):
            if describe(hwnd)[0] == cls:
                return hwnd
        return None

    def wait_pad(self, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.memo = self.window("Yukikaze.memo")
            if self.memo:
                return self.memo
            time.sleep(0.03)
        raise RuntimeError("the memo pad did not open")

    def gone(self, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self.window("Yukikaze.memo"):
                self.memo = None
                return
            time.sleep(0.03)
        raise RuntimeError("the memo pad did not close")

    # ---- driving ----
    def post(self, hwnd, steps, pause=0.12):
        """Mouse steps at logical coordinates, as the Pad's scale has them on the window."""
        post_steps(hwnd, steps, pause, scale=self.scale)

    def open(self, month, day):
        """Starts the calendar (it opens on "today") and opens the pad on `day` of `month`."""
        self.cal = self.app.wait_windows(1)[0]
        time.sleep(0.3)
        self.go(month)
        self.click_day(day)

    def go(self, month):
        """Walks the calendar to `month` with its buttons; -> its frame."""
        self.post(self.cal, month_walk(calendar_buttons(self.variant), self.month, month))
        self.month = month
        return self.frame("cal")

    def click_day(self, day, opens_pad=True):
        """Clicks the calendar's cell of `day` (0 = an empty cell) in the month it shows; -> its frame."""
        tools_path()
        from golden_vectors import day_point
        self.post(self.cal, [("click",) + day_point(self.variant, self.month[0], self.month[1], day)])
        frame = self.frame("cal")
        if opens_pad:
            self.wait_pad()
            time.sleep(0.15)
            self.pad_frame = self.frame("memo")               # the last frame the opening made
        return frame

    def empty_cell(self):
        """Clicks the empty cell before day 1 (the month must not start on a Sunday); -> the calendar's frame."""
        tools_path()
        from golden_vectors import day_point, GRID
        x, y = day_point(self.variant, self.month[0], self.month[1], 1)
        self.post(self.cal, [("click", x - 2 * GRID[self.variant][2], y)])
        return self.frame("cal")

    def hold(self, x, y):
        """Presses the pad's left button at (x, y) and leaves it pressed; -> the pad's frame while it is."""
        self.post(self.memo, [("down", x, y)], pause=0)
        return self.frame("memo")

    def release_off(self):
        """Ends a held press off the button, so that nothing is clicked; -> the pad's frame."""
        self.post(self.memo, [("move", 2, 2), ("up", 2, 2)], pause=0)
        return self.frame("memo")

    def exit_pad(self):
        """Clicks the pad's EXIT and waits until the pad is gone; -> the calendar's frame."""
        self.post(self.memo, [("click",) + centre(memo_layout(self.variant)[MEMO_EXIT])])
        self.gone()
        return self.frame("cal")

    def command(self, ctl_id):
        """Posts the calendar the WM_COMMAND of one of its tray menu items (the menu itself needs a
        foreground window, which a private desktop has none of)."""
        user32.PostMessageW(self.cal, WM_COMMAND, ctl_id, 0)

    def edit(self):
        return user32.FindWindowExW(self.memo, None, "Edit", None)

    def send(self, hwnd, msg, wparam=0, lparam=0):
        result = ctypes.c_size_t()
        user32.SendMessageTimeoutW(hwnd, msg, wparam, lparam, 2, 3000, ctypes.byref(result))
        return result.value

    def edit_text(self):
        hwnd = self.edit()
        n = self.send(hwnd, WM_GETTEXTLENGTH)
        buf = ctypes.create_unicode_buffer(n + 1)
        self.send(hwnd, WM_GETTEXT, n + 1, ctypes.addressof(buf))
        return buf.value

    def edit_readonly(self):
        """Whether the pad's edit takes no typing.  Read from its style: EM_ISREADONLY (0x00BF, absent from
        the 2014 headers) answered 0 for a read-only edit on this system, and EM_SETREADONLY (0x00CF)
        sets instead of asking."""
        return user32.GetWindowLongW(self.edit(), -16) & ES_READONLY != 0

    def edit_vscroll(self):
        """Whether the pad's edit shows its scroll bar."""
        return user32.GetWindowLongW(self.edit(), -16) & WS_VSCROLL != 0

    def edit_lines(self):
        """The number of (wrapped) lines the pad's edit holds."""
        return self.send(self.edit(), EM_GETLINECOUNT)

    def edit_scroll_end(self):
        """Scrolls the pad's edit to its end; -> the index of its first visible line."""
        self.send(self.edit(), EM_LINESCROLL, 0, 1000)
        return self.send(self.edit(), EM_GETFIRSTVISIBLELINE)

    def type(self, text):
        """Replaces the edit's text as typing would: select all, then character by character (a line
        break as the Enter key; nothing = the Backspace key over the selection)."""
        edit = self.edit()
        self.send(edit, EM_SETSEL, 0, -1)
        for ch in (text or "\b"):
            user32.PostMessageW(edit, WM_CHAR, 13 if ch == "\n" else ord(ch), 1)
        want = text.replace("\n", "\r\n")
        deadline = time.time() + 5.0
        while time.time() < deadline:
            if self.edit_text() == want:
                return
            time.sleep(0.05)
        raise RuntimeError("the edit shows %r, not %r" % (self.edit_text(), want))

    def wait_memo(self, year, month, want, timeout=6.0):
        """Waits until the month's file on disk parses to `want` ({day: text}); -> whether it does."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            data = self.files().get("%04d%02d.txt" % (year, month))
            if data is not None and memo_parse(data) == want:
                return True
            time.sleep(0.05)
        return False

    # ---- dialogs: the app's modal windows, driven like the pad ----
    def children(self, hwnd):
        """[(window, class, control id, title)] of everything under `hwnd`."""
        out = []
        user32.EnumChildWindows(hwnd, WNDENUMPROC(lambda h, _: (out.append(
            (h, describe(h)[0], user32.GetWindowLongW(h, -12) & 0xFFFFFFFF, describe(h)[1])) or True)), 0)
        return out

    def dialog(self, title=None, timeout=8.0):
        """Waits for one of the app's dialog boxes (class #32770), by its title when given; -> its window."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            for hwnd in windows_of(self.app.desk, self.app.proc.pid):
                if describe(hwnd)[0] == "#32770" and (title is None or describe(hwnd)[1] == title):
                    return hwnd
            time.sleep(0.05)
        raise RuntimeError("no dialog%s appeared" % ("" if title is None else " titled %r" % title))

    def no_dialog(self, timeout=5.0):
        """Waits until the app has no dialog box left; -> whether it has none."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not any(describe(h)[0] == "#32770" for h in windows_of(self.app.desk, self.app.proc.pid)):
                return True
            time.sleep(0.05)
        return False

    def dialog_text(self, hwnd):
        """What a dialog box says: its static controls' texts."""
        return " ".join(title for _h, cls, _id, title in self.children(hwnd) if cls == "Static" and title)

    def wait_child(self, hwnd, cls, ctl_id, timeout=6.0):
        """Waits for a dialog's control (a dialog's children come up one after the other); -> its window."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            found = [h for h, c, cid, _t in self.children(hwnd) if c == cls and cid == ctl_id]
            if found:
                return found[0]
            time.sleep(0.05)
        raise RuntimeError("no %s with the id %d under %s" % (cls, ctl_id, hwnd))

    def end_dialog(self, hwnd, ctl_id=1):
        """Ends a dialog box as its button `ctl_id` (1 = OK) being clicked would."""
        user32.PostMessageW(hwnd, WM_COMMAND, ctl_id, 0)

    def answer(self, title, ctl_id=1):
        """One of the app's message dialogs, already up: reads what it says and its buttons [(id, caption)],
        ends it with the button `ctl_id` and waits until it has gone."""
        hwnd = self.dialog(title)
        said = self.dialog_text(hwnd)
        buttons = [(cid, t) for _h, cls, cid, t in self.children(hwnd) if cls == "Button"]
        self.end_dialog(hwnd, ctl_id)
        if not self.no_dialog():
            raise RuntimeError("the dialog titled %r did not go" % title)
        return said, buttons


def legacy_file(days):
    """A memo file of the 2003 version as the recorded R/W vectors describe it (tests/golden: 13950 bytes
    read and written whole, a memo at 450 * (day - 1), at most 440 bytes): 31 records of 450 Shift-JIS
    bytes, each memo NUL-terminated in its day's record.  days: {day: text}."""
    data = bytearray(31 * 450)
    for day, text in days.items():
        raw = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("cp932")
        assert len(raw) < 440, len(raw)
        data[450 * (day - 1):450 * (day - 1) + len(raw)] = raw
    return bytes(data)


# (file name, bytes): what a folder of the 2003 version might hold - two real memo files, and two
# .dat files that are not memo files and must be left alone
LEGACY_FOLDER = (
    ("200302.dat", lambda: legacy_file({15: "十五日", 20: "imported memo\r\n二行目"})),
    ("199912.dat", lambda: legacy_file({3: "old memo"})),
    ("notes.dat", lambda: b"not a memo file" * 40),
    ("200313.dat", lambda: legacy_file({1: "month 13"})),
)


def strings(lang):
    """{key: text} of one UI language's source file (src/i18n/strings_<lang>.txt)."""
    out = {}
    for line in (ROOT / "src" / "i18n" / ("strings_%s.txt" % lang)).read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and " = " in line:
            key, text = line.split(" = ", 1)
            out[key] = text
    return out


def combo_items(pad, combo):
    """The items of a combo box, read one by one."""
    items = []
    for i in range(pad.send(combo, CB_GETCOUNT)):
        buf = ctypes.create_unicode_buffer(256)
        pad.send(combo, CB_GETLBTEXT, i, ctypes.addressof(buf))
        items.append(buf.value)
    return items


@register("memo_import")
def case_memo_import(_):
    """The tray menu's "Import memos from the 2003 version".

    First the menu command itself, in the three languages: the Open dialog it brings up, with its title,
    file types and buttons as the strings files have them.  (That dialog only acts for the foreground
    window, which a private desktop has none of, so it cannot be driven to a pick here: that one step
    is for a check on the real desktop.)

    Then what follows a pick, in the real process, started with --show import=<folder>: every
    <yyyy><mm>.dat in the folder is converted (a day that has a memo already is left alone, as are
    files that are not memo files, and the old files themselves are never touched), the outcome is
    reported, the pad shows an imported memo, the same folder again has nothing left, and a folder
    that cannot be read is reported so.  Returns the number of failed checks (0 = pass)."""
    failed = 0
    for lang in ("ja", "zh", "en"):
        text = strings(lang)
        pad = Pad(1, (2026, 12, 9), extra=["--lang", lang], lang=lang)
        try:
            pad.cal = pad.app.wait_windows(1)[0]
            time.sleep(0.3)
            pad.command(40002)                                  # the menu item's id, as the menu sends it
            opener = pad.dialog()
            seen = describe(opener)[1]
            types = pad.wait_child(opener, "ComboBox", 1136)    # "Files of type:"
            names = combo_items(pad, types)
            pad.check(seen == text["calendar.import_pick"], "the Open dialog's title is %r" % seen)
            pad.check(names == ["%s (*.dat)" % text["calendar.import_memo_files"], "%s (*.*)" % text["calendar.import_all_files"]],
                      "its file types are %r" % names)
            buttons = {cid: t for _h, cls, cid, t in pad.children(opener) if cls == "Button"}
            pad.check(1 in buttons and 2 in buttons, "it has Open and Cancel: %r" % buttons)
        finally:
            pad.close()                                         # the dialog will not go for a posted message
        failed += len(pad.failures)
        print("memo_import, the Open dialog (%s): %r; types %r; buttons %r" % (lang, seen, names, buttons))

    # what follows a pick, in the real process (--show import=<folder>); the messages are the app's own
    # dialogs, so their buttons are read in the UI language too
    folder = OUT / "calendar" / ("legacy_%d" % (time.time_ns() & 0x7FFFFFFF))
    folder.mkdir(parents=True, exist_ok=True)
    before = {name: make() for name, make in LEGACY_FOLDER}
    for name, data in before.items():
        (folder / name).write_bytes(data)
    shots = []
    text = strings("en")
    pad = Pad(1, (2026, 12, 9), memos={(2003, 2): {15: "existing memo"}},
              extra=["--lang", "en", "--show", "import=" + str(folder)], lang="en")
    try:
        box = pad.dialog(text["calendar.import_title"])
        time.sleep(0.15)
        shots.append(("en, two memos imported", capture_printwindow(box, 0x00FFFFFF)))
        said, buttons = pad.answer(text["calendar.import_title"])
        pad.check(said == text["calendar.import_done"] % 2 and buttons == [(1, text["common.ok"])],
                  "two memos imported, reported as %r with %r" % (said, buttons))
        pad.check(memo_parse(pad.files()["200302.txt"]) == {15: "existing memo", 20: "imported memo\r\n二行目"},
                  "the month's file: the imported memo beside the one that was there")
        pad.check(memo_parse(pad.files()["199912.txt"]) == {3: "old memo"}, "the other month's file")
        pad.check({name: (folder / name).read_bytes() for name in before} == before, "the old files were not touched")
        pad.open((2003, 2), 20)
        pad.check(pad.edit_text() == "imported memo\r\n二行目", "the pad shows the imported memo on its day")
        pad.click_day(15)
        pad.check(pad.edit_text() == "existing memo", "and the memo that was there on its")
    finally:
        pad.close()
    # the same folder again: every session here starts with its own empty settings, so "nothing left"
    # is what the first run left: the imported memos already in place
    imported = {(2003, 2): {15: "existing memo", 20: "imported memo\r\n二行目"}, (1999, 12): {3: "old memo"}}
    for lang, where, key in (("ja", folder, "calendar.import_none"), ("zh", folder / "nowhere", "calendar.import_failed"),
                             ("en", folder, "calendar.import_none")):
        text = strings(lang)
        pad = Pad(1, (2026, 12, 9), memos=imported,
                  extra=["--lang", lang, "--show", "import=" + str(where)], lang=lang)
        try:
            box = pad.dialog(text["calendar.import_title"])
            time.sleep(0.15)
            shots.append(("%s, %s" % (lang, key.rsplit(".", 1)[1]), capture_printwindow(box, 0x00FFFFFF)))
            said, buttons = pad.answer(text["calendar.import_title"])
            pad.check(said == text[key] and buttons == [(1, text["common.ok"])], "reported as %r with %r" % (said, buttons))
        finally:
            pad.close()
        failed += len(pad.failures)
    shutil.rmtree(folder, ignore_errors=True)
    print("memo_import: %d failed check(s)" % failed)
    if shots:
        sheet([("[import %s] " % "en" + c, s) for c, s in shots[:1]] + [("[message, %s] " % "" + c, s) for c, s in shots[1:]],
              OUT / "memo_import.png", columns=3, cell=(560, 190),
              title="Import memos: the calendar's own message dialogs, en / ja / zh (PrintWindow)")
    return failed

@register("memo_exact")
def case_memo_exact(_):
    """Pixel-for-pixel: the pad's composed frame (its --dump) against the original's recorded WM_PAINT
    plan for the dates of the golden vectors, with SAVE / EXIT unpressed and pressed (the original's
    WM_DRAWITEM plans at the places it made the buttons), for both calendars.  The pad is opened by
    posted clicks on the calendar's real day cell, its buttons pressed by posted mouse messages.
    Needs the originals + unicorn.  Returns the number of differing pixels (0 = pass)."""
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print("SKIP memo_exact: unicorn not available")
        return 0
    if not (ROOT / "extracted" / "YUKIKAZE" / "CALENDAR" / "CALENDAR1.EXE").exists():
        print("SKIP memo_exact: originals not available")
        return 0
    bad_total = frames = 0
    plans = memo_plans()                                     # recorded from calendar1; both originals share them
    for variant in (1, 2):
        for _recorded_variant, date, plan in plans:
            pad = Pad(variant, date)
            try:
                pad.open(date[:2], date[2])
                got = [("as opened", pad.pad_frame, ())]
                layout = memo_layout(variant)
                for ctl_id in (MEMO_SAVE, MEMO_EXIT):
                    got.append(("%s pressed" % MEMO_NAME[ctl_id], pad.hold(*centre(layout[ctl_id])), (ctl_id,)))
                    got.append(("%s released off the button" % MEMO_NAME[ctl_id], pad.release_off(), ()))
            finally:
                pad.close()
            w, h, plain_rows = memo_reference(variant, plan)
            for what, surf, pressed in got:
                rows, control = plain_rows, 0
                if pressed:
                    rows = memo_reference(variant, plan, pressed)[2]
                    # the instrument: a pressed button must change the frame, or the comparison proves nothing
                    control = sum(1 for y in range(h) for x in range(w) if rows[y][x] != plain_rows[y][x])
                name = "calendar%d pad %04d-%02d-%02d %s" % ((variant,) + date + (what,))
                bad_total += compare_frame(surf, w, h, rows, name)
                frames += 1
                if pressed:
                    raw = surf.bgra()
                    changed = sum(1 for y in range(h) for x in range(w)
                                  if raw[(y * w + x) * 4:(y * w + x) * 4 + 4] == bytes(rows[y][x])
                                  and rows[y][x] != plain_rows[y][x])
                    if not control or not changed:
                        print("FAIL %s: the pressed frame is not told from the unpressed one (original %d px, app %d px)"
                              % (name, control, changed))
                        bad_total += 1
    print("memo_exact: %d frames compared pixel by pixel (both buttons pressed and released in each), "
          "%d differing pixels" % (frames, bad_total))
    return bad_total


GARBAGE = b"this is not a memo file\n:5\nno tab here\n"


@register("memo_flow")
def case_memo_flow(_):
    """The pad through its real controls - day cells, the edit, EXIT - by posted messages, in the three
    UI languages: a memo the harness wrote is loaded, one that is typed is saved when the day is switched
    and by the autosave, an emptied one is removed, an empty cell empties the selection and leaves the
    pad, EXIT closes the pad and empties the selection, an unreadable month is shown read-only and never
    written over.  Returns the number of failed checks (0 = pass)."""
    kept, typed = "日本語のメモ\r\n二行目 😀", "新しいメモ\nsecond line"
    typed_crlf = typed.replace("\n", "\r\n")
    failed = 0
    for lang in ("ja", "zh", "en"):
        # the month with nothing selected, today framed - in the language's own art (the Chinese plate and
        # plaques are not the Japanese ones; a Japanese frame here failed the Chinese checks for a day)
        plain = calendar_session(1, (2026, 12, 9), lang=lang).bgra()
        pad = Pad(1, (2026, 12, 9), memos={(2026, 12): {3: kept, 9: "English memo"}}, extra=["--lang", lang], lang=lang)
        try:
            pad.put_file(2026, 11, GARBAGE)
            pad.open((2026, 12), 3)
            pad.check(pad.edit_text() == kept and not pad.edit_readonly(), "the memo the harness wrote is loaded")
            pad.type(typed)
            pad.click_day(9)
            pad.check(pad.edit_text() == "English memo", "the pad follows the clicked day")
            pad.check(memo_parse(pad.files()["202612.txt"]) == {3: typed_crlf, 9: "English memo"},
                      "switching the day saved what was typed")
            pad.type("x")
            pad.check(pad.wait_memo(2026, 12, {3: typed_crlf, 9: "x"}), "the autosave wrote without a switch")
            pad.type("")
            pad.click_day(15)
            pad.check(memo_parse(pad.files()["202612.txt"]) == {3: typed_crlf}, "an emptied memo is removed")
            pad.check(pad.empty_cell().bgra() == plain, "an empty cell emptied the selection")
            pad.check(pad.window("Yukikaze.memo") == pad.memo and pad.edit_text() == "", "and left the pad as it was")
            pad.click_day(3)
            pad.check(pad.edit_text() == typed_crlf, "the pad shows the clicked day's saved memo")
            pad.check(pad.exit_pad().bgra() == plain, "EXIT closed the pad and emptied the selection")
            pad.click_day(3)
            pad.check(pad.edit_text() == typed_crlf, "the pad reopened with the saved memo")
            pad.go((2026, 11))
            pad.click_day(5)
            shown = pad.edit_text()
            pad.check(pad.edit_readonly() and "2026-11" in shown, "an unreadable month is shown read-only: %r" % shown)
            edit = pad.edit()
            for ch in "typed anyway":
                user32.PostMessageW(edit, WM_CHAR, ord(ch), 1)
            time.sleep(0.4)
            pad.click_day(6)
            pad.check(pad.edit_text() == shown and pad.files()["202611.txt"] == GARBAGE, "the unreadable file was not written over")
            pad.go((2026, 12))
            pad.click_day(3)
            pad.check(pad.edit_text() == typed_crlf and not pad.edit_readonly(), "back in a readable month the pad writes again")
            # The scroll bar is there only while the memo needs it: a memo that fits has none, and it
            # appears with the first line that does not fit.
            pad.check(not pad.edit_vscroll(), "a memo that fits has no scroll bar")
            first_bar = None
            for count in range(1, 40):
                pad.type("\n".join(["x"] * count))
                if pad.edit_vscroll():
                    first_bar = count
                    break
            pad.check(first_bar is not None and pad.edit_lines() == first_bar,
                      "the scroll bar came with the memo outgrowing the pad (%s lines)" % first_bar)
            pad.check(pad.edit_scroll_end() > 0, "with the bar the end of a long memo can be scrolled to")
            pad.type("x")
            pad.check(not pad.edit_vscroll() and pad.send(pad.edit(), EM_GETFIRSTVISIBLELINE) == 0,
                      "and the bar goes when the memo fits again")
        finally:
            pad.close()
        failed += len(pad.failures)
        print("memo_flow %s: %d failed check(s); the pad shows %s lines before it needs the scroll bar" % (
            lang, len(pad.failures), first_bar - 1 if first_bar else "?"))
    return failed

MEMO_TEXT = {
    "ja": "今日のメモ。\n・雪風のカレンダーを確認する\n・返事を書く",
    "zh": "今天的备忘。\n· 检查雪风的日历\n· 写回信",
    "en": "A memo for today.\n- check the Yukikaze calendar\n- write back",
}
LONG_MEMO = "\n".join("%02d 行目: 長いメモは行で折り返され、スクロールバーで読めます。" % i for i in range(1, 21))


@register("memo_shots")
def case_memo_shots(_):
    """The pad as the system renders it (PrintWindow) beside its calendar, with memos on it: both
    calendars in ja / zh / en; then a long memo with the scroll bar, scale 1.5 and an unreadable month,
    with the text magnified."""
    items = []
    for variant in (1, 2):
        for lang in ("ja", "zh", "en"):
            pad = Pad(variant, (2026, 12, 9), memos={(2026, 12): {9: MEMO_TEXT[lang]}}, extra=["--lang", lang])
            try:
                pad.open((2026, 12), 9)
                items.append(("CALENDAR%d + memo pad, %s" % (variant, lang), pad_pair_shot(pad)))
            finally:
                pad.close()
    sheet(items, OUT / "memo_shots.png", columns=3, cell=(470, 350), title="The memo pad beside its calendar, ja / zh / en (x = calendar1, x = calendar2)")

    items = []
    pad = Pad(1, (2026, 12, 9), memos={(2026, 12): {9: LONG_MEMO}}, extra=["--lang", "ja"])
    try:
        pad.open((2026, 12), 9)
        items.append(("CALENDAR1, a long memo (ja)", pad_pair_shot(pad)))
    finally:
        pad.close()
    pad = Pad(1, (2026, 12, 9), memos={(2026, 12): {9: MEMO_TEXT["zh"]}}, scale="1.5", extra=["--lang", "zh"])
    try:
        pad.open((2026, 12), 9)
        items.append(("CALENDAR1 scale 1.5 (zh)", pad_pair_shot(pad)))
    finally:
        pad.close()
    pad = Pad(2, (2026, 12, 9), extra=["--lang", "en"])
    try:
        pad.put_file(2026, 11, GARBAGE)
        pad.open((2026, 11), 5)
        items.append(("CALENDAR2, an unreadable month (en)", pad_pair_shot(pad)))
    finally:
        pad.close()
    sheet(items, OUT / "memo_shots_detail.png", columns=3, cell=(720, 540),
          title="CALENDAR: long memo with the scroll bar, scale 1.5, unreadable month")

    items = []
    for lang in ("ja", "zh", "en"):
        pad = Pad(1, (2026, 12, 9), memos={(2026, 12): {9: MEMO_TEXT[lang]}}, extra=["--lang", lang])
        try:
            pad.open((2026, 12), 9)
            pad_pair_shot(pad)
            items.append(("pad text, %s (x3)" % lang, zoom(pad.pad_surf, 24, 36, 178, 250, 3)))
        finally:
            pad.close()
    sheet(items, OUT / "memo_shots_text.png", columns=3, cell=(560, 780), title="The pad's text as rendered, x3: ja / zh / en")


# ---------------------------------------------------------------- calculators
WM_KEYDOWN, WM_KEYUP, VK_SHIFT, VK_CONTROL = 0x0100, 0x0101, 0x10, 0x11
_ti(user32.AttachThreadInput, wt.DWORD, wt.DWORD, wt.BOOL)
_ti(user32.GetKeyboardState, ctypes.POINTER(ctypes.c_ubyte))
_ti(user32.SetKeyboardState, ctypes.POINTER(ctypes.c_ubyte))
CALC_TOKEN = {100 + d: str(d) for d in range(10)}       # a calculator key's id -> how the vectors spell it
CALC_TOKEN.update({110: "+", 111: "-", 112: "*", 113: "/", 114: "=", 115: "AC", 116: "C", 117: "M+", 118: "M-",
                   119: "MR", 120: "MC", 121: ".", 122: "%", 130: "EXIT"})
CALC_TOKEN_KEY = {token: key for key, token in CALC_TOKEN.items()}
CALC_LINE = re.compile(r'calculator: powered=(\d) display="([^"]*)" b="([^"]*)" c="([^"]*)" m=(\d) e=(\d) held=(\d+) '
                       r'press=(\d+)')                 # (held / press are key ids, 100 and up: one digit was not enough)
_calc_oracles = {}


def calculator_oracle(variant):
    """The original CALCULATOR<variant> with its face up and its keys answering, its window procedure
    interpreted by tools/emu.py."""
    tools_path()
    from emu import CalculatorOracle
    if variant not in _calc_oracles:
        _calc_oracles[variant] = CalculatorOracle(variant)
        _calc_oracles[variant].power_on()
    return _calc_oracles[variant]


def calc_keys(variant):
    """{id: (x, y, w, h)} of the original's 24 keys, in logical pixels."""
    return calculator_oracle(variant).buttons()


def calc_clicks(keys):
    """The steps that click the keys a sequence names: "5+3=" -> [("click", 105), ("click", 110), ...]"""
    tools_path()
    from golden_vectors import calc_expand
    return [("click", CALC_TOKEN_KEY[t]) for t in calc_expand(keys)]


def calc_log_states(path):
    """The app's account of its panels, one dict per composed frame, from its log."""
    states = []
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            m = CALC_LINE.search(line)
            if m:
                states.append({"powered": int(m.group(1)), "display": m.group(2), "line_b": m.group(3),
                               "line_c": m.group(4), "m": int(m.group(5)), "e": int(m.group(6)), "held": int(m.group(7)),
                               "press": int(m.group(8))})
    return states


def calc_post_key(hwnd, vk, shift=False, control=False):
    """Posts a WM_KEYDOWN / WM_KEYUP pair to a window with Shift / Ctrl held or not - as far as the
    window's own thread sees it: its key state is set through a shared input queue (the app asks
    GetKeyState, which posted messages alone do not touch)."""
    me = kernel32.GetCurrentThreadId()
    owner = wt.DWORD()
    thread = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    state = (ctypes.c_ubyte * 256)()
    user32.GetKeyboardState(state)
    state[VK_SHIFT], state[VK_CONTROL] = 0x80 if shift else 0, 0x80 if control else 0
    attached = user32.AttachThreadInput(me, thread, True)
    try:
        user32.SetKeyboardState(state)
        user32.PostMessageW(hwnd, WM_KEYDOWN, vk, 0)
        time.sleep(0.08)
        user32.PostMessageW(hwnd, WM_KEYUP, vk, 0)
    finally:
        if attached:
            user32.AttachThreadInput(me, thread, False)


def calc_session(variant, steps=(), scale="1", lang="ja", show="on", pause=0.12, extra=()):
    """Runs the calculator on its private desktop, posts `steps` to its window and returns
    [(frame, state)] - before the first step and after every one: the frame it composed once it had
    settled, and its own account of its panels written with that frame (see settled).

    steps: ("click", key id) | ("down", key id) | ("move", x, y) | ("up", x, y) | ("key", vk[, shift, ctrl]) |
           ("wait", seconds).  "down" holds the key under the cursor, "move" takes the cursor to a
           logical point and "up" releases there (off the key: no click), "key" posts a WM_KEYDOWN /
           WM_KEYUP pair.
    show: "on" = powered at once (the harness's shortcut past the start-up second), "splash" = never
    powered, None = the real start: the start-up picture for a second, then the face."""
    tools_path()
    from golden_vectors import calc_expand
    folder = OUT / "calculator" / ("session_%d" % (time.time_ns() & 0x7FFFFFFF))
    folder.mkdir(parents=True, exist_ok=True)
    dump, log = folder / "frame.ykd", folder / "settings" / ("log-calculator%d.txt" % variant)
    args = ["--accessory", "calculator%d" % variant, "--pos", "100,100", "--scale", str(scale),
            "--settings-dir", "settings", "--lang", lang] + (["--show", show] if show else [])
    app = App(args + list(extra) + ["--dump", str(dump)], cwd=folder)
    out = []
    try:
        hwnd = app.wait_windows(1)[0]
        time.sleep(pause)
        keys, factor = calc_keys(variant), float(scale)

        def post(msg, x, y, wparam=0):
            user32.PostMessageW(hwnd, msg, wparam,
                                ((int(round(y * factor)) & 0xFFFF) << 16) | (int(round(x * factor)) & 0xFFFF))
        for step in [("wait", 0)] + list(steps):
            kind = step[0]
            before = len(calc_log_states(log))
            if kind in ("click", "down", "up", "move"):
                if kind in ("move", "up"):
                    x, y = step[1], step[2]
                else:
                    kx, ky, w, h = keys[step[1]]
                    x, y = kx + w / 2.0, ky + h / 2.0
                if kind == "click":
                    post(WM_LBUTTONDOWN, x, y, MK_LBUTTON)
                    time.sleep(pause)
                    post(WM_LBUTTONUP, x, y)
                else:
                    post({"down": WM_LBUTTONDOWN, "up": WM_LBUTTONUP, "move": WM_MOUSEMOVE}[kind], x, y,
                         MK_LBUTTON if kind == "down" else 0)
            elif kind == "key":
                calc_post_key(hwnd, *step[1:])
            if kind == "wait":
                time.sleep(step[1])
            # how the step ends: the key let go of ("click", "up"), held ("down"), held with the cursor
            # off it ("move"), a keyboard key acted on - and each of these steps has the app account of
            # itself at least once
            after = {"click": lambda s: s["press"] == 0,
                     "down": lambda s, key=step[1]: s["press"] == key,
                     "move": lambda s: s["press"] != 0,
                     "up": lambda s: s["press"] == 0,
                     "key": lambda s: s["held"] == 0}.get(kind)
            out.append(settled(dump, lambda: calc_log_states(log), after, least=before + (1 if after else 0)))
    finally:
        app.close()
    shutil.rmtree(folder, ignore_errors=True)          # everything is read: the session's scratch goes
    return out


def calc_reference(variant, state, pressed=(), powered=None):
    """The ORIGINAL's window for the state the app reports - the strings written into the original's
    globals and its WM_PAINT run by the emulator - with the keys `pressed` showing their pressed faces:
    the plan applied to the exported bitmaps, over the shape the start-up picture's colour key cut
    (which is how the original cut its window region).  The E mark is asked of that paint with its flag
    set: the original lit it only for its double-operator quirk, the remake for an error.  A tape line
    longer than the panel is asked for by its end, which is what the remake shows (the original drew
    the line's start, off the panel).  `powered`: None = as the app says; False = the start-up picture.
    -> (w, h, rows of (b, g, r, a))."""
    tools_path()
    from emu import CalculatorOracle
    from golden_vectors import CALC_TAPE_CHARS, calc_plan
    module = "calculator%d" % variant
    show = state["powered"] if powered is None else int(powered)
    if show:
        oracle = calculator_oracle(variant)
    else:
        oracle = CalculatorOracle(variant)             # as WM_CREATE leaves it: the start-up picture is up
    fit = CALC_TAPE_CHARS[variant]
    plan = calc_plan(oracle, display=state["display"], line_b=state["line_b"][-fit:], line_c=state["line_c"][-fit:],
                     flag_m=state["m"], flag_e=0 if show and state["e"] else 0xFF, show=show)   # (the flag: 0 = lit, 0xFF = out)
    frame = keyed_frame(module, 109)                   # the start-up picture decides the window's shape
    for b in plan:
        blit_into(frame, module, b)
    for ctl_id, (x, y, _w, _h) in sorted(calc_keys(variant).items()):
        for b in oracle.draw_item(ctl_id, ctl_id in pressed):
            blit_into(frame, module, (x + b.x, y + b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop))
    return frame_rows(frame)


def calc_compare(variant, frame, state, pressed=(), what=""):
    """The app's frame against the original's paint of the state the app says it is in; -> differing
    pixels (1, and a line, when the app logged no state)."""
    if state is None:
        print("MISMATCH %s: the app logged no state" % what)
        return 1
    w, h, rows = calc_reference(variant, state, pressed)
    return compare_frame(frame, w, h, rows, what)


# What the keys type.  Every frame after every key is compared with the original's paint of the state
# the app reports - whatever the sums come to: where the original's arithmetic is wrong the remake's
# result is painted by the original's own code all the same.
CALC_SCENARIOS = {
    1: ["123456789", "987654321", "120120120", "12+34*56/7=", "1/0=", "5-10=", "0.1-0.5=", "2/3=", "999999999+1=",
        "0.12345678", "12345678.", ".5+1=", "5+3%", "200-10%", "5,M+", "5,+,3,M+,MR", "123456789-123456788=",
        "0.0000001*0.1=", "5+3==", "1-1000=", "1234567890123=", "5,+,3,=,M+,MC", "9.9999999", "123456789+987654321=",
        "1/3*3=", "5,+,3,M+,4,=", "7,+,3,MR,=", "5,+,3,=,C,4,+,1,=", "5,+,*,3,=", "1,/,0,=,C,5,+,3,=", "9999999999."],
    2: ["12345", "98760", "50505", "12+34*5=", "1/0=", "5-10=", "0.1-0.5=", "2/3=", "99999+1=", "0.123", "1234.",
        ".5+1=", "5+3%", "200-10%", "5,M+", "5,+,3,M+,MR", "12345-12344=", "5+3==", "1-1000=", "5,+,3,=,M+,MC",
        "9.999", "1234+5678=", "5,+,3,M+,4,=", "7,+,3,MR,=", "5,+,3,=,C,4,+,1,=", "5,+,*,3,=", "1,/,0,=,C,5,+,3,="],
}
# Sequences on which the ORIGINAL's own key handling is sound - established key by key with
# tools/emu.py against the model (tests/_scratch/_calc_agree.py): there its state after every key
# must be the remake's (display, both tape lines, the M mark).  Not in here on purpose: everything
# where the original is wrong or only quirky - a truncated quotient (2 / 3 = 0.6666666), a percentage
# after + or - (5 + 3 % = 5.03), a memory key without an operator before it (5 M+ keeps 0), a
# negative result near zero (0 - 0.5 = E), '=' pressed again (it does nothing), C (which keeps the
# operator waiting), a line grown past fifteen characters (it is split), an operator typed after a
# result (the line then starts with the operator).
CALC_AGREED = {
    1: ["12+34*56/7=", "10/4=", "7/2=", "1/3=", "1/0=", "1,/,0,=,5,+,3,=", "1,/,0,=,C,5,+,3,=", "5,/,0,=,M+",
        "5,/,0,+,C,3,=", "0/0=", "999999999+1=", "999999999*2=", "99999999.95=", "5,+,999999999,=", "0-5=",
        "0.1-0.5=", "5-10=", "0,-,999999999,=", "0,-,123456789,=", "5-5=", "200,*,10,%", "200,/,10,%", "5,=,=",
        "=,5", "AC,5,=", "5,+,3,AC,7,=", "5,C", "5,.,.", "0,0,0,5", "5,.,5,.,5", "0.1+0.2=", "5,M+,3,M+,4,=",
        "5,M+", "5,M+,M+", "5,M-,3,M-", "5,+,3,M+", "5,=,M+", "1,2,3,4,5,6,7,8,9,0,1,2,3,=", "12345678.,9,=",
        "0.,0,0,0,0,0,0,1,2,3,=", "1234567.,8,9,="],
    2: ["12+34*56/7=", "10/4=", "7/2=", "8/2=", "1/0=", "1,/,0,=,5,+,3,=", "1,/,0,=,C,5,+,3,=", "1,/,0,=,AC", "5/0=",
        "5,/,0,+,C,3,=", "0/0=", "5,/,0,=,M+", "1,/,0,=,MR", "0-5=", "3-5=", "1,-,2.5,=", "0.1-0.5=", "5-10=",
        "1,-,1000,=", "5-5=", "200,*,10,%", "200,/,10,%", "=,%", "5,+,%", "5,=,=", "=,5", "AC,5,=", "5,+,3,AC,7,=",
        "C", "AC", "5,C", "MC", "5,.,.", "0,0,0,5", "5,.,5,.,5", "0.1+0.2=", "5,M+,3,M+,4,=", "5,M+", "5,M+,M+",
        "5,M-,3,M-", "5,+,3,M+", "5,=,M+", "5,M+,3,=", "5,M+,3,M+"],
}


@register("calc_exact")
def case_calc_exact(_):
    """The calculators, pixel for pixel and key by key.

    1. Every key of both calculators held down: its pressed face against the original's.
    2. The start-up picture held; and the real start: the picture, then the face a second later.
    3. The SCENARIOS typed by posted clicks: every frame against the original's paint of the state
       the app reports; and on the AGREED sequences the original's own key handling is run on the same
       keys, and its state after each of them must be the app's.
    4. The keyboard: posted keys, plain and with Shift / Ctrl, must do what the keys do.
    Needs the originals + unicorn.  Returns the number of mismatches (0 = pass)."""
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print("SKIP calc_exact: unicorn not available")
        return 0
    if not (ROOT / "extracted" / "YUKIKAZE" / "CALCULATOR" / "CALCULATOR1.EXE").exists():
        print("SKIP calc_exact: originals not available")
        return 0
    tools_path()
    from emu import CalculatorOracle
    from golden_vectors import CALC_TAPE_CHARS, calc_expand
    bad = frames = agreed = tails = 0
    for variant in (1, 2):
        fit = CALC_TAPE_CHARS[variant]
        ids = sorted(calc_keys(variant))
        # 1. every key held: down on it, a look, the cursor off it, up - which is no click
        steps = []
        for ctl_id in ids:
            steps += [("down", ctl_id), ("move", 2, 2), ("up", 2, 2)]
        shots = calc_session(variant, steps)
        assert len(shots) == 1 + 3 * len(ids)
        for i, ctl_id in enumerate(ids):
            frame, state = shots[1 + 3 * i]
            frames += 1
            bad += calc_compare(variant, frame, state, pressed=(ctl_id,), what="calculator%d key %d held" % (variant, ctl_id))
        # 2. the start-up picture held, then the real start
        frame, state = calc_session(variant, show="splash")[0]
        frames += 1
        bad += calc_compare(variant, frame, state, what="calculator%d start-up picture" % variant)
        if state is None or state["powered"] != 0:
            print("MISMATCH calculator%d: with --show splash the app reports %s" % (variant, state))
            bad += 1
        real = calc_session(variant, [("wait", 1.3)], show=None, pause=0.25)
        for got, seen in real:
            frames += 1
            bad += calc_compare(variant, got, seen, what="calculator%d real start" % variant)
        powers = [s["powered"] if s else None for _f, s in real]
        if powers != [0, 1]:
            print("MISMATCH calculator%d: the real start went through %s (the picture, then the face a second later)" % (
                variant, powers))
            bad += 1
        # 3. the scenarios, click by click
        for seq in CALC_SCENARIOS[variant]:
            for got, seen in calc_session(variant, calc_clicks(seq)):
                frames += 1
                bad += calc_compare(variant, got, seen, what="calculator%d typing %s" % (variant, seq))
                if seen and (len(seen["line_b"]) > fit or len(seen["line_c"]) > fit):
                    tails += 1
        for seq in CALC_AGREED[variant]:
            oracle = CalculatorOracle(variant)
            oracle.power_on()
            shots = calc_session(variant, calc_clicks(seq))
            assert len(shots) == 1 + len(calc_expand(seq))
            for (_got, seen), token in zip(shots, [""] + calc_expand(seq)):
                if token:
                    oracle.press(CALC_TOKEN_KEY[token])
                want = oracle.state()
                mine = (seen["display"], seen["line_b"], seen["line_c"], seen["m"]) if seen else None
                if mine != (want["display"], want["line_b"], want["line_c"], want["flag_m"]):
                    print("MISMATCH calculator%d %r: after %r the original shows %r, the app %r" % (
                        variant, seq, token, (want["display"], want["line_b"], want["line_c"], want["flag_m"]), mine))
                    bad += 1
                agreed += 1
    # 4. the keyboard: digits and Shift + '+' (the = key) with Enter; Shift + 5 (which is %), then M+,
    # Ctrl + R (MR) and Ctrl + C (MC); the pad's + 0 - 3, Delete (= C) and a digit
    keyboard = [[("key", ord("1")), ("key", ord("2")), ("key", 0xBB, True, False), ("key", ord("3")), ("key", 0x0D)],
                [("click", 105), ("key", ord("5"), True, False), ("click", 117), ("key", ord("R"), False, True),
                 ("key", ord("C"), False, True)],
                [("key", 0x6B), ("key", 0x60), ("key", 0x6D), ("key", 0x63), ("key", 0x2E), ("key", ord("5"))]]
    expected = ["15", "0.05", "5"]                    # 12 + 3 =; 5 % = 0.05 (recalled, the memory cleared); +0-3, C, 5
    for variant in (1, 2):
        for steps, want in zip(keyboard, expected):
            shots = calc_session(variant, steps)
            for got, seen in shots:
                frames += 1
                bad += calc_compare(variant, got, seen, what="calculator%d keyboard %s" % (variant, steps))
            if shots[-1][1] is None or shots[-1][1]["display"] != want:
                print("MISMATCH calculator%d: the keyboard %s ends at %s (the display should read %s)" % (
                    variant, steps, shots[-1][1], want))
                bad += 1
    print("calc_exact: %d frames compared pixel by pixel, %d key steps agreed with the original, %d frames with a tape "
          "line shown by its end, %d mismatch(es)" % (frames, agreed, tails, bad))
    return bad


CALC_SHOT_KEYS = {1: "1234,+,567,=,M+", 2: "123,+,45,=,M+"}     # a sum, then the memory: the M mark is on


@register("calc_shots")
def case_calc_shots(_):
    """The two calculators as the system shows them, magnified x2: a sum typed and the memory mark on
    at scales 1 / 1.5 / 2, the '=' key held, the start-up picture.  Also: the frame must be the same
    in ja, zh and en (no word in it depends on the language), and the tray menu's items."""
    bad = 0
    for variant in (1, 2):
        w, h = calculator_oracle(variant).SIZE[variant]
        first = None
        for lang in ("ja", "zh", "en"):
            shot = calc_session(variant, calc_clicks(CALC_SHOT_KEYS[variant]), lang=lang)[-1][0]
            if first is None:
                first = shot.bgra()
            elif shot.bgra() != first:
                print("MISMATCH calculator%d: the %s frame differs from the Japanese one" % (variant, lang))
                bad += 1
        for scale in ("1", "1.5", "2"):
            f = float(scale)
            frame = calc_session(variant, calc_clicks(CALC_SHOT_KEYS[variant]), scale=scale)[-1][0]
            assert (frame.w, frame.h) == (int(w * f + 0.5), int(h * f + 0.5)), (frame.w, frame.h, w * f, h * f)   # (sizes are rounded)
            big = zoom(frame, 0, 0, frame.w, frame.h, 2)
            save_png(OUT / ("calc%d_scale%s.png" % (variant, scale.replace(".", "_"))), big)
            print("wrote calc%d_scale%s.png (%dx%d, x2)" % (variant, scale, big.w, big.h))
        held = calc_session(variant, [("down", 114)])[-1][0]             # '=' held
        save_png(OUT / ("calc%d_held.png" % variant), zoom(held, 0, 0, held.w, held.h, 2))
        splash = calc_session(variant, show="splash")[0][0]
        save_png(OUT / ("calc%d_splash.png" % variant), zoom(splash, 0, 0, splash.w, splash.h, 2))
    for variant in (1, 2):
        run_case("calc/menu%d" % variant, ["--accessory", "calculator%d" % variant, "--pos", "100,100",
                                           "--settings-dir", "settings", "--lang", "ja", "--show", "on"],
                 menu=True, settle=0.3)
        log = OUT / ("calc/menu%d" % variant) / "settings" / ("log-calculator%d.txt" % variant)
        menu = []
        for line in log.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            m = re.search(r'id=(\d+) state=(0x[0-9a-fA-F]+) text="(.*)"', line)
            if m:
                menu.append("id %s %s" % (m.group(1), m.group(3)))
        print("calculator%d menu: %s" % (variant, menu))
    return bad


# ------------------------------------------------------------------ photo stands
WM_COMMAND = 0x0111
PHOTO_LINE = re.compile(r'photostand: style=(\d) picture=(\d) (\d+)x(\d+) at (-?\d+),(-?\d+) file="([^"]*)" plate=(\d)')
PHOTO_MENU = {40001: "pick", 40002: "frame0", 40003: "frame1", 40004: "frame2", 40005: "exit"}
PHOTO_TEXTS = {
    "ja": ["画像選択", "フレーム１", "フレーム２", "フレーム３", "終了"],           # the originals' menu, verbatim
    "zh": ["选择图片...", "相框 1", "相框 2", "相框 3", "退出"],
    "en": ["Choose a picture...", "Frame 1", "Frame 2", "Frame 3", "Exit"],
}
PHOTO_PICTURES = OUT / "photo" / "pictures"         # test pictures, made once
_photo_oracles = {}
_photo_pictures = None
_ti(kernel32.WritePrivateProfileStringW, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR)


def tests_path():
    """tests/ importable (pictures: the picture writers)."""
    if str(ROOT / "tests") not in sys.path:
        sys.path.insert(0, str(ROOT / "tests"))


def photo_oracle(variant):
    """The original PHOTOSTAND<variant> with its window procedure interpreted by tools/emu.py."""
    tools_path()
    from emu import PhotoStandOracle
    if variant not in _photo_oracles:
        _photo_oracles[variant] = PhotoStandOracle(variant)
    return _photo_oracles[variant]


def photo_log_states(path):
    """The app's account of its frame, one dict per composed frame, from its log."""
    states = []
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            m = PHOTO_LINE.search(line)
            if m:
                states.append({"style": int(m.group(1)), "picture": int(m.group(2)), "w": int(m.group(3)),
                               "h": int(m.group(4)), "x": int(m.group(5)), "y": int(m.group(6)), "file": m.group(7),
                               "plate": int(m.group(8))})
    return states


def photo_session(variant, steps=(), scale="1", lang="ja", picture=None, style=None, extra=(), pause=0.12,
                  ini=None):
    """Runs a photo stand on its private desktop, posts `steps` to its window and returns
    [(frame, state)] - before the first step and after every one: the frame it composed once it had
    settled and its own account of it (see settled); (None, None) where a step closed it.

    picture: the file "--show picture=<path>" starts it with; style: the frame last chosen, written to
    the stand's settings before it starts (None: nothing written - the default frame).
    steps: ("down", x, y) | ("move", x, y) | ("up", x, y) | ("click", x, y) | ("cmd", menu id) | ("wait", seconds),
    in logical pixels.  ini: a list - the stand's settings file as it stands when the session ends is
    appended to it."""
    folder = OUT / "photo" / ("session_%d" % (time.time_ns() & 0x7FFFFFFF))
    (folder / "settings").mkdir(parents=True, exist_ok=True)
    if style is not None:
        assert kernel32.WritePrivateProfileStringW("photostand%d" % variant, "type", str(style),
                                                   str(folder / "settings" / "yukikaze.ini"))
    dump, log = folder / "frame.ykd", folder / "settings" / ("log-photostand%d.txt" % variant)
    args = ["--accessory", "photostand%d" % variant, "--pos", "100,100", "--scale", str(scale),
            "--settings-dir", "settings", "--lang", lang] + (["--show", "picture=" + str(picture)] if picture else [])
    app = App(args + list(extra) + ["--dump", str(dump)], cwd=folder)
    out = []
    try:
        hwnd = app.wait_windows(1)[0]
        time.sleep(pause)
        factor = float(scale)

        def post(msg, x, y, wparam=0):
            user32.PostMessageW(hwnd, msg, wparam,
                                ((int(round(y * factor)) & 0xFFFF) << 16) | (int(round(x * factor)) & 0xFFFF))
        for step in [("wait", 0)] + list(steps):
            kind = step[0]
            before = len(photo_log_states(log))
            if kind == "cmd":
                user32.PostMessageW(hwnd, WM_COMMAND, step[1], 0)
            elif kind in ("click", "down", "move", "up"):
                x, y = step[1], step[2]
                if kind == "click":
                    post(WM_LBUTTONDOWN, x, y, MK_LBUTTON)
                    time.sleep(pause)
                    post(WM_LBUTTONUP, x, y)
                else:
                    post({"down": WM_LBUTTONDOWN, "up": WM_LBUTTONUP, "move": WM_MOUSEMOVE}[kind], x, y,
                         MK_LBUTTON if kind == "down" else 0)
            if kind == "wait":
                time.sleep(step[1])
            if kind == "click" and (app.proc.poll() is not None or _photo_window_gone(app)):
                out.append((None, None))                # EXIT: the stand closed itself
                break
            # how the step ends: the plate held ("down"), let go of while still under the mouse ("move"),
            # let go of ("up", "click") - every mouse step of the cases is on the plate, and each makes the
            # app account of itself; a menu entry ("cmd") may change nothing at all
            after = {"down": lambda s: s["plate"] == 1,
                     "move": lambda s: s["plate"] == 0,
                     "up": lambda s: s["plate"] == 0,
                     "click": lambda s: s["plate"] == 0}.get(kind)
            out.append(settled(dump, lambda: photo_log_states(log), after, least=before + (1 if after else 0)))
    finally:
        app.close()
    if ini is not None:
        ini.append((folder / "settings" / "yukikaze.ini").read_text(encoding="utf-16"))
    shutil.rmtree(folder, ignore_errors=True)          # everything is read: the session's scratch goes
    return out


def _photo_window_gone(app):
    """True once the stand's process has ended on its own within a moment (a click on its EXIT plate)."""
    try:
        app.proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
        return False
    return app.proc.returncode == 0


def photo_reference(variant, style, picture=None, pressed=False):
    """The ORIGINAL's window with frame style `style`: its WM_PAINT run by the emulator - the back
    buffer white, the four strips of the frame over it - the strips applied to the exported bitmaps,
    and the EXIT plate's face (pressed or shown) on top.  `picture` = (w, h): a picture of that size
    is in the plan, and its blit is returned too (its pixels are the remake's business: the originals
    read BMP files only).
    -> (w, h, rows of (b, g, r, a), the picture's blit or None)."""
    oracle = photo_oracle(variant)
    plan = [b for b in oracle.paint(style, picture) if b.bmp is not None]
    w, h = oracle.size()
    frame = [[(255, 255, 255)] * w for _ in range(h)]    # the original filled its back buffer white
    module = "photostand%d" % variant
    the_picture = None
    for b in plan:
        if b.bmp == oracle.PICTURE:
            the_picture = b
            continue
        blit_into(frame, module, (b.x, b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop))
    px, py, pw, ph, _row = oracle.table()[style]        # the plate's window: its face is drawn in its own coordinates
    for b in oracle.draw_item(style, pressed):
        blit_into(frame, module, (px + b.x, py + b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop))
    w, h, rows = frame_rows(frame)
    return w, h, rows, the_picture


def photo_test_pictures():
    """The pictures the photo stand cases show, made once (tests/pictures.py) into tests/out/shots/photo/pictures
    and returned as [dict]: name, natural = (w, h) of the file, shown = (w, h) as seen (EXIF's turn taken
    into account), kind, and what the stand must show in the picture's place:
      "exact": pixel(x, y) -> (r, g, b), every pixel (lossless, at its own size);
      "blocks": a grid of solid 8-pixel blocks, judged at their centres (lossy, or shrunk) - tolerance;
      "alpha": transparent pixels white, opaque ones as they are."""
    global _photo_pictures
    if _photo_pictures is not None:
        return _photo_pictures
    tests_path()
    import pictures
    PHOTO_PICTURES.mkdir(parents=True, exist_ok=True)
    out = []

    def write(name, data, natural, kind, **what):
        (PHOTO_PICTURES / name).write_bytes(data)
        out.append(dict(name=name, natural=natural, shown=what.pop("shown", natural), kind=kind, **what))

    for w, h in ((1, 1), (37, 23), (100, 100), (333, 111), (434, 334), (260, 200), (260, 100), (100, 200)):
        write("ramp_%dx%d.bmp" % (w, h), pictures.bmp_bytes(w, h, lambda x, y: pictures.ramp(x, y, w, h)), (w, h),
              "exact", pixel=lambda x, y, w=w, h=h: pictures.ramp(x, y, w, h))
    write("ramp_200x150.png", pictures.png_bytes(200, 150, lambda x, y: pictures.ramp(x, y, 200, 150)), (200, 150),
          "exact", pixel=lambda x, y: pictures.ramp(x, y, 200, 150))
    # red with an alpha byte of 0: shown opaque red, as GDI always showed such a file
    write("alpha_byte.bmp", pictures.bmp_bytes(40, 30, lambda x, y: (200, 30, 30, 0), alpha="byte"), (40, 30),
          "exact", pixel=lambda x, y: (200, 30, 30))
    # a grid larger than either opening: the stand shrinks it to fit
    big = [[pictures.QUADRANTS[y % 2][x % 3] for x in range(64)] for y in range(48)]
    write("big.bmp", pictures.bmp_bytes(512, 384, pictures.of_blocks(big)), (512, 384), "blocks", grid=big, tolerance=0)
    write("big.jpg", pictures.jpeg_bytes(big), (512, 384), "blocks", grid=big, tolerance=6)
    wide = [[pictures.QUADRANTS[y % 2][x % 3] for x in range(200)] for y in range(15)]
    write("wide.png", pictures.png_bytes(1600, 120, pictures.of_blocks(wide)), (1600, 120), "blocks", grid=wide,
          tolerance=6)                      # shrunk nearly four times over: block centres are no longer quite pure
    # the same grid, stored with each of EXIF's eight orientations
    for orientation in range(1, 9):
        grid = pictures.shown(pictures.QUADRANTS, orientation)
        write("turn%d.jpg" % orientation, pictures.jpeg_bytes(pictures.QUADRANTS, orientation),
              (24, 16), "blocks", shown=(len(grid[0]) * 8, len(grid) * 8), grid=grid, tolerance=6)
    (PHOTO_PICTURES / "alpha.png").write_bytes(pictures.png_bytes(32, 32, pictures.alpha_picture))
    (PHOTO_PICTURES / "notpicture.txt").write_bytes(b"this is not a picture\n")
    out.append(dict(name="alpha.png", natural=(32, 32), shown=(32, 32), kind="alpha"))
    _photo_pictures = out
    return out


def photo_picture(name):
    return next(p for p in photo_test_pictures() if p["name"] == name)


def photo_compare(variant, style, frame, state, pic, what, pressed=False):
    """The app's frame against the ORIGINAL's for frame style `style` - white, the strips, the plate -
    with the picture where the app says it put it: at the original's own place while it fits the
    opening, otherwise shrunk into it with its proportions kept.  Outside the picture every pixel must
    be the original's; inside, what the picture's kind asks.  -> differing pixels (1, and a line, when
    the app logged no state, or not the picture asked for)."""
    if state is None:
        print("MISMATCH %s: the app logged no state" % what)
        return 1
    w, h, rows, original = photo_reference(variant, style, (state["w"], state["h"]), pressed)
    px, py, pw, ph = state["x"], state["y"], state["w"], state["h"]
    ox, oy, ow, oh = photo_opening(variant)
    sw, sh = pic["natural"]
    fits = sw <= ow and sh <= oh
    if fits:                                         # as the original placed it, at the size it is seen
        placed = (pw, ph) == pic["shown"] and (px, py, pw, ph) == (original.x, original.y, original.w, original.h)
    else:                                            # shrunk into the opening, no larger than it was, its proportions kept within a pixel
        placed = (ox <= px and py >= oy and px + pw <= ox + ow and py + ph <= oy + oh and 0 < pw <= sw and 0 < ph <= sh
                  and abs(pw * sh - ph * sw) < sw and (pw < sw or ph < sh))
    if state["picture"] != 1 or state["style"] != style or not placed \
            or not state["file"].replace("/", "\\").endswith(pic["name"]):
        print("MISMATCH %s: the app says style=%d picture=%d %dx%d at %d,%d file=%r; wanted style %d, %s (%dx%d as "
              "seen%s)" % (what, state["style"], state["picture"], pw, ph, px, py, state["file"], style, pic["name"],
                           pic["shown"][0], pic["shown"][1], "" if fits else ", shrunk into %dx%d" % (ow, oh)))
        return 1
    got, ref = frame.bgra(), b"".join(bytes(p) for row in rows for p in row)

    def differing(a, b):                             # pixels that differ in two equal stretches of raw BGRA
        return sum(1 for i in range(0, len(a), 4) if a[i:i + 4] != b[i:i + 4])
    bad = 0
    for y in range(h):
        r0 = y * w * 4
        spans = [(0, w)] if not py <= y < py + ph else [(0, px), (px + pw, w)]
        for x0, x1 in spans:
            a, b = got[r0 + x0 * 4:r0 + x1 * 4], ref[r0 + x0 * 4:r0 + x1 * 4]
            if a != b:
                bad += differing(a, b)
    # the picture itself, where the app says it is
    kind, tol = pic["kind"], pic.get("tolerance", 0)
    inside = 0
    if kind == "alpha":                               # (b, g, r): the transparent half on white, the opaque pixels as they are
        def seen(x, y):
            return (255, 0, 0) if x >= 16 else ((0, 255, 0) if (x, y) == (8, 16) else (255, 255, 255))
        for y in range(ph):
            for x in range(pw):
                p = got[((py + y) * w + px + x) * 4:((py + y) * w + px + x) * 4 + 4]
                if p[:3] != bytes(seen(x, y)):
                    inside += 1
    elif kind == "exact":                             # every pixel of a lossless picture at its own size
        for y in range(ph):
            row = got[(py + y) * w * 4 + px * 4:(py + y) * w * 4 + (px + pw) * 4]
            for x in range(pw):
                if row[x * 4:x * 4 + 4] != bytes(reversed(pic["pixel"](x, y))) + b"\xff":
                    inside += 1
    elif min(pw / len(pic["grid"][0]), ph / len(pic["grid"])) >= 4:
        # blocks: the centre of every one, at the size shown (still whole pixels of one colour)
        cols, lines = len(pic["grid"][0]), len(pic["grid"])
        for by in range(lines):
            for bx in range(cols):
                x, y = px + int(round((bx * 8 + 4) * pw / (cols * 8))), py + int(round((by * 8 + 4) * ph / (lines * 8)))
                p = got[(y * w + x) * 4:(y * w + x) * 4 + 4]
                if p[3] != 255 or any(abs(p[i] - want) > tol for i, want in enumerate(reversed(pic["grid"][by][bx]))):
                    inside += 1
    else:
        # blocks shrunk so far that one is under four pixels wide: what must survive is the picture's
        # coarse look - the mean colour of each of sixteen tiles, against the mean of what the file has there
        grid, cols, lines, tiles = pic["grid"], len(pic["grid"][0]), len(pic["grid"]), 4
        for ty in range(tiles):
            for tx in range(tiles):
                x0, x1, y0, y1 = px + tx * pw // tiles, px + (tx + 1) * pw // tiles, py + ty * ph // tiles, py + (ty + 1) * ph // tiles
                mine = [0, 0, 0]
                for y in range(y0, y1):
                    for x in range(x0, x1):
                        p = got[(y * w + x) * 4:(y * w + x) * 4 + 3]
                        for i in range(3):
                            mine[i] += p[i]
                n = (x1 - x0) * (y1 - y0)
                source = [0, 0, 0]                   # (b, g, r), of 1600 points of the tile
                for j in range(40):
                    for i in range(40):
                        r, g, b = grid[int((ty + (j + 0.5) / 40) * lines / tiles)][int((tx + (i + 0.5) / 40) * cols / tiles)]
                        source[0] += b
                        source[1] += g
                        source[2] += r
                if any(abs(mine[k] / n - source[k] / 1600.0) > tol + 4 for k in range(3)):
                    inside += 1
    if bad or inside:
        print("MISMATCH %s: %d pixels outside the picture differ from the original's frame, %d picture samples are "
              "not the picture's" % (what, bad, inside))
    return bad + inside


def photo_opening(variant):
    """(x, y, w, h) of what the frame leaves visible, read from the original's own paint plan."""
    plan = photo_oracle(variant).paint(0)
    left, right, top, bottom = plan[0:4]         # (no picture in this plan: the four strips come first)
    return left.w, top.h, right.x - left.w, bottom.y - top.h


def photo_plate(variant, style):
    """(x, y, w, h) of the EXIT plate of frame style `style`, in logical pixels."""
    x, y, w, h, _row = photo_oracle(variant).table()[style]
    return x, y, w, h


def photo_menu_items(log):
    """[(type, id, state, text)] of the popup menu the app logged with --show menu, separators included."""
    items = []
    if log.exists():
        for line in log.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            m = re.search(r"type=(0x[0-9a-fA-F]+) id=(\d+) state=(0x[0-9a-fA-F]+) text=\"(.*)\"", line)
            if m:
                items.append((int(m.group(1), 16), int(m.group(2)), int(m.group(3), 16), m.group(4)))
    return items


@register("photo_exact")
def case_photo_exact(_):
    """The photo stands against the originals.

    1. Every frame style of both stands with no picture - the EXIT plate shown, held, let go off the
       plate (which is no click): against the original's paint plan, pixel for pixel.
    2. Pictures that fit the opening, BMP and PNG, at their own size, as the originals placed one:
       every pixel against the original's frame, the picture's own pixels inside it.
    3. What the originals could not show - a picture too large, shrunk into the opening; JPEG; JPEG
       turned by each of EXIF's eight orientations; a transparent PNG: everything around the picture
       is still the original's frame, and the picture is what its file says.
    4. A file that is no picture: white, as the originals had it, its path kept.
    5. The frame changed from the menu, with its choice saved; the frame last chosen read back at
       start; EXIT closing the stand.
    Needs the originals + unicorn.  Returns the number of mismatches (0 = pass)."""
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print("SKIP photo_exact: unicorn not available")
        return 0
    if not (ROOT / "extracted" / "YUKIKAZE" / "PHOTOSTAND" / "PHOTOSTAND1.EXE").exists():
        print("SKIP photo_exact: originals not available")
        return 0
    bad = frames = 0
    pics = photo_test_pictures()
    for variant in (1, 2):
        ow, oh = photo_opening(variant)[2:]
        for style in range(3):
            # 1. no picture: shown, held, let go off the plate
            x, y, w, h = photo_plate(variant, style)
            shots = photo_session(variant, [("down", x + w / 2.0, y + h / 2.0), ("move", 2, 2), ("up", 2, 2)],
                                  style=None if style == 0 else style)
            assert len(shots) == 4
            for i, (frame, state) in enumerate(shots):
                frames += 1
                rw, rh, rows, _picture = photo_reference(variant, style, pressed=i == 1)
                what = "photostand%d style %d, no picture, step %d" % (variant, style, i)
                bad += compare_frame(frame, rw, rh, rows, what)
                if state is None or state["picture"] != 0 or state["style"] != style or state["plate"] != (1 if i == 1 else 0):
                    print("MISMATCH %s: the app says %s" % (what, state))
                    bad += 1
            # 2. and 3.
            for pic in pics:
                fits = pic["natural"][0] <= ow and pic["natural"][1] <= oh
                if (pic["kind"] != "exact" and style != 1) or (pic["kind"] == "exact" and not fits):
                    continue        # what the originals could not show: one frame style is enough; too large for this opening: the shrunk ones stand for it
                shot = photo_session(variant, picture=PHOTO_PICTURES / pic["name"],
                                     style=None if style == 0 else style)[0]
                frames += 1
                bad += photo_compare(variant, style, shot[0], shot[1], pic,
                                     "photostand%d style %d with %s" % (variant, style, pic["name"]))
        # 4. a file that is no picture: white, and its path kept
        shot = photo_session(variant, picture=PHOTO_PICTURES / "notpicture.txt")[0]
        rw, rh, rows, _picture = photo_reference(variant, 0)
        bad += compare_frame(shot[0], rw, rh, rows, "photostand%d with a file that is no picture" % variant)
        frames += 1
        if shot[1] is None or shot[1]["picture"] != 0 or not shot[1]["file"].endswith("notpicture.txt"):
            print("MISMATCH photostand%d: a file that is no picture leaves the app saying %s" % (variant, shot[1]))
            bad += 1
        # 5. the frame changed from the menu, the choice saved with the picture's path
        pic = photo_picture("ramp_100x100.bmp")
        saved = []
        shots = photo_session(variant, [("cmd", 40003), ("cmd", 40004), ("cmd", 40002)],
                              picture=PHOTO_PICTURES / pic["name"], ini=saved)
        assert len(shots) == 4 and len(saved) == 1
        for style, (frame, state) in zip((1, 2, 0), shots[1:]):
            frames += 1
            bad += photo_compare(variant, style, frame, state, pic,
                                 "photostand%d after the menu's frame %d" % (variant, style + 1))
        if not re.search(r"\[photostand%d\][^\[]*?type=0[^\[]*?file=.*ramp_100x100\.bmp" % variant, saved[0], re.S):
            print("MISMATCH photostand%d: the settings after choosing frame 1 are %r" % (variant, saved[0]))
            bad += 1
        # the frame chosen last is the one the stand starts with; EXIT closes it
        pic = photo_picture("ramp_37x23.bmp")
        x, y, w, h = photo_plate(variant, 2)
        shots = photo_session(variant, [("click", x + w / 2.0, y + h / 2.0)], picture=PHOTO_PICTURES / pic["name"],
                              style=2)
        assert len(shots) == 2 and shots[1] == (None, None), "EXIT did not close the stand: %r" % (shots[-1],)
        frames += 1
        bad += photo_compare(variant, 2, shots[0][0], shots[0][1], pic,
                             "photostand%d: frame 3, chosen last, read back at the next start" % variant)
    print("photo_exact: %d frames checked, %d mismatch(es)" % (frames, bad))
    return bad


PHOTO_FILL = {1: "ramp_434x334.bmp", 2: "ramp_260x200.bmp"}      # fills the opening of that stand


@register("photo_shots")
def case_photo_shots(_):
    """The photo stands as the system shows them, magnified x2: a picture filling the opening at scales
    1 / 1.5 / 2; the EXIT plate held; no picture; a large JPEG shrunk into the opening; a JPEG turned by
    its EXIF note (6: on its side); a transparent PNG.  Also: the frame is the same in ja, zh and en,
    and the tray menu's items - the originals' in Japanese - with the stand's own frame marked."""
    bad = 0
    photo_test_pictures()
    for variant in (1, 2):
        w, h = photo_oracle(variant).size()
        first = None
        for lang in ("ja", "zh", "en"):
            shot = photo_session(variant, picture=PHOTO_PICTURES / PHOTO_FILL[variant], lang=lang)[0][0]
            if first is None:
                first = shot.bgra()
            elif shot.bgra() != first:
                print("MISMATCH photostand%d: the %s frame differs from the Japanese one" % (variant, lang))
                bad += 1
        for scale in ("1", "1.5", "2"):
            f = float(scale)
            frame = photo_session(variant, picture=PHOTO_PICTURES / PHOTO_FILL[variant], scale=scale)[0][0]
            assert (frame.w, frame.h) == (int(w * f + 0.5), int(h * f + 0.5)), (frame.w, frame.h, w * f, h * f)   # (sizes are rounded)
            big = zoom(frame, 0, 0, frame.w, frame.h, 2)
            save_png(OUT / ("photo%d_scale%s.png" % (variant, scale.replace(".", "_"))), big)
            print("wrote photo%d_scale%s.png (%dx%d, x2)" % (variant, scale, big.w, big.h))
        x, y, pw, ph = photo_plate(variant, 0)
        views = [("held", photo_session(variant, [("down", x + pw / 2.0, y + ph / 2.0)])[1][0]),
                 ("empty", photo_session(variant)[0][0])]
        for name in ("big.jpg", "turn6.jpg", "alpha.png", "wide.png"):
            views.append((name.split(".")[0], photo_session(variant, picture=PHOTO_PICTURES / name)[0][0]))
        for name, frame in views:
            save_png(OUT / ("photo%d_%s.png" % (variant, name)), zoom(frame, 0, 0, frame.w, frame.h, 2))
        # the EXIT plate of every frame style, shown and held, magnified x6 (the two faces differ by little)
        crops = []
        for style in range(3):
            x, y, pw, ph = photo_plate(variant, style)
            start = {"style": None if style == 0 else style}
            shown = photo_session(variant, **start)[0][0]
            held = photo_session(variant, [("down", x + pw / 2.0, y + ph / 2.0)], **start)[1][0]
            for name, frame in (("shown", shown), ("held", held)):
                crops.append(("frame %d: EXIT %s" % (style + 1, name), zoom(frame, x - 8, y - 8, pw + 16, ph + 16, 6)))
        sheet(crops, OUT / ("photo%d_plate.png" % variant), columns=2,
              cell=(max(c.w for _l, c in crops) + 16, max(c.h for _l, c in crops) + 30),
              title="photostand%d: the EXIT plate of each frame, shown and held, x6" % variant)
    # the tray menus: the originals' items, the stand's own frame marked, in the three languages
    for variant in (1, 2):
        for lang in ("ja", "zh", "en"):
            for style in (0, 2):
                name = "photo/menu%d_%s_frame%d" % (variant, lang, style + 1)
                (OUT / name / "settings").mkdir(parents=True, exist_ok=True)
                assert kernel32.WritePrivateProfileStringW("photostand%d" % variant, "type", str(style),
                                                           str(OUT / name / "settings" / "yukikaze.ini"))
                run_case(name, ["--accessory", "photostand%d" % variant, "--pos", "100,100", "--settings-dir",
                                "settings", "--lang", lang, "--show", "picture=" + str(PHOTO_PICTURES / PHOTO_FILL[variant])],
                         menu=True, settle=0.3)
                items = photo_menu_items(OUT / name / "settings" / ("log-photostand%d.txt" % variant))
                save_png(OUT / name / "menu.png", text_surface(
                    ["%-5s id=%-5d %s %s" % ("radio" if ty == 0x0200 else ("bar" if ty == 0x0800 else "item"), i,
                                             "(o)" if s & 8 else "   ", t) for ty, i, s, t in items], width=480))
                texts = PHOTO_TEXTS[lang]
                want = [(0x0000, 40001, 0, texts[0]), (0x0200, 40002, 0x8 if style == 0 else 0, texts[1]),
                        (0x0200, 40003, 0x8 if style == 1 else 0, texts[2]), (0x0200, 40004, 0x8 if style == 2 else 0, texts[3]),
                        (0x0800, 0, 3, "-"), (0x0000, 40005, 0, texts[4])]   # (a separator: the system reports it disabled, 3)
                if items != want:
                    print("MISMATCH photostand%d menu (%s, frame %d): got %s" % (variant, lang, style + 1, items))
                    bad += 1
        print("photostand%d menu (ja): %s" % (variant, [t for _ty, _i, _s, t in photo_menu_items(
            OUT / ("photo/menu%d_ja_frame1" % variant) / "settings" / ("log-photostand%d.txt" % variant))]))
    return bad


# ------------------------------------------------------------------ mascot
GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST, WS_EX_LAYERED, WS_EX_NOACTIVATE = -20, 0x80, 0x8, 0x80000, 0x08000000
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
MASCOT_FRAME_FILE = ROOT / "tests" / "golden" / "mascot_frames.txt"
MASCOT_TICK_FILE = ROOT / "tests" / "golden" / "mascot_ticks.txt"
MASCOT_TICK_FIELDS = ("x", "y", "dir", "bank", "angle", "state", "count", "patience", "mode", "side", "tx", "ty", "dx", "dy",
                      "case", "moves", "region", "frame", "rand")
MASCOT_TEXTS = {                    # the tray menu, top to bottom and submenus included
    "ja": ["機体選択", "スーパーシルフ", "メイヴ", "動作パターン", "マウス", "ウインドウ", "終了"],     # the original's, verbatim
    "zh": ["机体选择", "超级西尔芙", "梅芙", "动作模式", "鼠标", "窗口", "退出"],
    "en": ["Airframe", "Super Sylph", "Mave", "Behaviour", "Mouse", "Window", "Exit"],
}
_mascot_held, _mascot_flight = {}, None


def muldiv(n, nr, dr):
    """Windows' MulDiv: n * nr / dr, rounded to the nearest, halfway away from zero (measured: -1 at 3/2
    is placed at -2)."""
    product = n * nr
    return (-1 if product < 0 else 1) * ((abs(product) + dr // 2) // dr)


def mascot_frame_table():
    """{(airframe, slot): (bitmap id, [(x0, y0, x1, y1), ...])}: what the original loads and shows per slot,
    and the window region it cut for it (F and R lines of mascot_frames.txt)."""
    table = {}
    for line in MASCOT_FRAME_FILE.read_text(encoding="ascii").splitlines():
        if line.startswith("F "):
            _f, kind, slot, bmp = line.split()
            table[(int(kind), int(slot))] = (int(bmp), [])
        elif line.startswith("R "):
            _r, kind, slot, _n, rects = line.split(" ", 4)
            table[(int(kind), int(slot))][1].extend(tuple(int(v) for v in r.split(",")) for r in rects.split())
    return table


def mascot_log_states(path):
    """What the mascot logged, in order: ("flight", name) | ("command", id, region, frame) |
    ("tick", {field: int}, (left, top, right, bottom)) | ("done", ticks)."""
    out = []
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            at = line.find("mascot: ")
            if at < 0:
                continue
            body = line[at + 8:]
            if body.startswith("script done"):
                out.append(("done", int(body.split(":")[1].split()[0])))       # "script done: 900 ticks" (of the last flight)
            elif body.startswith("flight="):
                out.append(("flight", body[7:]))
            elif body.startswith("command="):
                command, region, frame = (p.split("=")[1] for p in body.split())
                out.append(("command", int(command), -1 if region == "-" else int(region), int(frame)))
            elif body.startswith("tick="):
                fields = dict(p.split("=") for p in body.split())
                rect = tuple(int(v) for v in fields.pop("win").split(","))
                out.append(("tick", dict((k, int(v, 16) if k in ("angle", "rand") else int(v)) for k, v in fields.items()),
                            rect))
    return out


def mascot_menu_items(log):
    """[(path, type, id, state, text)] of the menu the app logged with --show menu: path = "0.1" for the
    second item of the first submenu."""
    items = []
    if log.exists():
        for line in log.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            m = re.search(r'menu item ([0-9.]*): type=(0x[0-9a-fA-F]+) id=(-?\d+) state=(0x[0-9a-fA-F]+) text="(.*)"',
                          line)
            if m:
                items.append((m.group(1), int(m.group(2), 16), int(m.group(3)), int(m.group(4), 16), m.group(5)))
    return items


class MascotRun:
    """One mascot on its private desktop, started as `show` has it (None: as a user runs it), its [mascot]
    settings as `ini` says.  With the block over the process is ended and its scratch folder with it."""

    def __init__(self, show=None, scale="1", lang="ja", ini=None, dump=True):
        self.folder = OUT / "mascot" / ("session_%d" % (time.time_ns() & 0x7FFFFFFF))
        (self.folder / "settings").mkdir(parents=True, exist_ok=True)
        self.ini = self.folder / "settings" / "yukikaze.ini"
        for key, value in (ini or {}).items():
            assert kernel32.WritePrivateProfileStringW("mascot", key, str(value), str(self.ini))
        self.log = self.folder / "settings" / "log-mascot.txt"
        self.dump = self.folder / "frame.ykd"
        args = ["--accessory", "mascot", "--scale", str(scale), "--settings-dir", "settings", "--lang", lang]
        args += ["--show", show] if show else []
        args += ["--dump", str(self.dump)] if dump else []
        self.app = App(args, cwd=self.folder)
        try:
            self.hwnd = self.app.wait_windows(1)[0]
        except Exception:
            self.close()
            raise

    def rect(self):
        rc = RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(rc))
        return rc.left, rc.top, rc.right, rc.bottom

    def command(self, menu_id):
        user32.PostMessageW(self.hwnd, WM_COMMAND, menu_id, 0)

    def wait_log(self, text, timeout=10.0):
        """Waits for a line of the log holding `text`; -> the whole log, as mascot_log_states() reads it."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.log.exists() and any(text in line for line in self.log.read_text(encoding="utf-8-sig", errors="replace").splitlines()):
                return mascot_log_states(self.log)
            if self.app.proc.poll() is not None:
                break
            time.sleep(0.1)
        raise RuntimeError("the mascot's log never said %r" % text)

    def finish(self, timeout=10.0):
        """Waits for the mascot to end on its own (the menu's EXIT); -> its exit code, or None."""
        try:
            self.app.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        return self.app.proc.returncode

    def close(self):
        self.app.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


def mascot_hit_test(hwnd, rect, w, h):
    """[[bool]]: which pixels of the window take clicks (WM_NCHITTEST answers HTCLIENT), in window pixels."""
    result = ctypes.c_size_t()
    rows = []
    for y in range(h):
        row = bytearray(w)
        for x in range(w):
            packed = (((rect[1] + y) & 0xFFFF) << 16) | ((rect[0] + x) & 0xFFFF)      # screen coordinates
            user32.SendMessageTimeoutW(hwnd, 0x0084, 0, packed, 2, 1000, ctypes.byref(result))
            row[x] = 1 if result.value == 1 else 0                                        # HTCLIENT
        rows.append(bytes(row))
    return rows


def mascot_hold(airframe, slot, scale="1"):
    """The app showing one frame at rest ("--show frame=<airframe>:<slot>"): -> (frame, which of its pixels
    take clicks, the window's extended style).  Asked for once per frame."""
    if (airframe, slot, scale) in _mascot_held:
        return _mascot_held[(airframe, slot, scale)]
    with MascotRun(show="frame=%d:%d" % (airframe, slot), scale=scale) as run:
        time.sleep(0.15)
        frame = wait_dump(run.dump)
        hits = mascot_hit_test(run.hwnd, run.rect(), frame.w, frame.h)
        style = user32.GetWindowLongW(run.hwnd, GWL_EXSTYLE)
    _mascot_held[(airframe, slot, scale)] = (frame, hits, style)
    return _mascot_held[(airframe, slot, scale)]


def mascot_recorded(scale="1"):
    """The recorded flights (tests/golden/mascot_ticks.txt) flown by the app ("--show script=<file>"), as it
    logged them: mascot_log_states() of the run.  Asked for once per scale."""
    key = "flight_%s" % scale
    if key not in _mascot_held:
        with MascotRun(show="script=" + str(MASCOT_TICK_FILE), scale=scale, dump=False) as run:
            _mascot_held[key] = run.wait_log("script done", timeout=300)
    return _mascot_held[key]


def mascot_shown(bmp):
    """What the remake shows of one of the mascot's frames: the key colour transparent, and every pixel
    close to it gone too - the key colour left in the art, noise the original showed (48 across its 48
    frames, mostly among the exhaust); the exhaust particles themselves stay.
    -> (w, h, rows of (b, g, r, a), specks dropped)."""
    plate = exported_bmp("mascot", bmp)
    key = plate[0][0]
    h, w = len(plate), len(plate[0])
    shown = [[None if max(abs(c[0] - key[0]), abs(c[1] - key[1]), abs(c[2] - key[2])) <= 64 else c
              for c in row] for row in plate]
    dropped = sum(1 for row in plate for c in row if c != key) - sum(1 for row in shown for c in row if c is not None)
    return w, h, [[(c[2], c[1], c[0], 255) if c else (0, 0, 0, 0) for c in row] for row in shown], dropped


def mascot_plane(bmp):
    """One of the original's frames as a surface with its key colour transparent, to draw where the
    mascot flew."""
    surf = Surface(119, 117, 0)
    surf.load(bytes(bytearray(part for row in mascot_shown(bmp)[2] for c in row for part in c)))
    return surf


def shrink(src, factor):
    """A copy shrunk by an integer factor (HALFTONE)."""
    dst = Surface(max(1, src.w // factor), max(1, src.h // factor), 0x00E8E8E8)
    gdi32.SetStretchBltMode(dst.dc, 3)
    gdi32.StretchBlt(dst.dc, 0, 0, dst.w, dst.h, src.dc, 0, 0, dst.w * factor, dst.h * factor, 0x00CC0020)
    return dst


def mascot_trail(states, name, screen, every=3):
    """A picture of one recorded flight as the app flew it: the plane's frame where the app put its
    window at every `every`-th tick, over a canvas the size of the flight's screen, shrunk to fit."""
    width, height = screen
    factor = max(1, -(-width // 960))                # (ceil): a 7680-wide playfield becomes a quarter
    canvas = Surface(width, height, 0x00E8E8E8)
    planes, count = {}, 0
    current = None
    for state in states:
        if state[0] == "flight":
            current = state[1]
        elif state[0] == "tick" and current == name:
            fields = state[1]
            if count % every == 0 and -200 <= fields["x"] <= width + 100 and -150 <= fields["y"] <= height + 50:
                if fields["frame"] not in planes:
                    planes[fields["frame"]] = mascot_plane(fields["frame"])
                blend(canvas, fields["x"], fields["y"], 119, 117, planes[fields["frame"]])
            count += 1
    return canvas if factor == 1 else shrink(canvas, factor)


def mascot_want(line):
    """One line of a recorded flight as the app should account for it: ("flight", name) | ("command", id,
    region) | ("tick", {field: int}) - the spelling of mascot_log_states(), to compare straight across."""
    body = line[2:]
    if line[0] == "C":
        return ("flight", body.split()[0])
    if line[0] == "K":
        command, region = body.split()
        return ("command", int(command), -1 if region == "-" else int(region))
    values = body.split("=", 1)[1].split()
    fields = dict((k, int(v, 16) if k in ("angle", "rand") else (-1 if v == "-" else int(v)))
                  for k, v in zip(MASCOT_TICK_FIELDS, values))         # (region "-" = the window kept its shape)
    return ("tick", fields, fields["x"], fields["y"])


@register("mascot_exact")
def case_mascot_exact(_):
    """The mascot against the original MASCOT.EXE.

    1. Every frame of both airframes (24 slots each): the app's composed frame against the original's
       bitmap with its colour key transparent, pixel for pixel (less the pixels close to the key colour,
       JPEG noise the original showed: 48 in all, counted here); and the shape of its window - which
       pixels take clicks - against the region the original cut for that frame, likewise.
    2. The twelve recorded flights: flown by the app ("--show script=<file>"), tick for tick every
       value of the flight as the original's, and its window exactly where the flight is (at 100 % and
       at 150 %).
    3. The frames at 150 % and 200 %: the right size, and no pixel with more colour than alpha.
    4. What [mascot] says is what it starts with (airframe and behaviour); the menu's marks follow;
       the menu changes both and EXIT closes it with the choice saved.
    Returns the number of mismatches (0 = pass)."""
    bad = frames = dropped = 0
    table = mascot_frame_table()
    origin = (user32.GetSystemMetrics(SM_XVIRTUALSCREEN), user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
    # 1. every frame, and the shape of its window
    for airframe in range(2):
        for slot in range(24):
            bmp, rects = table[(airframe, slot)]
            frame, hits, style = mascot_hold(airframe, slot)
            frames += 1
            rw, rh, rows, noise = mascot_shown(bmp)
            dropped += noise
            what = "mascot airframe %d slot %d (BMP %d)" % (airframe, slot, bmp)
            bad += compare_frame(frame, rw, rh, rows, what)
            want = [[0] * rw for _ in range(rh)]
            for x0, y0, x1, y1 in rects:
                for y in range(y0, y1):
                    for x in range(x0, x1):
                        want[y][x] = 1
            keyed = frame_rows(keyed_frame("mascot", bmp))[2]
            if want != [[1 if c[3] else 0 for c in row] for row in keyed]:
                print("MISMATCH %s: the original's region is not its non-key pixels" % what)
                bad += 1
            shape = [bytes(1 if c[3] else 0 for c in row) for row in rows]
            if shape != hits:
                off = sum(1 for y in range(rh) for x in range(rw) if shape[y][x] != hits[y][x])
                print("MISMATCH %s: %d of %d pixels take clicks other than where the original's window region "
                      "had them (less its noise)" % (what, off, rw * rh))
                bad += 1
            missing = (WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_LAYERED | WS_EX_NOACTIVATE) & ~style
            if missing:
                print("MISMATCH %s: window style 0x%08x lacks 0x%08x" % (what, style, missing))
                bad += 1
    # 2. the recorded flights
    want = [mascot_want(line) for line in MASCOT_TICK_FILE.read_text(encoding="ascii").splitlines()
            if line and line[0] in "CKMW"]
    for scale, num, den in (("1", 1, 1), ("1.5", 3, 2)):
        got = [s for s in mascot_recorded(scale) if s[0] != "done"]
        if len(got) != len(want):
            print("MISMATCH mascot script (scale %s): %d states for %d lines of the flight" % (scale, len(got), len(want)))
            bad += 1
        shown = 0
        for line, state in zip(want, got):
            if line[0] != "tick":
                ok = state[:len(line)] == line
            else:                               # every value of the flight, and its window where the flight is
                ok = state[0] == "tick" and all(state[1].get(k) == v for k, v in line[1].items())
                place = (origin[0] + muldiv(line[2], num, den), origin[1] + muldiv(line[3], num, den))
                ok = ok and state[2] == place + (place[0] + muldiv(119, num, den), place[1] + muldiv(117, num, den))
            if not ok:
                bad += 1
                if shown < 20:
                    print("MISMATCH mascot script (scale %s): want %r, the app says %r" % (scale, line, state))
                    shown += 1
    # 3. at other scales: the right size, and nothing half-transparent but what the key made so
    for scale, w, h in (("1.5", 179, 176), ("2", 238, 234)):
        for airframe, slot in ((0, 0), (0, 9), (1, 13), (1, 20)):
            frame, _hits, _style = mascot_hold(airframe, slot, scale)
            what = "mascot airframe %d slot %d at %s" % (airframe, slot, scale)
            if (frame.w, frame.h) != (w, h):
                print("MISMATCH %s: %dx%d" % (what, frame.w, frame.h))
                bad += 1
            raw = frame.bgra()
            over = sum(1 for i in range(w * h) if max(raw[i * 4:i * 4 + 3]) > raw[i * 4 + 3])
            if over:
                print("MISMATCH %s: %d pixels have more colour than alpha" % (what, over))
                bad += 1
    # 4. the settings, the menu's marks, EXIT
    for type_, action in ((0, 0), (1, 1)):
        with MascotRun(ini={"type": type_, "action": action}) as run:
            run.wait_log("airframe=%d behaviour=%d" % (type_, action), timeout=5)
    with MascotRun(ini={"type": 1, "action": 1}) as run:
        run.command(40006)
        run.wait_log("airframe=0", timeout=5)
        run.command(40003)                                  # window, which it is already: nothing changes
        time.sleep(0.3)
        run.command(40002)
        run.wait_log("behaviour=0", timeout=5)
        run.command(40005)                                  # no such entry: nothing happens
        time.sleep(0.3)
        run.command(40001)
        if run.finish() != 0:
            print("MISMATCH mascot: EXIT did not close it (exit code %r)" % run.app.proc.returncode)
            bad += 1
        saved = run.ini.read_text(encoding="utf-16")
        if not re.search(r"\[mascot\][^\[]*?type=0[^\[]*?action=0", saved, re.S):
            print("MISMATCH mascot: the settings after the menu are %r" % saved)
            bad += 1
    if dropped != 48:
        print("MISMATCH mascot: %d noise specks gone over the 48 frames, not 48" % dropped)
        bad += 1
    print("mascot_exact: %d frames checked (%d noise specks gone), %d mismatch(es)" % (frames, dropped, bad))
    return bad


@register("mascot_shots")
def case_mascot_shots(_):
    """The mascot as the system shows it.  Every frame of both airframes, magnified x3; four frames at
    150 % and 200 %, magnified; a flight as it ran live on the private desktop (33 ms ticks, mouse
    mode); four recorded flights drawn where the app put the window at every third tick; the tray menu
    in the three languages, with the airframe and the behaviour chosen marked."""
    bad = 0
    table = mascot_frame_table()
    names = ("Super Sylph", "Mave")
    for airframe in range(2):
        items = []
        for slot in range(24):
            frame = mascot_hold(airframe, slot)[0]
            items.append(("slot %d = BMP %d (dir %d, bank %d)" % (slot, table[(airframe, slot)][0], slot % 8, slot // 8),
                          zoom(frame, 0, 0, frame.w, frame.h, 3)))
        sheet(items, OUT / ("mascot/frames_%s.png" % ("sylph" if airframe == 0 else "mave")), columns=6, cell=(372, 392),
              title="%s: the 24 frames as the app composes them, x3 (slot = direction + 8 * bank)" % names[airframe])
    for scale, factor in (("1.5", 2), ("2", 1)):
        items = []
        for airframe, slot in ((0, 0), (0, 9), (0, 20), (1, 3), (1, 13), (1, 22)):
            frame = mascot_hold(airframe, slot, scale)[0]
            items.append(("%s, slot %d at %s" % (names[airframe], slot, scale), zoom(frame, 0, 0, frame.w, frame.h, factor)))
        cell = (max(s.w for _c, s in items) + 12, max(s.h for _c, s in items) + 34)
        sheet(items, OUT / ("mascot/scale_%s.png" % scale.replace(".", "_")), columns=3, cell=cell,
              title="at %s: what a higher-DPI monitor shows (the window is resampled whole)" % scale)
    # live: mouse mode, the real timer (the app writes its frame to the dump after every tick that moves it)
    shots, seen = [], None
    with MascotRun() as run:
        start = time.time()
        end = start + 1.6
        while time.time() < end and len(shots) < 8:
            try:
                surf = from_dump(run.dump)
            except (ValueError, OSError):
                surf = None
            if surf is not None and surf.serial != seen:
                seen = surf.serial
                rect = run.rect()
                shots.append(("%.2fs: window at %d,%d" % (time.time() - start, rect[0], rect[1]),
                              zoom(surf, 0, 0, surf.w, surf.h, 2)))
            time.sleep(0.12)
    if len(shots) < 6:
        print("MISMATCH mascot live: only %d moving ticks captured in 1.6 s" % len(shots))
        bad += 1
    sheet(shots, OUT / "mascot/live.png", columns=4, cell=(262, 282),
          title="as it ran on the private desktop: mouse mode, 33 ms ticks, one capture every 120 ms, x2")
    # recorded flights, drawn where the app put the window
    states = mascot_recorded()
    for name, screen in (("still", (1920, 1080)), ("jumps", (1920, 1080)), ("hover", (1920, 1080)),
                         ("windows", (1920, 1080)), ("long_haul", (7680, 4320))):
        save_png(OUT / ("mascot/trail_%s.png" % name), mascot_trail(states, name, screen))
    print("wrote mascot/frames_*.png, mascot/scale_*.png, mascot/live.png, mascot/trail_*.png")
    # the tray menu in three languages, the airframe and the behaviour chosen marked
    for lang in ("ja", "zh", "en"):
        for type_, action in ((0, 0), (1, 1)):
            name = "mascot/menu_%s_t%d_a%d" % (lang, type_, action)
            folder = OUT / name
            (folder / "settings").mkdir(parents=True, exist_ok=True)
            ini = folder / "settings" / "yukikaze.ini"
            assert kernel32.WritePrivateProfileStringW("mascot", "type", str(type_), str(ini))
            assert kernel32.WritePrivateProfileStringW("mascot", "action", str(action), str(ini))
            run_case(name, ["--accessory", "mascot", "--scale", "1", "--settings-dir", "settings", "--lang", lang],
                     menu=True, settle=0.2)
            items = mascot_menu_items(folder / "settings" / "log-mascot.txt")
            popups = set(p for p, _ty, _i, _s, _t in items if any(q.startswith(p + ".") for q, *_rest in items))
            lines = ["%s%-5s %-9s %s %s" % (
                "    " * path.count("."),
                "popup" if path in popups else ("radio" if ty == 0x0200 else ("bar" if ty == 0x0800 else "item")),
                "" if path in popups else "id=%-6d" % i, "(o)" if s & 8 else "   ", t)
                     for path, ty, i, s, t in items]
            save_png(folder / "menu.png", text_surface(lines, width=480))
            texts = MASCOT_TEXTS[lang]
            want = [("0", 0x0000, None, 0, texts[0]), ("0.0", 0x0200, 40006, 8 if type_ == 0 else 0, texts[1]),
                    ("0.1", 0x0200, 40007, 8 if type_ == 1 else 0, texts[2]), ("1", 0x0000, None, 0, texts[3]),
                    ("1.0", 0x0200, 40002, 8 if action == 0 else 0, texts[4]),
                    ("1.1", 0x0200, 40003, 8 if action == 1 else 0, texts[5]),
                    ("2", 0x0800, 0, 3, "-"), ("3", 0x0000, 40001, 0, texts[6])]     # (a separator: the system reports it disabled, 3)
            # (a popup's id is whatever handle the system gave its submenu: not compared)
            same = len(items) == len(want) and all(
                (p, ty, s, t) == (wp, wty, ws, wt) and (wid is None or i == wid)
                for (p, ty, i, s, t), (wp, wty, wid, ws, wt) in zip(items, want))
            if not same:
                print("MISMATCH mascot menu (%s, airframe %d, behaviour %d): got %s" % (lang, type_, action, items))
                bad += 1
    return bad


# ------------------------------------------------------------------ mail checker
MAIL_FRAME_FILE = ROOT / "tests" / "golden" / "mailcheck_frames.txt"
MAIL_FLIGHT_FILE = ROOT / "tests" / "golden" / "mailcheck_flights.txt"
MAIL_DIALOG_FILE = ROOT / "tests" / "golden" / "mailcheck_dialog.txt"
SM_CXSCREEN, SM_CYSCREEN = 0, 1                      # the primary screen, which the fly-by crosses
WM_TIMER, WM_KILLFOCUS, BM_GETCHECK, BM_SETCHECK, BN_CLICKED, CBN_SELCHANGE, CB_SETCURSEL, CB_GETCURSEL = (
    0x0113, 0x0008, 0x00F0, 0x00F1, 0, 1, 0x014E, 0x0147)
MAIL_TICK_FIELDS = ("x", "y", "count", "state", "frame", "speed", "angle", "shape")
MAIL_CTL = {"host": 1000, "account": 1001, "password": 1002, "interval": 1003, "sound": 1005, "protocol": 1007,
            "port": 1008, "port_default": 1009, "security": 1010, "test": 1011, "status": 1012, "always": 1013,
            "hint": 1014}                            # the settings dialog's control ids (mailcheck_settings.cpp)
MAIL_TEXTS = {                    # the tray menu, top to bottom and submenus included
    "ja": ["機体選択", "スーパーシルフ", "メイヴ", "環境設定", "2003 年版の設定を取り込む...", "終了"],   # the original's, less its dummy entry
    "zh": ["机体选择", "超级西尔芙", "梅芙", "环境设置", "导入 2003 版的设置...", "退出"],
    "en": ["Airframe", "Super Sylph", "Mave", "Settings", "Import settings from the 2003 version...", "Exit"],
}
_mail_held = {}


def mail_value(text):
    """A field of one of the checker's log lines: a number, "x,y" as a pair, or a word as itself."""
    if "," in text:
        return tuple(int(v) for v in text.split(","))
    return int(text) if text.lstrip("-").isdigit() else text


def mail_records(path):
    """What the mail checker logged, in order - one record a line of its own ("mailcheck: ..."), and its
    balloons: ("case", name, (w, h), airframe) | ("frames", [resource id, ...]) | ("found", {field}, None) |
    ("again",) | ("command", id, airframe) | ("tick", {field: int}, (left, top, right, bottom)) |
    ("end", x) | ("check", result, connection, detail) | ("balloon", icon, title, text) | ("other", kind, text).
    A "found" record's fields: region (-1 = the window was not cut anew), at, thread ("new" / "run"),
    sound (-1 = none), count."""
    out = []
    if path.exists():
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        if text and not text.endswith("\n"):         # a line still being written
            text = text[:text.rfind("\n")]
        for line in text.splitlines():
            at = line.find("mailcheck: ")
            if at >= 0:
                body = line[at + 11:]
                tokens = body.split()
                head = tokens[0].split("=")[0]        # "tick=0 x=...": the first token names the line
                if head in ("tick", "found", "frames", "command", "case"):
                    fields = dict((p.split("=", 1)[0], mail_value(p.split("=", 1)[1]))
                                  for p in tokens if len(p.split("=", 1)) == 2)
                    if head == "tick":
                        rect = fields.pop("win")
                        out.append(("tick", fields, rect))
                    elif head == "found":
                        out.append(("found", fields, None))
                    elif head == "frames":
                        out.append(("frames", [fields["frames"]] + [int(v) for v in tokens[1:]]))
                    elif head == "command":
                        out.append(("command", fields["command"], fields["airframe"]))
                    else:
                        out.append(("case", fields["case"], tuple(int(v) for v in fields["screen"].split("x")),
                                    fields["airframe"]))
                elif body.startswith("check result="):
                    m = re.match(r'check result=(-?\d+) connection="(.*)" detail="(.*)"', body)
                    out.append(("check", int(m.group(1)), m.group(2), m.group(3)))
                elif body.startswith("flight end"):
                    out.append(("end", int(body.split("=")[1])))
                elif body == "again":
                    out.append(("again",))
                else:
                    out.append(("other", head, body[len(head):].lstrip("=").strip()))
            elif "settings dialog" in line:
                out.append(("other", "dialog", line.split("settings dialog", 1)[1].lstrip(": ")))
            elif "balloon: " in line:
                m = re.search(r'balloon: icon=(\d+) title="(.*)" text="(.*)"', line)
                if m:                                # (the program writes a line break of the text as \n)
                    out.append(("balloon", int(m.group(1)), m.group(2), m.group(3).replace("\\n", "\n")))
    return out


def mail_frame_table():
    """{(airframe, slot): (bitmap id, [(x0, y0, x1, y1), ...])}: what the original loaded and showed per slot,
    and the window region it cut for it (F and R lines of mailcheck_frames.txt)."""
    table = {}
    for line in MAIL_FRAME_FILE.read_text(encoding="ascii").splitlines():
        if line.startswith("F "):
            _f, kind, slot, bmp = line.split()
            table[(int(kind), int(slot))] = (int(bmp), [])
        elif line.startswith("R "):
            _r, kind, slot, rects = line.split(" ", 3)
            table[(int(kind), int(slot))][1].extend(tuple(int(v) for v in r.split(",")) for r in rects.split())
    return table


def mail_shown(bmp):
    """What the remake shows of one of the mail checker's frames: the key colour transparent, every other
    pixel as it is - isolated specks included, which the original showed.
    -> (w, h, rows of (b, g, r, a), isolated specks kept)."""
    plate = exported_bmp("mailcheck", bmp)
    key = plate[0][0]
    h, w = len(plate), len(plate[0])
    on = [[c != key for c in row] for row in plate]
    specks = sum(1 for y in range(h) for x in range(w) if on[y][x] and sum(
        on[y + dy][x + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dx or dy) and 0 <= y + dy < h and 0 <= x + dx < w) <= 1)
    return w, h, [[(c[2], c[1], c[0], 255) if c != key else (0, 0, 0, 0) for c in row] for row in plate], specks


def mail_want(line):
    """One line of a recorded flight as the app should account for it - the spelling of mail_records(),
    to compare straight across."""
    kind, _, rest = line.partition(" ")
    if kind == "C":
        name, width, height, airframe = rest.split()
        return ("case", name, (int(width), int(height)), int(airframe))
    if kind == "F":
        return ("frames", [8000 + int(v) for v in rest.split()])           # IDR_MAILCHECK_BMP<id> = 8000 + id
    if kind == "A":
        region, place, thread, sound = rest.split()
        return ("found", {"region": -1 if region == "-" else int(region), "at": tuple(int(v) for v in place.split(",")),
                          "thread": thread, "sound": -1 if sound == "-" else int(sound)}, None)
    if kind == "R":
        return ("again",)
    if kind == "K":
        return ("command", int(rest), 1 if int(rest) == 40004 else 0)
    if kind == "E":
        return ("end",)
    values = rest.split("=", 1)[1].split()              # x y count state frame speed angle shape place
    return ("tick", dict(zip(MAIL_TICK_FIELDS, (int(v) for v in values[:8]))), tuple(int(v) for v in values[8].split(",")))


def ini_values(path, section):
    """{key: text} of one section of a UTF-16 INI file, as the app wrote it.  The app writes it through
    WritePrivateProfile, which keeps the file to itself for a moment: where a read is refused, another
    follows."""
    deadline = time.time() + 3
    while True:
        try:
            data = read_shared(path)
            break
        except OSError:
            if time.time() >= deadline:
                raise
            time.sleep(0.03)
    text = data.decode("utf-16") if data else ""
    m = re.search(r"\[%s\]([^\[]*)" % re.escape(section), text)
    out = {}
    for line in (m.group(1) if m else "").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            out[key.strip().lower()] = value
    return out


class _CREDENTIAL(ctypes.Structure):
    _fields_ = [("Flags", wt.DWORD), ("Type", wt.DWORD), ("TargetName", wt.LPWSTR), ("Comment", wt.LPWSTR),
                ("LastWritten", wt.FILETIME), ("CredentialBlobSize", wt.DWORD), ("CredentialBlob", ctypes.c_void_p),
                ("Persist", wt.DWORD), ("AttributeCount", wt.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wt.LPWSTR), ("UserName", wt.LPWSTR)]


advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
advapi32.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIAL), wt.DWORD]
advapi32.CredWriteW.restype = wt.BOOL
advapi32.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_void_p)]
advapi32.CredReadW.restype = wt.BOOL
advapi32.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
advapi32.CredDeleteW.restype = wt.BOOL
advapi32.CredFree.argtypes = [ctypes.c_void_p]


def mail_target(server, port, user):
    """The name the checker keeps an account's password under (src/app/credstore.cpp)."""
    return "YukikazeDesktop/mailcheck/%s:%d/%s" % (server, port, user)


def mail_port(ini):
    """The port a check goes to for [mailcheck] settings `ini` (0 or none = the protocol's own, for its way
    of connecting: 110 / 995 for POP3, 143 / 993 for IMAP, STARTTLS on the plain port)."""
    port = int(ini.get("port") or 0)
    if port:
        return port
    return {(0, 0): 110, (0, 1): 110, (0, 2): 995, (1, 0): 143, (1, 1): 143, (1, 2): 993}[
        (int(ini.get("protocol", 0)), int(ini.get("security", 2)))]


def keep_password(target, user, secret):
    """Keeps a password as the checker does: one generic credential, for this machine."""
    blob = secret.encode("utf-16-le")
    cred = _CREDENTIAL()
    cred.Type, cred.TargetName, cred.Persist, cred.UserName = 1, target, 2, user
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = ctypes.cast(ctypes.create_string_buffer(blob, len(blob)), ctypes.c_void_p) if blob else None
    return advapi32.CredWriteW(ctypes.byref(cred), 0) != 0


def kept_password(target):
    """The password kept under `target`, or None where none is."""
    cred = ctypes.c_void_p()
    if not advapi32.CredReadW(target, 1, 0, ctypes.byref(cred)):
        return None
    try:
        c = ctypes.cast(cred, ctypes.POINTER(_CREDENTIAL)).contents
        return ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-16-le") if c.CredentialBlobSize else ""
    finally:
        advapi32.CredFree(cred)


def forget_password(target):
    return advapi32.CredDeleteW(target, 1, 0) != 0


MAIL_TEST_ACCOUNTS = ("yk", "yk2", "bunny", "yukikaze")     # the accounts of the tests' own, never a user's


def mail_credentials_left():
    """The targets under which the tests' own accounts are still kept in the Credential Manager: a flow's
    OK can have the checker keep a password under a name the flow did not write itself, and that name has
    to be forgotten too."""
    listing = subprocess.run(["cmdkey", "/list"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE).stdout.decode(
        "mbcs", "replace")
    found = []
    for line in listing.splitlines():
        m = re.search(r"target=(YukikazeDesktop/mailcheck/\S+)", line)
        if m and m.group(1).rsplit("/", 1)[-1] in MAIL_TEST_ACCOUNTS:
            found.append(m.group(1))
    return sorted(found)


class CountServer:
    """A mail server of the harness's own on 127.0.0.1, in the clear: POP3, or IMAP where `kind` says
    "imap", answering what `count` says at the time - or, where `mode` is "refuse", refusing the password,
    and where it is "gone", closing without a word after the account was named.  `sessions`: the
    connections it had."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.kind, self.count, self.mode, self.sessions, self.lock = "pop3", 0, "", 0, threading.Lock()
        self.heard = []                                # every line a client sent, in order
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.talk, args=(conn,), daemon=True).start()

    def talk(self, conn):
        with self.lock:
            self.sessions += 1
        conn.settimeout(15)
        file = conn.makefile("rb")
        imap = self.kind == "imap"
        try:
            conn.sendall(b"* OK harness ready\r\n" if imap else b"+OK harness ready\r\n")
            while True:
                line = file.readline()
                if not line:                            # the client went away
                    break
                line = line.rstrip(b"\r\n")
                with self.lock:
                    self.heard.append(line)
                word = line.split(b" ")
                tag, command = (word[0], word[1].upper()) if imap and len(word) > 1 else (b"", word[0].upper())
                if command == b"STARTTLS":              # the clear server has no TLS to start
                    conn.sendall((tag + b" NO not here" if tag else b"-ERR not here") + b"\r\n")
                elif command in (b"USER", b"LOGIN"):
                    if tag:
                        conn.sendall(tag + (b" NO [AUTHENTICATIONFAILED] not you" if self.mode == "refuse"
                                            else b" OK logged in") + b"\r\n")
                    else:
                        conn.sendall(b"+OK\r\n")
                    if self.mode == "gone" and tag:     # IMAP is gone after its LOGIN; POP3 after its password
                        break
                elif command == b"PASS":
                    if self.mode == "refuse":
                        conn.sendall(b"-ERR [AUTH] not you\r\n")
                    elif self.mode == "gone":
                        break
                    else:
                        conn.sendall(b"+OK logged in\r\n")
                elif command in (b"STAT", b"STATUS"):
                    if tag:
                        conn.sendall(b"* STATUS INBOX (UNSEEN %d)\r\n" % self.count + tag + b" OK done\r\n")
                    else:
                        conn.sendall(b"+OK %d 100\r\n" % self.count)
                elif command in (b"QUIT", b"LOGOUT"):
                    conn.sendall(tag + b" OK bye\r\n")
                    break
                else:
                    conn.sendall(tag + b" BAD\r\n")
        except OSError:
            pass
        finally:
            conn.close()

    def close(self):
        self.sock.close()


class SilentServer:
    """A port of the harness's own that listens and never says a word: a check that reaches it waits."""
    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.held = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.held.append(conn)                     # held open, and never answered

    def close(self):
        for conn in self.held:
            conn.close()
        self.sock.close()


class MailRun:
    """One mail checker on its private desktop, started as `show` has it (None: as a user runs it), its
    [mailcheck] settings as `ini` says.  The window is hidden at rest: what is waited for is the first
    line of the checker's own in the log.  With the block over the process is ended and its scratch
    folder with it."""

    def __init__(self, show=None, scale="1", lang="ja", ini=None, dump=False, extra=()):
        self.folder = OUT / "mailcheck" / ("session_%d" % (time.time_ns() & 0x7FFFFFFF))
        (self.folder / "settings").mkdir(parents=True, exist_ok=True)
        self.ini = self.folder / "settings" / "yukikaze.ini"
        for key, value in (ini or {}).items():
            assert kernel32.WritePrivateProfileStringW("mailcheck", key, str(value), str(self.ini))
        self.log = self.folder / "settings" / "log-mailcheck.txt"
        self.dump = self.folder / "frame.ykd"
        args = ["--accessory", "mailcheck", "--scale", str(scale), "--settings-dir", "settings", "--lang", lang]
        args += ["--show", show] if show else []
        args += ["--dump", str(self.dump)] if dump else []
        self.app = App(args + list(extra), cwd=self.folder)
        self.lang = lang
        self.texts = strings(lang)
        try:
            self.hwnd = None
            deadline = time.time() + 10
            while time.time() < deadline:
                if self.log.exists() and self.records():
                    break
                if self.app.proc.poll() is not None:
                    raise RuntimeError("the mail checker exited early with code %d" % self.app.proc.returncode)
                time.sleep(0.03)
            else:
                raise RuntimeError("the mail checker said nothing")
            self.hwnd = self.window("Yukikaze.mailcheck")
        except Exception:
            self.close()
            raise

    def close(self):
        self.app.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def records(self):
        return mail_records(self.log)

    def wait_log(self, want, timeout=10.0):
        """Waits for a record `want(record)` is true of, among those logged since the run began; -> them all.
        Each record is handed to `want` once only: a second call waits for a record after the last."""
        if not hasattr(self, "_seen"):
            self._seen = 0
        deadline = time.time() + timeout
        while True:
            records = self.records()
            for rec in records[self._seen:]:
                self._seen += 1
                if want(rec):
                    return records
            if self.app.proc.poll() is not None:
                raise RuntimeError("the mail checker exited (code %d) before it said what was waited for"
                                   % self.app.proc.returncode)
            if time.time() >= deadline:
                raise RuntimeError("the mail checker never said what was waited for; its last lines: %s"
                                   % [r for r in records if r[0] != "tick"][-4:])
            time.sleep(0.03)

    def command(self, menu_id):
        """Posts the checker the WM_COMMAND of one of its tray menu items (the menu itself needs a
        foreground window, which a private desktop has none of)."""
        user32.PostMessageW(self.hwnd, WM_COMMAND, menu_id, 0)

    def check(self):
        """Posts the checker its check timer's message: a check goes out as the interval's would."""
        user32.PostMessageW(self.hwnd, WM_TIMER, 2, 0)

    def finish(self, timeout=10.0):
        """Waits for the checker to end on its own (the menu's EXIT); -> its exit code, or None."""
        try:
            self.app.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        return self.app.proc.returncode

    def rect(self):
        rc = RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(rc))
        return rc.left, rc.top, rc.right, rc.bottom

    def shown(self):
        return bool(user32.IsWindowVisible(self.hwnd))

    # ---- its settings dialog (the harness's modeless copy), driven by posted and sent messages
    def window(self, cls):
        for hwnd in windows_of(self.app.desk, self.app.proc.pid, False):
            if describe(hwnd)[0] == cls:
                return hwnd
        return None

    def dialogs(self):
        return [h for h in windows_of(self.app.desk, self.app.proc.pid) if describe(h)[0] == "#32770"]

    def dialog(self, title=None, timeout=8.0):
        """Waits for one of the app's dialog boxes, by its title when given; -> its window."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            for hwnd in self.dialogs():
                if title is None or describe(hwnd)[1] == title:
                    return hwnd
            time.sleep(0.03)
        raise RuntimeError("no dialog%s appeared" % ("" if title is None else " titled %r" % title))

    def no_dialog(self, timeout=5.0):
        """Waits until the app has no dialog box left; -> whether it has none."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self.dialogs():
                return True
            time.sleep(0.03)
        return False

    def dialog_text(self, hwnd):
        """What a dialog box says: its static controls' texts."""
        out = []
        user32.EnumChildWindows(hwnd, WNDENUMPROC(lambda h, _: (out.append(describe(h)) or True)), 0)
        return " ".join(title for cls, title, _size in out if cls == "Static" and title)

    def send(self, ctl, msg, wparam=0, lparam=0):
        """A message sent to a window of the app's and answered by it.  (GetWindowText and SetDlgItemText
        do not reach an edit of another process as its own text: WM_GETTEXT and typing do.)"""
        result = ctypes.c_size_t()
        user32.SendMessageTimeoutW(ctl, msg, wparam, lparam, 2, 3000, ctypes.byref(result))
        return result.value

    def control(self, dlg, name):
        return user32.GetDlgItem(dlg, MAIL_CTL[name])

    def get(self, dlg, name):
        """What a control shows: an edit's own text, as the app reads it."""
        buf = ctypes.create_unicode_buffer(520)
        self.send(self.control(dlg, name), WM_GETTEXT, 520, ctypes.addressof(buf))
        return buf.value

    def put(self, dlg, name, text):
        """Types `text` into an edit as the keyboard would: select all, then character by character
        (nothing = the Backspace key over the selection); waits until the edit shows it.  (A password
        edit's text is not had from another process - the system keeps it - so there only its length is.)"""
        ctl = self.control(dlg, name)
        text = "" if text is None else str(text)
        hidden = user32.GetWindowLongW(ctl, -16) & 0x0020            # ES_PASSWORD
        self.send(ctl, EM_SETSEL, 0, -1)
        for ch in (text or "\b"):
            user32.PostMessageW(ctl, WM_CHAR, ord(ch), 1)
        deadline = time.time() + 5
        while time.time() < deadline:
            if self.send(ctl, WM_GETTEXTLENGTH) == len(text) and (hidden or self.get(dlg, name) == text):
                return
            time.sleep(0.03)
        raise RuntimeError("the %s edit shows %r, not %r" % (name, self.get(dlg, name), text))

    def leave(self, dlg, name):
        """The control as it loses the focus - which has it tell its dialog EN_KILLFOCUS."""
        self.send(self.control(dlg, name), WM_KILLFOCUS, 0, 0)
        time.sleep(0.1)

    def notify(self, dlg, name, code):
        """The WM_COMMAND the control `name` sends its dialog with the notification `code`."""
        user32.PostMessageW(dlg, WM_COMMAND, (code << 16) | MAIL_CTL[name], self.control(dlg, name))

    def select(self, dlg, name, index):
        ctl = self.control(dlg, name)
        result = ctypes.c_size_t()
        user32.SendMessageTimeoutW(ctl, CB_SETCURSEL, index, 0, 2, 3000, ctypes.byref(result))
        self.notify(dlg, name, CBN_SELCHANGE)
        time.sleep(0.1)

    def selected(self, dlg, name):
        result = ctypes.c_size_t()
        user32.SendMessageTimeoutW(self.control(dlg, name), CB_GETCURSEL, 0, 0, 2, 3000, ctypes.byref(result))
        return result.value

    def click(self, dlg, name):
        """Clicks a button or a check box of the dialog: a check box is toggled first, as the click would
        have it, and the dialog is told (BN_CLICKED).  (BM_CLICK, sent from another process, did nothing
        here.)"""
        ctl = self.control(dlg, name)
        if user32.GetWindowLongW(ctl, -16) & 0xF in (2, 3):            # BS_CHECKBOX / BS_AUTOCHECKBOX
            self.send(ctl, BM_SETCHECK, 0 if self.send(ctl, BM_GETCHECK) else 1)
        user32.PostMessageW(dlg, WM_COMMAND, MAIL_CTL[name], ctl)
        time.sleep(0.1)

    def checked(self, dlg, name):
        return user32.IsDlgButtonChecked(dlg, MAIL_CTL[name]) == 1

    def enabled(self, dlg, name):
        return bool(user32.IsWindowEnabled(self.control(dlg, name)))

    def visible(self, dlg, name):
        return bool(user32.IsWindowVisible(self.control(dlg, name)))

    def ok(self, dlg):
        user32.PostMessageW(dlg, WM_COMMAND, 1, 0)    # IDOK

    def cancel(self, dlg):
        user32.PostMessageW(dlg, WM_COMMAND, 2, 0)    # IDCANCEL

    def gone(self, dlg, timeout=5.0):
        """Waits until the window is destroyed; -> whether it is."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not user32.IsWindow(dlg):
                return True
            time.sleep(0.03)
        return False

    def answer(self, title, ctl_id=1):
        """One of the app's message dialogs (a modal box the modeless dialog raised), already up: what it
        says; ends it with the button `ctl_id` and waits until it has gone."""
        hwnd = self.dialog(title)
        said = self.dialog_text(hwnd)
        user32.PostMessageW(hwnd, WM_COMMAND, ctl_id, 0)
        if not self.gone(hwnd):
            raise RuntimeError("the dialog titled %r did not go" % title)
        return said


def mail_hold(airframe, slot, scale="1"):
    """The app showing one frame at rest ("--show frame=<airframe>:<slot>"): -> (frame, which of its pixels
    take clicks, the window's extended style).  Asked for once per frame."""
    if (airframe, slot, scale) not in _mail_held:
        with MailRun(show="frame=%d:%d" % (airframe, slot), scale=scale, dump=True) as run:
            time.sleep(0.15)
            frame = wait_dump(run.dump)
            hits = mascot_hit_test(run.hwnd, run.rect(), frame.w, frame.h)
            style = user32.GetWindowLongW(run.hwnd, GWL_EXSTYLE)
        _mail_held[(airframe, slot, scale)] = (frame, hits, style)
    return _mail_held[(airframe, slot, scale)]


def mail_flown(scale="1"):
    """The 27 recorded flights flown by the app ("--show script=<file>"), as it logged them: mail_records()
    of the run.  Asked for once per scale."""
    key = "flight_%s" % scale
    if key not in _mail_held:
        with MailRun(show="script=" + str(MAIL_FLIGHT_FILE), scale=scale) as run:
            _mail_held[key] = run.wait_log(lambda r: r == ("other", "script", "done: %d lines" % len(
                [l for l in MAIL_FLIGHT_FILE.read_text(encoding="ascii").splitlines() if l[:1] in "CFATRKE"])),
                timeout=120)
    return _mail_held[key]


def mail_plane(bmp):
    """One of the mail checker's frames as a surface with its key colour transparent."""
    w, h, rows, _specks = mail_shown(bmp)
    surf = Surface(w, h, 0)
    surf.load(bytes(bytearray(part for row in rows for c in row for part in c)))
    return surf


def mail_trail(records, case, screen, every=4):
    """A picture of one recorded flight as the app flew it: the plane's frame where the app put its window
    at every `every`-th tick, over a canvas the size of the flight's screen."""
    width, height = screen
    canvas = Surface(width, height, 0x00E8E8E8)
    planes, count, inside, airframe = {}, 0, False, 0
    for rec in records:
        if rec[0] == "case":
            inside, airframe = rec[1] == case, rec[3]
        elif rec[0] == "command" and inside:
            airframe = rec[2]
        elif rec[0] == "found" and inside:
            count = 0
        elif rec[0] == "tick" and inside:
            f = rec[1]
            if count % every == 0 and -82 < f["x"] < width:
                bmp = (104 if airframe == 1 else 123) + f["frame"]
                if bmp not in planes:
                    planes[bmp] = mail_plane(bmp)
                blend(canvas, f["x"], f["y"], 82, 80, planes[bmp])
            count += 1
    return canvas


@register("mail_exact")
def case_mail_exact(_):
    """The mail checker's window against the original MAILCHECK.EXE.

    1. Every frame of both airframes (17 slots each): the app's composed frame against the original's
       bitmap with its colour key transparent and every other pixel as it is - 25 isolated specks
       among them, counted here - pixel for pixel; and the shape of its window, which pixels take
       clicks, against the region the original cut for that frame, likewise.
    2. The 27 recorded flights: flown by the app ("--show script=<file>"), every decision about mail
       found, every bitmap loaded and every tick as the original's, and its window exactly where the
       flight is (at 100 % and at 150 %).
    3. The frames at 150 % and 200 %: the right size, and no pixel with more colour than alpha.
    4. What [mailcheck] says is what it starts with; the menu changes the airframe and saves it; an id
       it does not know does nothing; EXIT closes it with the airframe saved.
    Returns the number of mismatches (0 = pass)."""
    bad = frames = specks = 0
    table = mail_frame_table()
    # 1. every frame, and the shape of its window
    for airframe in range(2):
        for slot in range(17):
            bmp, rects = table[(airframe, slot)]
            frame, hits, style = mail_hold(airframe, slot)
            frames += 1
            rw, rh, rows, kept = mail_shown(bmp)
            specks += kept
            what = "mail checker airframe %d slot %d (BMP %d)" % (airframe, slot, bmp)
            bad += compare_frame(frame, rw, rh, rows, what)
            want = [[0] * rw for _ in range(rh)]
            for x0, y0, x1, y1 in rects:
                for y in range(y0, y1):
                    for x in range(x0, x1):
                        want[y][x] = 1
            keyed = frame_rows(keyed_frame("mailcheck", bmp))[2]
            if want != [[1 if c[3] else 0 for c in row] for row in keyed]:
                print("MISMATCH %s: the original's region is not its non-key pixels" % what)
                bad += 1
            shape = [bytes(1 if c[3] else 0 for c in row) for row in rows]
            if shape != hits:
                off = sum(1 for y in range(rh) for x in range(rw) if shape[y][x] != hits[y][x])
                print("MISMATCH %s: %d of %d pixels take clicks other than where the original's window region "
                      "had them" % (what, off, rw * rh))
                bad += 1
            missing = (WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_LAYERED | WS_EX_NOACTIVATE) & ~style
            if missing:
                print("MISMATCH %s: window style 0x%08x lacks 0x%08x" % (what, style, missing))
                bad += 1
    # 2. the recorded flights (an F line comes before the A line it belongs to; the app accounts for the
    #    bitmaps right after what it did about the mail, as the original loaded them: in that order here)
    lines = [l for l in MAIL_FLIGHT_FILE.read_text(encoding="ascii").splitlines() if l[:1] in "CFATRKE"]
    want = []
    for n, line in enumerate(lines):
        if line[0] == "F":
            continue
        want.append(mail_want(line))
        if line[0] == "A" and n > 0 and lines[n - 1][0] == "F":
            want.append(mail_want(lines[n - 1]))
    for scale, num, den in (("1", 1, 1), ("1.5", 3, 2)):
        got = [r for r in mail_flown(scale) if r[0] != "other"]
        if len(got) != len(want):
            print("MISMATCH mail checker script (scale %s): %d records for %d lines of the flights" % (scale, len(got), len(want)))
            bad += 1
        shown = 0
        for line, state in zip(want, got):
            if line[0] == "end":
                ok = state[0] == "end"               # (where it ended is the model's own account)
            elif line[0] == "found":
                ok = state[0] == "found" and all(state[1].get(k) == v for k, v in line[1].items())
            elif line[0] == "tick":                  # every value of the flight, and its window where the flight is
                ok = state[0] == "tick" and all(state[1].get(k) == v for k, v in line[1].items())
                at = (muldiv(line[2][0], num, den), muldiv(line[2][1], num, den))
                ok = ok and state[2] == at + (at[0] + muldiv(82, num, den), at[1] + muldiv(80, num, den))
            else:
                ok = state == line
            if not ok:
                bad += 1
                if shown < 20:
                    print("MISMATCH mail checker script (scale %s): want %r, the app says %r" % (scale, line, state))
                    shown += 1
    # 3. at other scales: the right size, and nothing half-transparent but what the key made so
    for scale, w, h in (("1.5", 123, 120), ("2", 164, 160)):
        for airframe, slot in ((0, 0), (0, 9), (1, 13), (1, 16)):
            frame, _hits, _style = mail_hold(airframe, slot, scale)
            what = "mail checker airframe %d slot %d at %s" % (airframe, slot, scale)
            if (frame.w, frame.h) != (w, h):
                print("MISMATCH %s: %dx%d" % (what, frame.w, frame.h))
                bad += 1
            raw = frame.bgra()
            over = sum(1 for i in range(w * h) if max(raw[i * 4:i * 4 + 3]) > raw[i * 4 + 3])
            if over:
                print("MISMATCH %s: %d pixels have more colour than alpha" % (what, over))
                bad += 1
    # 4. the settings it starts with, the menu's commands, EXIT
    for airframe in (0, 1):
        with MailRun(ini={"airframe": airframe}) as run:
            run.wait_log(lambda r: r[:2] == ("other", "start") and ("airframe=%d " % airframe) in r[2])
    with MailRun(ini={"airframe": 1, "server": "127.0.0.1", "account": "yk", "security": "0", "port": "1"}) as run:
        run.command(40003)                              # the Super Sylph
        run.wait_log(lambda r: r == ("other", "airframe", "0"))
        before = len(run.records())
        run.command(40009)                              # no such entry: nothing happens
        time.sleep(0.3)
        if len(run.records()) != before:
            print("MISMATCH mail checker: an unknown menu id left something in the log: %r" % run.records()[before:])
            bad += 1
        run.command(40002)
        if run.finish() != 0:
            print("MISMATCH mail checker: EXIT did not close it (exit code %r)" % run.app.proc.returncode)
            bad += 1
        if ini_values(run.ini, "mailcheck").get("airframe") != "0":
            print("MISMATCH mail checker: the airframe was not saved on EXIT: %r" % ini_values(run.ini, "mailcheck"))
            bad += 1
    if specks != 25:
        print("MISMATCH mail checker: %d isolated specks over the 34 frames, not the 25 counted in the bitmaps" % specks)
        bad += 1
    print("mail_exact: %d frames checked (%d isolated specks kept), %d flight records, %d mismatch(es)"
          % (frames, specks, len(want), bad))
    return bad


@register("mail_shots")
def case_mail_shots(_):
    """The mail checker as the system shows it.  Every frame of both airframes, magnified x3; four frames at
    150 % and 200 %, magnified; a flight as it ran live on the private desktop (40 ms ticks, against a server of
    the harness's own); three recorded flights drawn where the app put the window at every fourth tick; the tray
    menu in the three languages with the airframe marked; the settings dialog in the three languages, as the
    system renders it (PrintWindow).  One password is kept under a name of the test's own for the while, and
    removed again."""
    bad = 0
    table = mail_frame_table()
    names = ("Super Sylph", "Mave")
    for airframe in range(2):
        items = []
        for slot in range(17):
            frame = mail_hold(airframe, slot)[0]
            items.append(("slot %d = BMP %d" % (slot, table[(airframe, slot)][0]), zoom(frame, 0, 0, frame.w, frame.h, 3)))
        sheet(items, OUT / ("mailcheck/frames_%s.png" % ("sylph" if airframe == 0 else "mave")), columns=6, cell=(272, 292),
              title="%s: the 17 frames of the fly-by as the app composes them, x3" % names[airframe])
    for scale, factor in (("1.5", 2), ("2", 1)):
        items = []
        for airframe, slot in ((0, 0), (0, 3), (0, 16), (1, 6), (1, 13), (1, 16)):
            frame = mail_hold(airframe, slot, scale)[0]
            items.append(("%s, slot %d at %s" % (names[airframe], slot, scale), zoom(frame, 0, 0, frame.w, frame.h, factor)))
        cell = (max(620, max(s.w for _c, s in items) + 12), max(s.h for _c, s in items) + 34)
        sheet(items, OUT / ("mailcheck/scale_%s.png" % scale.replace(".", "_")), columns=3, cell=cell,
              title="at %s: what a higher-DPI monitor shows (the window is resampled whole)" % scale)
    # live: the real timer, a check against a server of the harness's own (in the clear), the app writing
    # its frame to the dump after every tick; a capture every 120 ms
    server = CountServer()
    server.count = 3
    target = mail_target("127.0.0.1", server.port, "yk")
    assert keep_password(target, "yk", "pw")
    try:
        shots, seen = [], None
        with MailRun(show="soon", dump=True, ini={"server": "127.0.0.1", "port": server.port, "protocol": "0",
                                                  "security": "0", "account": "yk", "interval": "30"}) as run:
            start = time.time()
            end = start + 2.4
            while time.time() < end and len(shots) < 8:
                try:
                    surf = from_dump(run.dump)
                except (ValueError, OSError):
                    surf = None
                if surf is not None and surf.serial != seen:
                    seen = surf.serial
                    rect = run.rect()
                    shots.append(("%.2fs: window at %d,%d" % (time.time() - start, rect[0], rect[1]),
                                  zoom(surf, 0, 0, surf.w, surf.h, 2)))
                time.sleep(0.12)
    finally:
        forget_password(target)
        server.close()
    if len(shots) < 6:
        print("MISMATCH mail checker live: only %d ticks captured in 2.4 s" % len(shots))
        bad += 1
    sheet(shots, OUT / "mailcheck/live.png", columns=4, cell=(250, 226),
          title="as it ran on the private desktop: a check that found 3 messages, 40 ms ticks, one capture every 120 ms, x2")
    records = mail_flown()
    for case, screen in (("sylph_1080p", (1920, 1080)), ("mave_1080p", (1920, 1080)), ("again_loop", (1920, 1080)),
                         ("switched_under_it", (1920, 1080))):
        canvas = mail_trail(records, case, screen)
        save_png(OUT / ("mailcheck/trail_%s.png" % case), shrink(canvas, 2))
    print("wrote mailcheck/frames_*.png, mailcheck/scale_*.png, mailcheck/live.png, mailcheck/trail_*.png")
    # the tray menu in three languages, the airframe chosen marked
    for lang in ("ja", "zh", "en"):
        for airframe in (0, 1):
            name = "mailcheck/menu_%s_a%d" % (lang, airframe)
            with MailRun(show="menu", lang=lang, ini={"airframe": airframe}) as run:
                time.sleep(0.3)
                items = mascot_menu_items(run.log)
            popups = set(p for p, _ty, _i, _s, _t in items if any(q.startswith(p + ".") for q, *_rest in items))
            lines = ["%s%-5s %-9s %s %s" % (
                "    " * path.count("."),
                "popup" if path in popups else ("radio" if ty == 0x0200 else ("bar" if ty == 0x0800 else "item")),
                "" if path in popups else "id=%-6d" % i, "(o)" if s & 8 else "   ", t)
                for path, ty, i, s, t in items]
            save_png(OUT / (name + ".png"), text_surface(lines, width=520))
            texts = MAIL_TEXTS[lang]
            want = [("0", 0x0000, None, 0, texts[0]), ("0.0", 0x0200, 40003, 8 if airframe == 0 else 0, texts[1]),
                    ("0.1", 0x0200, 40004, 8 if airframe == 1 else 0, texts[2]), ("1", 0x0000, 40001, 0, texts[3]),
                    ("2", 0x0000, 40005, 0, texts[4]), ("3", 0x0800, 0, 3, "-"), ("4", 0x0000, 40002, 0, texts[5])]
            # (a popup's id is whatever handle the system gave its submenu: not compared)
            same = len(items) == len(want) and all(
                (p, ty, s, t) == (wp, wty, ws, wt) and (wid is None or i == wid)
                for (p, ty, i, s, t), (wp, wty, wid, ws, wt) in zip(items, want))
            if not same:
                print("MISMATCH mail checker menu (%s, airframe %d): got %s" % (lang, airframe, items))
                bad += 1
    # the settings dialog in three languages, as the system renders it
    items = []
    ini_by_lang = {"ja": {"server": "mail.example.ne.jp", "account": "yukikaze", "port": "995", "protocol": "0",
                          "security": "2", "interval": "10", "sound": "1", "airframe": "0", "always": "1"},
                   "zh": {"server": "pop.example.cn", "account": "snow", "protocol": "1", "security": "1", "interval": "30",
                          "sound": "0", "airframe": "1"},
                   "en": {}}
    kept = "YukikazeDesktop/mailcheck/mail.example.ne.jp:995/yukikaze"
    assert keep_password(kept, "yukikaze", "sylph")
    try:
        for lang in ("ja", "zh", "en"):
            with MailRun(show="settings", lang=lang, ini=ini_by_lang[lang]) as run:
                dlg = run.dialog()
                time.sleep(0.4)
                items.append(("settings dialog, %s%s" % (lang, " (password kept)" if lang == "ja" else ""),
                              capture_printwindow(dlg, 0x00E8E8E8)))
                if (lang == "ja") != run.visible(dlg, "hint"):
                    print("MISMATCH mail settings (%s): the password hint is shown where %s" % (
                        lang, "no password is kept" if lang != "ja" else "one is"))
                    bad += 1
    finally:
        forget_password(kept)
    cell = (max(s.w for _c, s in items) + 12, max(s.h for _c, s in items) + 34)
    sheet(items, OUT / "mailcheck/settings_dialogs.png", columns=3, cell=cell,
          title="The mail checker's settings dialog, ja / zh / en (PrintWindow)")
    print("wrote mailcheck/menu_*.png, mailcheck/settings_dialogs.png")
    left = mail_credentials_left()
    if left:
        print("MISMATCH mail checker: the tests' credentials are still kept: %s" % left)
        bad += len(left)
        for target in left:
            forget_password(target)
    return bad


@register("mail_flow")
def case_mail_flow(_):
    """The mail checker live, against a mail server of the harness's own on 127.0.0.1 (in the clear - the
    way the settings never offer, and the file does): a check on its thread, what becomes of its count
    (a flight only where more came, or always; none where none; more while the plane is in the air), the
    flight as the timer runs it and its end; failures as balloons, told once each until a check gets
    through; no such server, a closed port, no password kept, and a certificate the system does not
    trust (the product trusts the system's store only: its refusal of the tests' own certificate is the
    positive control); the settings dialog driven end to end; and a 2003 mailsave.dat taken over.
    Passwords are kept under names of the test's own for the while, and removed again."""
    said = []                                         # what was found wrong
    server = CountServer()
    kept = []                                         # credentials of the test's own: removed at the end
    screen = (user32.GetSystemMetrics(SM_CXSCREEN), user32.GetSystemMetrics(SM_CYSCREEN))
    ja = dict((k, v.replace("\\n", "\n")) for k, v in strings("ja").items())     # said as the program says it

    def fail(what):
        print("MISMATCH mail flow: %s" % what)
        said.append(what)

    def checks(run, count):
        """Waits for the `count`-th check's result; -> every "check" record so far."""
        deadline = time.time() + 20
        while time.time() < deadline and len([r for r in run.records() if r[0] == "check"]) < count:
            time.sleep(0.03)
        return [r for r in run.records() if r[0] == "check"]

    def next_check_in(run):
        """How far off the checker says its next check is, in ms ("next check in 60000 ms")."""
        return [r for r in run.records() if r[:2] == ("other", "next")][-1][2].split()[2]

    def balloons(run):
        return [r for r in run.records() if r[0] == "balloon"]

    def founds(run):
        return [r for r in run.records() if r[0] == "found"]

    def flights_flown(run):
        """[[tick record, ...], ...]: the ticks of each flight of the run, from its "found" to what ended
        it - the next mail found, or the screen's left edge."""
        out, current = [], None
        for r in run.records():
            if r[0] == "found":
                current = []
                out.append(current)
            elif r[0] == "tick" and current is not None:
                current.append(r)
            elif r[0] == "end":
                current = None
        return out

    def unlike_recording(case, flight, whole):
        """How many of a live flight's ticks differ from the recorded flight `case`'s - every value, and the
        window where the flight is - over the flight's ticks; with `whole`, a flight that did not last as
        many ticks as the recording's counts as one more."""
        wrong = sum(1 for want, got in zip(recorded[case], flight)
                    if any(got[1].get(k) != v for k, v in want[1].items())
                    or got[2] != want[2] + (want[2][0] + 82, want[2][1] + 80))
        return wrong + (abs(len(recorded[case]) - len(flight)) if whole else 0)

    # the ticks the original flew on each screen the vectors have, the first flight of each case
    recorded, case, closed = {}, None, set()
    for line in MAIL_FLIGHT_FILE.read_text(encoding="ascii").splitlines():
        if line.startswith("C "):
            case = line.split()[1]
            recorded[case] = []
        elif line[:1] in "RT" and case and case not in closed:
            if line[0] == "R":
                closed.add(case)                      # (a flight started over is not the first)
            else:
                recorded[case].append(mail_want(line))

    def flight_end(run):
        """Waits for the flight in the air to end (the window hidden again); -> its length in ticks."""
        before = len([r for r in run.records() if r[0] == "tick"])
        run.wait_log(lambda r: r[0] == "end", timeout=20)
        ticks = [r for r in run.records() if r[0] == "tick"]
        if run.shown():
            fail("the window is still shown after the flight ended")
        return len(ticks) - before

    def started(ini, user="yk", secret="pw", **how):
        """A checker whose account's password is kept for it, as a user's would be."""
        target = mail_target(ini["server"], mail_port(ini), user)
        assert keep_password(target, user, secret)
        kept.append(target)
        return MailRun(ini=ini, **how)

    base = {"server": "127.0.0.1", "port": server.port, "protocol": "0", "security": "0", "account": "yk",
            "interval": "30"}
    edge = (screen[0], screen[1] - 180)                # where every flight starts

    def phases():
        # ---- a flight only where more came than the last check counted
        run = started(dict(base, sound="0"))
        try:
            server.count = 0
            run.check()                               # the check timer's message: a check goes out now
            if checks(run, 1)[0][1] != 0 or run.shown():
                fail("no mail, and yet a flight")
            server.count = 3
            run.check()
            run.wait_log(lambda r: r[0] == "found")
            f = founds(run)[-1][1]
            if (f["at"], f["thread"], f["sound"], f["region"]) != (edge, "new", 0, 0):
                fail("the flight does not start as the original's would: %r (the screen is %r)" % (f, screen))
            server.count = 3                         # the same count: no flight
            run.check()
            checks(run, 3)
            time.sleep(0.2)
            if len(founds(run)) != 1:
                fail("the count did not rise, and yet another flight")
            server.count = 2                         # fewer: none either
            run.check()
            checks(run, 4)
            time.sleep(0.2)
            if len(founds(run)) != 1:
                fail("the count fell, and yet another flight")
            server.count = 5                         # more came while the plane is in the air: it starts over
            run.check()
            run.wait_log(lambda r: r[0] == "found" and r[1]["thread"] == "run")
            f = founds(run)[-1][1]
            if (f["at"], f["region"]) != (edge, -1):
                fail("mail found while flying: %r" % (f,))
            ticks = flight_end(run)
            if ticks < 10 or len([r for r in run.records() if r[0] == "end"]) != 1:
                fail("the flight ended at once, or twice: %d ticks" % ticks)
            # the flights as the 40 ms timer flew them, tick for tick, where the vectors have this screen
            case = "sylph_%dx%d" % screen
            if case in recorded:
                flown = flights_flown(run)
                wrong = sum(unlike_recording(case, flight, False) for flight in flown[:-1])
                wrong += unlike_recording(case, flown[-1], True)
                if wrong:
                    fail("the flights as the timer flew them differ from the recording of %s in %d places" % (case, wrong))
            else:
                print("(the vectors have no %d x %d screen: the live flight is not compared tick for tick)" % screen)
            if next_check_in(run) != "1800000":
                fail("after a check that got through the next is not a whole interval away: %s ms" % next_check_in(run))
            if server.sessions < 5:
                fail("%d sessions served for 5 checks" % server.sessions)
        finally:
            run.close()
        # ... and always, where [mailcheck] always says so: the same count flies again
        run = started(dict(base, always="1", sound="1"))
        try:
            server.count = 3
            run.check()
            run.wait_log(lambda r: r[0] == "found")
            if founds(run)[-1][1]["sound"] != 1:
                fail("the sound the settings chose is not the flight's")
            server.count = 3
            run.check()
            run.wait_log(lambda r: r[0] == "found" and r[1]["thread"] == "run")
            flight_end(run)
        finally:
            run.close()
        # ---- failures: a balloon each, told once until a check gets through; the timer goes on
        run = started(dict(base))
        try:
            server.mode = "refuse"
            run.check()
            if checks(run, 1)[0][1] != -6:
                fail("a refused password is not -6: %r" % (checks(run, 1),))
            run.wait_log(lambda r: r[0] == "balloon")
            b = balloons(run)[0]
            if b[1:3] != (3, ja["mail.box_settings"]) or not b[3].startswith(ja["mail.check_settings"] + "\n"):
                fail("a refused password is not told as the original's settings box: %r" % (b,))
            run.check()                               # the same failure once more: not told again
            checks(run, 2)
            time.sleep(0.2)
            if len(balloons(run)) != 1:
                fail("the same failure is told twice")
            if next_check_in(run) != "1800000":
                fail("a refused password is tried again soon: %s ms" % next_check_in(run))
            server.mode = ""
            server.count = 1                         # a check that gets through ...
            run.check()
            checks(run, 3)
            flight_end(run)
            server.mode = "refuse"                    # ... and the failure is told anew
            run.check()
            run.wait_log(lambda r: r[0] == "balloon" and len(balloons(run)) == 2)
            server.mode = "gone"                      # the connection cut before a word of the count
            run.check()
            cut = checks(run, 5)[-1]
            b = balloons(run)[-1]
            if (cut[1] not in (-4, -12) or b[2] != ja["mail.box_connection"]
                    or not b[3].startswith(ja["mail.no_connection"] + "\n")):
                fail("a connection cut is not the original's connection box: %r %r" % (cut, b))
            if next_check_in(run) != "60000":
                fail("no connection is not tried again in a minute: %s ms" % next_check_in(run))
        finally:
            run.close()
        # ---- IMAP counts too
        run = started(dict(base, protocol="1"))
        try:
            server.kind, server.count, server.mode = "imap", 2, ""
            run.check()
            run.wait_log(lambda r: r[0] == "found")                # IMAP's count starts a flight as POP3's does
            if checks(run, 1)[0][1] != 2 or founds(run)[-1][1]["at"] != edge:
                fail("IMAP: %r %r" % (checks(run, 1), founds(run)[-1]))
            flight_end(run)
            server.kind = "pop3"
        finally:
            run.close()
        # ---- no such server, a closed port, no password kept, and a certificate the system does not trust
        tests = subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(ROOT / "tests" / "mail_server.py"),
                                  str(ROOT / "build" / "tests" / "mail_server")], cwd=str(ROOT), stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            ready = tests.stdout.readline().decode("utf-8", "replace").strip()
            ports = dict(p.split("=") for p in ready.split()[1:]) if ready.startswith("READY ") else {}
            if "pop3s" not in ports:
                fail("the tests' mail server did not come up: %r" % ready)
            probe = socket.socket()                  # a port nobody listens on
            probe.bind(("127.0.0.1", 0))
            closed = probe.getsockname()[1]
            probe.close()
            for what, ini, user, password, result, box, sentence, again in (
                    ("no such server", dict(base, server="no-such-server.invalid", port="995", security="2"), "yk",
                     "pw", -2, "mail.box_connection", "mail.no_connection", "60000"),
                    ("a closed port", dict(base, port=closed, security="2"), "yk", "pw",
                     -4, "mail.box_connection", "mail.no_connection", "60000"),
                    ("no password kept", dict(base, account="yk2"), "yk2", None,
                     -11, "mail.box_settings", "mail.check_settings", "1800000"),
                    ("a certificate the system does not trust", dict(base, server="localhost", port=ports["pop3s"],
                                                                     security="2"), "yk", "pw",
                     -10, "mail.box_system", "mail.cert_error", "1800000")):
                run = MailRun(ini=ini) if password is None else started(ini, user, password)
                try:
                    run.check()
                    rec = run.wait_log(lambda r: r[0] == "check" and r[1] < 0, timeout=20)
                    rec = [r for r in rec if r[0] == "check"][-1]
                    run.wait_log(lambda r: r[0] == "balloon")
                    b = balloons(run)[-1]
                    if rec[1] != result or b[1:3] != (3, ja[box]) or not b[3].startswith(ja[sentence] + "\n"):
                        fail("%s: result %d, balloon %r (wanted %d, told in %s)" % (what, rec[1], b, result, box))
                    if next_check_in(run) != again:
                        fail("%s: the next check is in %s ms, not %s" % (what, next_check_in(run), again))
                finally:
                    run.close()
            if "pop3s" in ports:
                silent = SilentServer()
                try:
                    mail_flow_dialog(server, ports, silent, ja, fail, started, kept)
                finally:
                    silent.close()
        finally:
            tests.stdin.close()                      # the server ends with its standard input
            try:
                tests.wait(timeout=10)
            except subprocess.TimeoutExpired:
                tests.kill()
        mail_flow_legacy(ja, fail, kept)

    try:
        phases()
    finally:
        for target in kept:
            forget_password(target)
        server.close()
    left = mail_credentials_left()
    if left:
        fail("the tests' credentials are still kept: %s" % left)
        for target in left:
            forget_password(target)                     # the machine is left as it was found, all the same
    print("mail_flow: %d mismatch(es)" % len(said))
    return len(said)


def mail_flow_dialog(server, ports, silent, ja, fail, started, kept):
    """The settings dialog driven end to end (the harness's modeless copy): what it opens with, the
    protocol's own port, the interval's box, the test of the connection, what is wanting said before
    anything is kept, what OK keeps and where, and what Cancel leaves."""
    opening = {"server": "127.0.0.1", "account": "bunny", "port": "0", "protocol": "0", "security": "2",
               "interval": "45", "sound": "1", "airframe": "0"}      # port 0: the protocol's own, which is 995
    run = started(opening, "bunny", "sylph", show="settings")
    old = kept[-1]
    try:
        dlg = run.dialog(ja["mail.settings_title"])
        for name, text in (("host", "127.0.0.1"), ("account", "bunny"), ("password", ""), ("port", "995"),
                           ("interval", "45")):
            if run.get(dlg, name) != text:
                fail("the dialog opens with %s = %r, not %r" % (name, run.get(dlg, name), text))
        if (run.selected(dlg, "protocol"), run.selected(dlg, "security"), run.selected(dlg, "sound")) != (0, 1, 1):
            fail("the lists do not open on what is set")
        if (run.checked(dlg, "port_default"), run.enabled(dlg, "port"), run.checked(dlg, "always"),
                run.visible(dlg, "hint")) != (True, False, False, True):
            fail("the port's check box, the port field, the always box or the password hint is not as a kept password "
                 "and a standard port have them")
        # the protocol's own port follows the protocol and the way of connecting
        run.select(dlg, "security", 0)                # STARTTLS
        run.select(dlg, "protocol", 1)                # IMAP
        if run.get(dlg, "port") != "143":
            fail("IMAP over STARTTLS is not port 143 by default: %r" % run.get(dlg, "port"))
        run.click(dlg, "port_default")                # a port of the user's own
        run.put(dlg, "port", "1234")
        run.select(dlg, "protocol", 0)
        if (run.checked(dlg, "port_default"), run.enabled(dlg, "port"), run.get(dlg, "port")) != (False, True, "1234"):
            fail("a port of the user's own does not stand a change of protocol: %r" % (run.get(dlg, "port"),))
        run.click(dlg, "port_default")                # the protocol's own again
        if (run.checked(dlg, "port_default"), run.enabled(dlg, "port"), run.get(dlg, "port")) != (True, False, "110"):
            fail("back to the protocol's own port: %r" % (run.get(dlg, "port"),))
        # the interval: what is out of range when the edit is left is the original's box, and the last value
        # in range put back (as the vectors have it: "E 0 30 = 1 30", "E 00 30 = 1 30", "E - 30 = 1 30")
        for text in ("0", "00", ""):
            run.put(dlg, "interval", text)
            run.leave(dlg, "interval")
            if run.answer(ja["mail.err_interval_title"]) != ja["mail.err_interval"] or run.get(dlg, "interval") != "45":
                fail("the interval %r left: not the original's box, or not 45 put back" % text)
        run.put(dlg, "interval", "7")
        run.put(dlg, "interval", "0")              # OK does not take the focus from an edit: the box comes for OK
        run.ok(dlg)
        if run.answer(ja["mail.err_interval_title"]) != ja["mail.err_interval"]:
            fail("OK with a 0 standing: not the original's box")
        saved = [r for r in run.wait_log(lambda r: r[:2] == ("other", "saved")) if r[:2] == ("other", "saved")][-1][2]
        if run.get(dlg, "interval").strip() != "7" or "interval=7 " not in saved:
            fail("after the box: the edit shows %r, and what OK kept says %r" % (run.get(dlg, "interval"), saved))
        # (that OK kept the settings as they stood - POP3 over STARTTLS, so the protocol's own port, 110 -
        #  and the password with them under that server, port and account: a name of the test's own, to forget)
        kept.append(mail_target("127.0.0.1", 110, "bunny"))
    finally:
        run.close()                                  # (each part a run of its own: 20 seconds is all a run has)
    # what is wanting is said, and nothing kept
    run = started(opening, "bunny", "sylph", show="settings")
    try:
        dlg = run.dialog(ja["mail.settings_title"])
        run.put(dlg, "host", "")
        run.ok(dlg)
        if run.answer(ja["mail.box_settings"]) != ja["mail.err_server"]:
            fail("no server: not said so")
        run.put(dlg, "host", "127.0.0.1")
        run.put(dlg, "account", "")
        run.ok(dlg)
        if run.answer(ja["mail.box_settings"]) != ja["mail.err_account"]:
            fail("no account: not said so")
        run.put(dlg, "account", "yk2")
        run.click(dlg, "port_default")
        run.put(dlg, "port", "70000")
        run.ok(dlg)
        if run.answer(ja["mail.box_settings"]) != ja["mail.err_port"]:
            fail("a port out of range: not said so")
        if any(ini_values(run.ini, "mailcheck").get(k) != v for k, v in opening.items()):
            fail("something was kept although a field was wanting: %r" % (ini_values(run.ini, "mailcheck"),))
    finally:
        run.close()
    # the test of the connection: the product trusts the system's store only, so the tests' own
    # certificate is refused - and STARTTLS is not to be had from the clear server
    run = started(opening, "bunny", "sylph", show="settings")
    try:
        dlg = run.dialog(ja["mail.settings_title"])
        run.click(dlg, "port_default")
        run.put(dlg, "host", "localhost")
        run.put(dlg, "port", ports["pop3s"])
        run.select(dlg, "protocol", 0)
        run.select(dlg, "security", 1)                # SSL/TLS
        run.put(dlg, "account", "yk")
        run.put(dlg, "password", "pw")
        run.click(dlg, "test")
        run.wait_log(lambda r: r == ("other", "dialog", "test result=-10"))
        if not run.get(dlg, "status").startswith(ja["mail.cert_error"] + "\n"):
            fail("the test of a certificate the system does not trust says: %r" % run.get(dlg, "status"))
        run.put(dlg, "host", "127.0.0.1")
        run.put(dlg, "port", server.port)
        run.select(dlg, "security", 0)                # STARTTLS, which the clear server refuses
        run.click(dlg, "test")
        run.wait_log(lambda r: r == ("other", "dialog", "test result=-9"))
        if not run.get(dlg, "status").startswith(ja["mail.tls_error"] + "\n"):
            fail("the test of a refused STARTTLS says: %r" % run.get(dlg, "status"))
    finally:
        run.close()
    # OK: the settings to yukikaze.ini, the password to the Credential Manager under the new account's
    # name, and the account before not left behind there
    run = started(opening, "bunny", "sylph", show="settings")
    try:
        dlg = run.dialog(ja["mail.settings_title"])
        run.put(dlg, "host", "127.0.0.1")
        run.put(dlg, "account", "yk2")
        run.click(dlg, "port_default")
        run.put(dlg, "port", "1234")
        run.select(dlg, "protocol", 1)                # IMAP
        run.select(dlg, "security", 0)                # STARTTLS
        run.select(dlg, "sound", 0)
        run.click(dlg, "always")
        run.put(dlg, "password", "s3cret-パス")
        run.put(dlg, "interval", "12")
        run.ok(dlg)
        run.wait_log(lambda r: r == ("other", "dialog", "OK kept (modeless)"))
        ini = ini_values(run.ini, "mailcheck")
        want = {"server": "127.0.0.1", "port": "1234", "protocol": "1", "security": "1", "account": "yk2",
                "interval": "12", "sound": "0", "always": "1", "airframe": "0"}
        if ini != dict(want, **dict((k, ini.get(k)) for k in ("x", "y", "desktopx", "desktopy"))) or None in ini.values():
            fail("what OK kept: %r (wanted %r, the dialog's place, and nothing else - no password)" % (ini, want))
        if "s3cret" in run.log.read_text(encoding="utf-8-sig", errors="replace"):
            fail("the password typed is in the log")
        new = mail_target("127.0.0.1", 1234, "yk2")
        kept.append(new)
        if kept_password(new) != "s3cret-パス" or kept_password(old) is not None:
            fail("the password of the new account is not kept as typed (%r), or the one before is left behind (%r)"
                 % (kept_password(new), kept_password(old)))
        if [r for r in run.records() if r[:2] == ("other", "next")][-1][2] != "check in 10000 ms":
            fail("after OK the next check is not soon: %r" % ([r for r in run.records() if r[:2] == ("other", "next")][-1],))
    finally:
        run.close()
    # no password kept: the hint is not shown, and OK with the field empty is refused
    alone = {"server": "127.0.0.1", "account": "yk", "port": "1", "protocol": "0", "security": "2", "interval": "30"}
    run = MailRun(show="settings", ini=dict(alone))
    try:
        dlg = run.dialog(ja["mail.settings_title"])
        if run.visible(dlg, "hint"):
            fail("the password hint shows where no password is kept")
        run.ok(dlg)
        if run.answer(ja["mail.box_settings"]) != ja["mail.err_password"]:
            fail("no password, and none kept: not said so")
        run.put(dlg, "password", "pw")
        run.cancel(dlg)
        ini = ini_values(run.ini, "mailcheck")
        if (not run.gone(dlg) or any(ini.get(k) != str(v) for k, v in alone.items())
                or kept_password(mail_target("127.0.0.1", 1, "yk")) is not None):
            fail("Cancel kept something, or did not close the dialog: %r" % (ini,))
    finally:
        run.close()
    # the dialog as the menu opens it, modal: Cancel keeps nothing but its place; OK keeps
    alone_target = mail_target("127.0.0.1", 1, "yk")
    for what, ctl_id, typed in (("Cancel", 2, None), ("OK", 1, "pw")):
        run = MailRun(show="settings-modal", ini=dict(alone))
        try:
            dlg = run.dialog(ja["mail.settings_title"])
            if typed:
                run.put(dlg, "password", typed)
            user32.PostMessageW(dlg, WM_COMMAND, ctl_id, 0)
            run.wait_log(lambda r: r == ("other", "dialog", "(modal): result %d" % ctl_id))
            if not run.gone(dlg):
                fail("the modal settings dialog did not close on %s" % what)
            if (kept_password(alone_target) is not None) != bool(typed):
                fail("%s on the modal settings dialog: the password is %s" % (
                    what, "kept" if kept_password(alone_target) is not None else "not kept"))
        finally:
            run.close()
            forget_password(alone_target)
    # a check of the period's still out: the test of the connection says so instead of starting another
    run = started({"server": "127.0.0.1", "port": silent.port, "protocol": "0", "security": "0", "account": "yk",
                   "interval": "30"}, show="settings")
    try:
        dlg = run.dialog(ja["mail.settings_title"])
        run.check()                                  # reaches the silent server, and waits there
        deadline = time.time() + 5
        while time.time() < deadline and not silent.held:
            time.sleep(0.03)
        run.click(dlg, "test")
        if run.get(dlg, "status") != ja["mail.test_busy"]:
            fail("a test asked for while a check is out says: %r" % run.get(dlg, "status"))
    finally:
        run.close()


def mail_flow_legacy(ja, fail, kept):
    """A mailsave.dat of 2003 taken over: the original's own block, as the vectors recorded it writing one -
    the file only read; and files that never were one, left alone."""
    lines = MAIL_DIALOG_FILE.read_text(encoding="ascii").splitlines()
    folder = OUT / "mailcheck" / ("legacy_%d" % (time.time_ns() & 0x7FFFFFFF))
    folder.mkdir(parents=True)
    try:
        good = [line for line in lines if line.startswith("L ") and line.endswith(" = pop.example.jp yukikaze sylph 10 1 0 600000")]
        assert len(good) == 1
        path = folder / "mailsave.dat"
        path.write_bytes(bytes.fromhex(good[0].split()[1]))
        before = path.read_bytes()
        legacy = mail_target("pop.example.jp", 995, "yukikaze")
        kept.append(legacy)
        run = MailRun(show="legacy=" + str(path))
        try:
            run.wait_log(lambda r: r[0] == "other" and r[1] == "imported")
            ini = ini_values(run.ini, "mailcheck")
            want = {"server": "pop.example.jp", "account": "yukikaze", "port": "0", "protocol": "0", "security": "2",
                    "interval": "10", "sound": "1", "airframe": "0"}
            if any(ini.get(k) != v for k, v in want.items()) or kept_password(legacy) != "sylph":
                fail("the mailsave.dat taken over: %r, password %r" % (ini, kept_password(legacy)))
            if path.read_bytes() != before:
                fail("the mailsave.dat was touched")
            if [r for r in run.records() if r[:2] == ("other", "next")][-1][2] != "check in 10000 ms":
                fail("after the import the next check is not soon")
        finally:
            run.close()                              # before its first check: nothing is asked of pop.example.jp
        for number, line in enumerate([l for l in lines if l.startswith("L ") and l is not good[0]]):
            path = folder / ("junk%d.dat" % number)
            path.write_bytes(bytes.fromhex(line.split()[1]))
            run = MailRun(show="legacy=" + str(path))
            try:
                run.wait_log(lambda r: r[0] == "other" and r[1] == "not")
                if "server" in ini_values(run.ini, "mailcheck"):
                    fail("a file that never was a mailsave.dat was taken over: %r" % line[-80:])
            finally:
                run.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)     # this test's scratch, nothing else


# ------------------------------------------------------------------ launcher
WM_DISPLAYCHANGE, TRAY_MESSAGE = 0x007E, 0x8001       # app::kTrayMessage is WM_APP + 1
HTTRANSPARENT, HTCLIENT, HTCAPTION = -1, 1, 2
LAUNCH_FILE = ROOT / "tests" / "golden" / "launcher_frames.txt"
LAUNCH_ACCESSORIES = ("analog", "digital", "calendar", "calculator", "mailcheck", "mascot", "photostand", "wallpaper",
                      "sliding", "rounding")           # how launcher_model names the ten kinds
LAUNCH_LABELS = ("analog", "digital", "calendar", "calculator", "mailcheck", "mascot", "photostand", "wallpaper", "slide",
                 "round")                             # ... and the strings' keys accessory.<label>
LAUNCH_SIZES = ("common.extra_large", "common.large", "common.medium", "common.small")
LAUNCH_CHILD_MS = 6000                                # how long an accessory a test run starts lives
LAUNCH_LINE = re.compile(r"launcher: held=(-?\d+) types=([\d,-]+)$")
LAUNCH_TOOLTIP = re.compile(r"launcher: tooltip (\d+) rect=(-?\d+),(-?\d+),(-?\d+),(-?\d+) text=(.*) \((added|not added)\)$")
LAUNCH_CLICK = re.compile(r"launcher: click button=(\d+) type=(-?\d+) accessory=(\S+) original=(\S*) in (\S*)$")
LAUNCH_NOTHING = re.compile(r"launcher: click button=(\d+) type=(-?\d+) -> nothing")
LAUNCH_COMMAND = re.compile(r"launcher: command (.*)$")
LAUNCH_STARTED = re.compile(r"launcher: started pid=(\d+) accessory=(\S+)$")
LAUNCH_SELECT = re.compile(r"launcher: select button=(\d+) entry=(\d+) type=(\d+)$")
LAUNCH_RECT = r"(-?\d+),(-?\d+),(-?\d+),(-?\d+)"
LAUNCH_DRAG = re.compile(r"launcher: drag from=" + LAUNCH_RECT + " to=" + LAUNCH_RECT + " bounds=" + LAUNCH_RECT + "$")
LAUNCH_DISPLAY = re.compile(r"launcher: display change from=" + LAUNCH_RECT + " to=" + LAUNCH_RECT + " bounds=" + LAUNCH_RECT + "$")
LAUNCH_TRAY = re.compile(r"launcher: tray event=(\d+) raised$")
LAUNCH_PRESS_REFUSED = re.compile(r"launcher: press refused button=(\d+)$")
LAUNCH_POPUP = re.compile(r"popup menu built: (\d+) items")
LAUNCH_DRAGS = re.compile(r"launcher: drags asked: (\d+)$")
_launch_oracle = None
_ti(user32.ClientToScreen, wt.HWND, ctypes.POINTER(RECT))   # (a POINT is laid out as the first two LONGs of a RECT)
_ti(kernel32.OpenProcess, wt.DWORD, wt.BOOL, wt.DWORD)
kernel32.OpenProcess.restype = wt.HANDLE
_ti(kernel32.WaitForSingleObject, wt.HANDLE, wt.DWORD)
_ti(kernel32.TerminateProcess, wt.HANDLE, wt.UINT)
_ti(user32.SetWindowPos, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT)
_ti(user32.MonitorFromRect, ctypes.POINTER(RECT), wt.DWORD)
user32.MonitorFromRect.restype = wt.HANDLE
_ti(kernel32.GetExitCodeProcess, wt.HANDLE, ctypes.POINTER(wt.DWORD))


def launch_vectors():
    """tests/golden/launcher_frames.txt as one dict: size (w, h), buttons [(x, y, w, h, id)], defaults, hits
    [(x, y, r)], menus {button: (first entry, how many entries)}, launches [(button, type, file, folder)],
    places [(x, y, desktop x, desktop y, screen w, screen h, px, py)] - None where the vectors say that
    an ini key is not there - and drags [(l, t, r, b, screen w, screen h, l', t', r', b')]: the rectangle
    the original leaves a dragged launcher at."""
    out = dict(size=None, buttons=[None] * 10, defaults=[None] * 10, hits=[], first={}, launches=[], places=[],
               commands=[], drags=[])
    for line in LAUNCH_FILE.read_text(encoding="ascii").splitlines():
        if not line or line.startswith("#"):
            continue
        t = line.split()
        if t[0] == "T":
            out["size"] = (int(t[1]), int(t[2]))
        elif t[0] == "B":
            out["buttons"][int(t[1])] = tuple(int(v) for v in t[2:7])
        elif t[0] == "Y":
            out["defaults"][int(t[1])] = int(t[2])
        elif t[0] == "C":
            out["commands"].append((int(t[1]), int(t[2]), int(t[3])))
        elif t[0] == "H":
            out["hits"].append((int(t[1]), int(t[2]), int(t[3])))
        elif t[0] == "R":
            button, first = int(t[1]), int(t[3]) - int(t[2])       # the entry checked is the first + the variant
            assert out["first"].get(button, first) == first
            out["first"][button] = first
        elif t[0] == "L":
            out["launches"].append((int(t[1]), int(t[2]), None if t[3] == "-" else t[3], None if t[4] == "-" else t[4]))
        elif t[0] == "W":
            out["drags"].append(tuple(int(v) for v in t[1:7]) + tuple(int(v) for v in t[8:]))
        elif t[0] == "O":
            left, right = line.split(" = ")
            out["places"].append(tuple(None if v == "-" else int(v) for v in left.split()[1:])
                                 + tuple(int(v) for v in right.split()))
    out["menus"] = {button: (first, sum(1 for b, ty, f, _d in out["launches"] if b == button and f is not None and 0 <= ty < 4))
                    for button, first in out["first"].items()}
    # an entry selects a variant where the variant kept is its own number and that is one of the kind's
    # (one kept at 2 may be the entry's own doing or the variant it already had)
    out["selects"] = {(button, menu_id) for button, menu_id, after in out["commands"]
                      if button in out["menus"] and menu_id - out["first"][button] == after < out["menus"][button][1]}
    assert out["size"] and all(out["buttons"]) and all(v is not None for v in out["defaults"]) and len(out["first"]) == 5
    assert len(out["commands"]) == 50 and len(out["launches"]) == 70 and len(out["drags"]) == 1886
    return out


def launch_hit_expectation(v, x, y):
    """What a pixel of the launcher answers to the hit test: HTCLIENT on a button (a child window of the
    original's), HTCAPTION on the rest of its face, HTTRANSPARENT outside - from the vectors' rectangles."""
    for bx, by, bw, bh, _id in v["buttons"]:
        if bx <= x < bx + bw and by <= y < by + bh:
            return HTCLIENT
    w, h = v["size"]
    return HTCAPTION if 0 <= x < w and 0 <= y < h else HTTRANSPARENT


def launch_scale(scale):
    """(numerator, denominator) of a scale the app is started with."""
    return {"1": (1, 1), "1.5": (3, 2), "2": (2, 1)}[str(scale)]


def launch_sized(rect, scale):
    """A logical rectangle (x, y, w, h) as the app scales it: its edges, each through MulDiv."""
    num, den = launch_scale(scale)
    x, y, w, h = rect
    return muldiv(x, num, den), muldiv(y, num, den), muldiv(x + w, num, den), muldiv(y + h, num, den)


def launch_accessory(file):
    """The remake's accessory for an original program of the vectors: its name without .exe, the two
    puzzles' excepted (slide -> sliding, round -> rounding)."""
    stem = file[:-4]
    return {"slide": "sliding", "round": "rounding"}.get(stem, stem)


def launch_oracle():
    """The original LAUNCHER.EXE with its window procedure and its buttons' interpreted by tools/emu.py."""
    global _launch_oracle
    tools_path()
    from emu import LauncherOracle
    if _launch_oracle is None:
        _launch_oracle = LauncherOracle()
    return _launch_oracle


# The three kinds that are not in the archive - wallpaper, sliding puzzle, round puzzle - are shown greyed
# out and take no presses: the remake's own terms (launcher::Greyed, GreyedPixel), nothing the vectors say
LAUNCH_GREYED = (7, 8, 9)
LAUNCH_FACE, LAUNCH_GREY_CONTRAST, LAUNCH_BEVEL = 192, 45, 2


def launcher_greyed(button):
    return button in LAUNCH_GREYED


def launch_grey(red, green, blue):
    """A pixel of a greyed tile's interior: its luminance, kept LAUNCH_GREY_CONTRAST per cent of its distance
    from the button face's colour (the app's rule written again, to compare with)."""
    lum = (77 * red + 151 * green + 28 * blue) >> 8
    return muldiv(lum - LAUNCH_FACE, LAUNCH_GREY_CONTRAST, 100) + LAUNCH_FACE


def launch_reference(held=-1):
    """The ORIGINAL's launcher with button `held` pressed (-1: none): its WM_PAINT and, over it, what each
    of its ten buttons painted itself (WM_DRAWITEM - the one held asked with ODS_SELECTED and ODS_FOCUS
    both, as a click left it) - run by the emulator, the blits applied to the exported bitmaps.  The three
    buttons whose kinds are not in the archive are greyed in the result, and never pressed.
    -> (w, h, rows of (b, g, r, a))."""
    oracle = launch_oracle()
    module = "launcher"
    frame = [[c for c in row] for row in exported_bmp(module, 102)]
    for b in oracle.message(0x000F):
        blit_into(frame, module, b)
    for button, (_id, x, y, _w, _h, _text) in enumerate(oracle.buttons()):
        pressed = 0x11 if button == held and not launcher_greyed(button) else 0
        for b in oracle.draw_item(button, pressed):
            blit_into(frame, module, (x + b.x, y + b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop))
        if launcher_greyed(button):                     # the bevel as it is, the interior in grey
            for fy in range(y + LAUNCH_BEVEL, y + 24 - LAUNCH_BEVEL):
                for fx in range(x + LAUNCH_BEVEL, x + 24 - LAUNCH_BEVEL):
                    red, green, blue = frame[fy][fx]               # (the frame's pixels are (r, g, b))
                    v = launch_grey(red, green, blue)
                    frame[fy][fx] = (v, v, v)
    return frame_rows(frame)


def launch_states(path):
    """The app's account of itself, one dict per composed frame, from its log."""
    states = []
    data = read_shared(path)
    for line in (data.decode("utf-8-sig", "replace").split("\n")[:-1] if data else []):
        m = LAUNCH_LINE.search(line.rstrip("\r"))
        if m:
            states.append({"held": int(m.group(1)), "types": [int(v) for v in m.group(2).split(",")]})
    return states


def process_gone(pid, timeout):
    """Whether the process `pid` has ended within `timeout` seconds (or is gone already)."""
    handle = kernel32.OpenProcess(0x00100000, False, pid)      # SYNCHRONIZE
    if not handle:
        return True
    try:
        return kernel32.WaitForSingleObject(handle, int(timeout * 1000)) == 0
    finally:
        kernel32.CloseHandle(handle)


def process_end(pid):
    """Ends the process `pid` where it still runs (one of the test's own)."""
    handle = kernel32.OpenProcess(0x0001, False, pid)          # PROCESS_TERMINATE
    if handle:
        kernel32.TerminateProcess(handle, 0)
        kernel32.CloseHandle(handle)


class LaunchRun:
    """One launcher on its own private desktop, driven through posted messages.

    scale, lang, pos (None: wherever the launcher opens by its own rule), ini (a dict of [launcher] keys
    written before it starts), extra (more switches).  The window is up and has logged its first account
    of itself when this returns.  With the block over the accessories it started are waited for (they are
    test runs), the process is ended and its scratch folder with it."""

    def __init__(self, scale="1", lang="ja", pos=(100, 100), ini=None, extra=()):
        self.folder = OUT / "launcher" / ("session_%d" % (time.time_ns() & 0x7FFFFFFF))
        (self.folder / "settings").mkdir(parents=True, exist_ok=True)
        self.ini_path = self.folder / "settings" / "yukikaze.ini"
        for key, value in (ini or {}).items():
            assert kernel32.WritePrivateProfileStringW("launcher", key, str(value), str(self.ini_path))
        self.dump, self.log = self.folder / "frame.ykd", self.folder / "settings" / "log-launcher.txt"
        self.scale, self.factor, self.lang = str(scale), float(scale), lang
        args = ["--accessory", "launcher", "--scale", str(scale), "--settings-dir", "settings", "--lang", lang]
        args += ["--pos", "%d,%d" % pos] if pos else []
        self.app = App(args + list(extra) + ["--dump", str(self.dump)], cwd=self.folder)
        try:
            self.hwnd = self.app.wait_windows(1)[0]
            self.frame, self.state = settled(self.dump, lambda: launch_states(self.log))
            assert self.state is not None, "the launcher logged no account of itself"
        except Exception:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        for m in self.child_starts():
            if not process_gone(int(m.group(1)), LAUNCH_CHILD_MS / 1000.0 + 3):
                process_end(int(m.group(1)))
        self.app.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    # ---- what it says
    def lines(self):
        """Its log so far, whole lines only (the line being written has no newline yet)."""
        data = read_shared(self.log)
        return [line.rstrip("\r") for line in data.decode("utf-8-sig", "replace").split("\n")[:-1]] if data else []

    def states(self):
        return launch_states(self.log)

    def wait_log(self, pattern, least=1, timeout=8.0):
        """Waits until at least `least` lines of the log match `pattern`; -> [match]."""
        deadline = time.time() + timeout
        found = []
        while True:
            found = [m for m in (pattern.search(line) for line in self.lines()) if m]
            if len(found) >= least or time.time() >= deadline:
                break
            time.sleep(0.005)
        if len(found) < least:
            raise RuntimeError("the launcher's log has %d line(s) like %s, wanted %d:\n%s" % (
                len(found), pattern.pattern, least, "\n".join("  " + line[:170] for line in self.lines()[-14:])))
        return found

    def menus(self):
        """[[(type, id, state, text)]] of every popup menu the app logged with --show menu, in order."""
        menus, current = [], None
        for line in self.lines():
            if LAUNCH_POPUP.search(line):
                current = []
                menus.append(current)
            else:
                m = re.search(r"type=(0x[0-9a-fA-F]+) id=(\d+) state=(0x[0-9a-fA-F]+) text=\"(.*)\"", line)
                if m and current is not None:
                    current.append((int(m.group(1), 16), int(m.group(2)), int(m.group(3), 16), m.group(4)))
        return menus

    def tooltips(self):
        """[(button, (left, top, right, bottom), text, added)] of the tooltips it made."""
        return [(int(m.group(1)), tuple(int(m.group(k)) for k in range(2, 6)), m.group(6), m.group(7) == "added")
                for m in self.wait_log(LAUNCH_TOOLTIP, 10)]

    def child_starts(self):
        """[match] of every start of an accessory it logged."""
        return [m for m in (LAUNCH_STARTED.search(line) for line in self.lines()) if m]

    def ini(self):
        return ini_values(self.ini_path, "launcher")

    # ---- what it is asked
    def pack(self, x, y):
        """A logical point of the face packed for a mouse message's lParam (client pixels)."""
        return ((int(round(y * self.factor)) & 0xFFFF) << 16) | (int(round(x * self.factor)) & 0xFFFF)

    def post(self, msg, x, y, wparam=0):
        user32.PostMessageW(self.hwnd, msg, wparam, self.pack(x, y))

    def centre(self, button):
        """The middle of button `button`, logical pixels (the vectors' rectangles)."""
        _id, x, y, w, h, _text = launch_oracle().buttons()[button]
        return x + w / 2.0, y + h / 2.0

    def settle(self, held):
        """(frame, state) once button `held` is the one held (-1: none) and nothing new came for a moment."""
        before = len(self.states())
        return settled(self.dump, lambda: self.states(), lambda s: s["held"] == held, least=before + 1)

    def click(self, button):
        """The left button pressed on button `button` and let go on it; -> (frame, state) once it is let go."""
        x, y = self.centre(button)
        self.post(WM_LBUTTONDOWN, x, y, 1)
        self.settle(button)
        self.post(WM_LBUTTONUP, x, y)
        return self.settle(-1)

    def context(self, x, y):
        """A right click at a logical point of the face: WM_CONTEXTMENU with the screen point; -> the menu
        it opened, as logged with --show menu (None where none is logged in time)."""
        before = len(self.menus())
        rc = RECT()
        rc.left, rc.top = int(round(x * self.factor)), int(round(y * self.factor))
        user32.ClientToScreen(self.hwnd, ctypes.byref(rc))
        user32.PostMessageW(self.hwnd, WM_CONTEXTMENU, self.hwnd, ((rc.top & 0xFFFF) << 16) | (rc.left & 0xFFFF))
        deadline = time.time() + 3
        while len(self.menus()) <= before and time.time() < deadline:
            time.sleep(0.03)
        return self.menus()[before] if len(self.menus()) > before else None

    def command(self, menu_id):
        user32.PostMessageW(self.hwnd, WM_COMMAND, menu_id, 0)

    def rect(self):
        rc = RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(rc))
        return rc.left, rc.top, rc.right, rc.bottom

    def wait_rect(self, want, timeout=1.0):
        """Its rectangle once it is `want` - or wherever it is when `timeout` is over (the app logs what it
        is about to do before it has done it)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            got = self.rect()
            if got == tuple(want):
                return got
            time.sleep(0.005)
        return self.rect()

    def move(self, left, top):
        user32.SetWindowPos(self.hwnd, None, left, top, 0, 0, 0x0001 | 0x0004 | 0x0010)   # NOSIZE | NOZORDER | NOACTIVATE

    def hit(self, x, y):
        """WM_NCHITTEST at a client point (physical pixels); -> the app's answer, signed.  (A 32-bit process
        fills the low half of the answer only: the rest of the slot is whatever was in it.)"""
        rc = RECT()
        rc.left, rc.top = x, y
        user32.ClientToScreen(self.hwnd, ctypes.byref(rc))
        result = ctypes.c_size_t()
        user32.SendMessageTimeoutW(self.hwnd, 0x0084, 0, ((rc.top & 0xFFFF) << 16) | (rc.left & 0xFFFF), 2, 1000,
                                   ctypes.byref(result))
        low = result.value & 0xFFFFFFFF
        return low - 0x100000000 if low > 0x7FFFFFFF else low

    def display_change(self):
        """WM_DISPLAYCHANGE, as the system sends it on a new resolution (lParam = 1920 x 1080); -> (from,
        to, bounds) as the app logged them."""
        before = len(self.wait_log(LAUNCH_DISPLAY, 0))
        user32.PostMessageW(self.hwnd, WM_DISPLAYCHANGE, 32, (1080 << 16) | 1920)
        m = self.wait_log(LAUNCH_DISPLAY, before + 1)[before]
        return tuple(int(v) for v in m.groups()[:4]), tuple(int(v) for v in m.groups()[4:8]), tuple(
            int(v) for v in m.groups()[8:])

    # ---- its message box
    def dialogs(self):
        return [h for h in windows_of(self.app.desk, self.app.proc.pid) if describe(h)[0] == "#32770"]

    def dialog(self, timeout=8.0):
        """Waits for one of the app's dialog boxes; -> its window."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.dialogs():
                return self.dialogs()[0]
            time.sleep(0.03)
        raise RuntimeError("no dialog box appeared")

    def dialog_text(self, hwnd):
        """What a dialog box says: its static controls' texts."""
        out = []
        user32.EnumChildWindows(hwnd, WNDENUMPROC(lambda h, _: (out.append(describe(h)) or True)), 0)
        return " ".join(title for cls, title, _size in out if cls == "Static" and title)

    def answer(self, hwnd, ctl_id=1):
        """Ends a dialog box with the button `ctl_id`; -> whether it went."""
        user32.PostMessageW(hwnd, WM_COMMAND, ctl_id, 0)
        deadline = time.time() + 5
        while time.time() < deadline:
            if not user32.IsWindow(hwnd):
                return True
            time.sleep(0.03)
        return False


def launch_menu_expectation(v, texts, types, button):
    """The popup menu a right click on `button` opens, as the remake logs it: its kind's variants with the
    radio mark on the one selected (the clocks: the four sizes; the others: large and small) - or, for a
    button without a menu, the face's EXIT."""
    if button in v["menus"]:
        first, count = v["menus"][button]
        names = LAUNCH_SIZES if count == 4 else (LAUNCH_SIZES[1], LAUNCH_SIZES[3])
        return [(0x0200, first + k, 0x8 if k == types[button] else 0, texts[key]) for k, key in enumerate(names)]
    return [(0x0000, 40001, 0, texts["common.exit"])]


def launch_tooltips_expectation(v, lang, scale):
    """The tooltips the launcher logs at a scale: one per button, over that button as the app scales it."""
    texts = strings(lang)
    return [(b, launch_sized((x, y, w, h), scale), texts["accessory." + LAUNCH_LABELS[b]], True)
            for b, (x, y, w, h, _id) in enumerate(v["buttons"])]


def launch_on_monitor(left, top, right, bottom):
    return bool(user32.MonitorFromRect(ctypes.byref(RECT(left, top, right, bottom)), 0))   # MONITOR_DEFAULTTONULL


@register("launch_exact")
def case_launch_exact(_):
    """The launcher against the original LAUNCHER.EXE.

    1. Its face, button by button: none held, and each of the ten held - against the original's window
       (its WM_PAINT and what each of its buttons painted itself, run by the emulator), pixel for pixel;
       and held through the mouse: pressed on the button, let go off it, which is no click.  The three
       buttons whose kinds are not in the archive are greyed (the original's tiles, their interior in grey
       by a rule of the remake's own) and take no press.
    2. The shape of its window: every pixel's hit test, against the buttons the original made.
    3. At 150 % and 200 %: the right size, the tooltips over the right places, and a button held
       changing nothing outside that button.
    4. What [launcher] says is what it starts with; every menu, entry by entry, as the vectors recorded
       it (50 entries through the real window); a choice saved and read back at the next start; a kind
       with no such variant starting nothing; the tray icon's messages; EXIT closing it.
    5. Where it opens, by the original's rule, on this screen.
    Needs the originals + unicorn.  Returns the number of mismatches (0 = pass)."""
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print("SKIP launch_exact: unicorn not available")
        return 0
    if not (ROOT / "extracted" / "YUKIKAZE" / "LAUNCHER.EXE").exists():
        print("SKIP launch_exact: originals not available")
        return 0
    v = launch_vectors()
    bad = frames = hits = 0
    w, h = v["size"]
    assert all(launch_hit_expectation(v, x, y) == r for x, y, r in v["hits"])
    refs = {held: launch_reference(held) for held in (-1,) + tuple(range(10))}
    assert (refs[-1][0], refs[-1][1]) == (w, h)
    # 1. the face, button by button, held through the mouse and let go off it
    with LaunchRun() as run:
        shots = [(run.frame, run.state, -1, "nothing held")]
        for button in range(10):
            x, y = run.centre(button)
            run.post(WM_LBUTTONDOWN, x, y, 1)
            if launcher_greyed(button):
                # greyed: the press is swallowed - no account of a frame says it is held, the frame is the one at rest
                before = len(run.states())
                time.sleep(0.3)
                frame, state = settled(run.dump, lambda: run.states())
                if any(s["held"] == button for s in run.states()[before:]):
                    print("MISMATCH launcher: button %d is greyed, and yet it was held" % button)
                    bad += 1
                shots.append((frame, state, -1, "button %d, greyed: pressed, and nothing happens" % button))
                run.post(WM_LBUTTONUP, x, y)
                time.sleep(0.05)
                continue
            shots.append(run.settle(button) + (button, "button %d held" % button))
            run.post(WM_MOUSEMOVE, 12, 29)                  # off the button, onto the face
            shots.append(run.settle(-1) + (-1, "button %d, the cursor off it" % button))
            run.post(WM_LBUTTONUP, 12, 29)
            shots.append(run.settle(-1) + (-1, "button %d, let go off it" % button))
        for frame, state, held, what in shots:
            frames += 1
            rw, rh, rows = refs[held]
            bad += compare_frame(frame, rw, rh, rows, "launcher, %s" % what)
            if state is None or state["held"] != held or state["types"] != v["defaults"]:
                print("MISMATCH launcher, %s: the app says %s (wanted held %d, types %s)" % (what, state, held, v["defaults"]))
                bad += 1
        started = run.wait_log(LAUNCH_CLICK, 0) + run.wait_log(LAUNCH_NOTHING, 0) + run.child_starts()
        if started:
            print("MISMATCH launcher: letting a button go off it did something: %s" % [m.group(0) for m in started])
            bad += 1
        # 2. the shape of its window: every pixel, and one around
        wrong = [(x, y) for y in range(-1, h + 1) for x in range(-1, w + 1) if run.hit(x, y) != launch_hit_expectation(v, x, y)]
        hits += (h + 2) * (w + 2)
        if wrong:
            print("MISMATCH launcher: %d of %d hit tests differ, first at %s" % (len(wrong), (h + 2) * (w + 2), wrong[0]))
            bad += 1
        tips = run.tooltips()
        if tips != launch_tooltips_expectation(v, "ja", "1"):
            print("MISMATCH launcher: the tooltips are %s" % (tips,))
            bad += 1
    tile_differs = {held: refs[held][2] != refs[-1][2] for held in range(10)}    # its pressed tile is another one
    # 3. 150 % and 200 %
    for scale in ("1.5", "2"):
        with LaunchRun(scale=scale) as run:
            base = run.frame.bgra()
            assert (run.frame.w, run.frame.h) == (muldiv(w, *launch_scale(scale)), muldiv(h, *launch_scale(scale))), \
                (run.frame.w, run.frame.h, scale)
            tips = run.tooltips()
            if tips != launch_tooltips_expectation(v, "ja", scale):
                print("MISMATCH launcher at %s: the tooltips are %s" % (scale, tips))
                bad += 1
        fw, fh = muldiv(w, *launch_scale(scale)), muldiv(h, *launch_scale(scale))
        # a greyed button takes no press, not even from "--show press=": said so, and the frame is the one at rest
        with LaunchRun(scale=scale, extra=["--show", "press=9"]) as run:
            refused = (run.frame.bgra() == base, run.state["held"], run.wait_log(LAUNCH_PRESS_REFUSED, 1)[-1].group(1))
        frames += 1
        if refused != (True, -1, "9"):
            print("MISMATCH launcher at %s: --show press=9, a greyed button: frame as at rest %s, held %s, refused %s" % (
                scale, refused[0], refused[1], refused[2]))
            bad += 1
        for button in (0, 4, 5, 6):
            with LaunchRun(scale=scale, extra=["--show", "press=%d" % button]) as run:
                got = run.frame.bgra()
                held_state = run.state
            frames += 1
            if (run.frame.w, run.frame.h) != (fw, fh) or held_state["held"] != button:
                print("MISMATCH launcher at %s: button %d held gives %dx%d, %s" % (scale, button, run.frame.w, run.frame.h, held_state))
                bad += 1
            bx, by, bwid, bhei, _id = v["buttons"][button]
            left, top, right, bottom = launch_sized((bx, by, bwid, bhei), scale)
            # (the face is resampled as a whole: the filter's reach makes a held tile bleed a few pixels
            # past its button - three at the most here, measured - nothing may differ further out)
            margin = int(2 * float(scale)) + 2
            in_band = lambda x, y: left - margin <= x < right + margin and top - margin <= y < bottom + margin
            outside = sum(1 for y in range(fh) for x in range(fw)
                          if not in_band(x, y) and got[(y * fw + x) * 4:(y * fw + x) * 4 + 4] != base[(y * fw + x) * 4:(y * fw + x) * 4 + 4])
            inside = sum(1 for y in range(top, bottom) for x in range(left, right)
                         if got[(y * fw + x) * 4:(y * fw + x) * 4 + 4] == base[(y * fw + x) * 4:(y * fw + x) * 4 + 4])
            if outside or (tile_differs[button] and inside == (right - left) * (bottom - top)):
                print("MISMATCH launcher at %s: button %d held differs at %d pixels outside its neighbourhood, "
                      "and looks unchanged at %d inside" % (scale, button, outside, inside))
                bad += 1
    # 4. what [launcher] says; every menu; every entry through the real window
    types = [3, 1, 1, 1, 0, 0, 1, 0, 0, 0]
    texts = strings("ja")
    with LaunchRun(ini=dict(("type%d" % i, t) for i, t in enumerate(types) if t != v["defaults"][i]), extra=["--show", "menu"]) as run:
        if run.state["types"] != types:
            print("MISMATCH launcher: it starts with %s, the ini says %s" % (run.state["types"], types))
            bad += 1
        for button in range(10):
            menu = run.context(*run.centre(button))
            if menu != launch_menu_expectation(v, texts, types, button):
                print("MISMATCH launcher: the menu over button %d is %s" % (button, menu))
                bad += 1
        # The tray icon's messages: a right click there opens the face's menu, wherever the icon sits -
        # over a button too (the remake follows the system: the menu on the button's release; the original
        # opened its menus on the press); a click on it raises the launcher
        menu = None
        before = len(run.menus())
        user32.PostMessageW(run.hwnd, TRAY_MESSAGE, run.pack(37, 17), 0x0205)       # WM_RBUTTONUP, over button 0
        deadline = time.time() + 3
        while len(run.menus()) <= before and time.time() < deadline:
            time.sleep(0.03)
        menu = run.menus()[before] if len(run.menus()) > before else None
        if menu != [(0x0000, 40001, 0, texts["common.exit"])]:
            print("MISMATCH launcher: the tray icon's right click gives %s" % (menu,))
            bad += 1
        n = len(run.wait_log(LAUNCH_TRAY, 0))
        user32.PostMessageW(run.hwnd, TRAY_MESSAGE, run.pack(37, 17), 0x0400)       # NIN_SELECT: a click on the icon
        if len(run.wait_log(LAUNCH_TRAY, n + 1)) != n + 1:
            print("MISMATCH launcher: a click on the tray icon was not answered")
            bad += 1
        # EXIT closes it
        if run.context(12, 29) != [(0x0000, 40001, 0, texts["common.exit"])]:
            print("MISMATCH launcher: the menu over the face is not EXIT")
            bad += 1
        run.command(40001)
        if run.app.proc.wait(timeout=6) != 0:
            print("MISMATCH launcher: EXIT ended it with %s" % run.app.proc.returncode)
            bad += 1
    # Every entry of every menu through the real window, as the vectors recorded it from the original's
    # button procedures.  (A choice re-renders nothing, so what the app keeps is read from the lines it
    # logs as it chooses and from the ini - not from the account of a frame, which stays the last one's.)
    entries = 0
    for button, (first, count) in sorted(v["menus"].items()):
        saved = None
        with LaunchRun(ini={"type%d" % button: 2}, extra=["--show", "menu"]) as run:   # as the vectors: variant 2 selected
            shown = run.state["types"]
            # (40001 is left out: to the original's button procedure it did nothing, but it is EXIT to a window)
            for menu_id in range(40002, 40011):
                if run.context(*run.centre(button)) != launch_menu_expectation(v, texts, shown, button):
                    print("MISMATCH launcher: button %d, the menu before entry %d is not as recorded" % (button, menu_id))
                    bad += 1
                ini_before = run.ini()
                chosen = [m.group(0) for m in (LAUNCH_SELECT.search(line) for line in run.lines()) if m]
                selects = (button, menu_id) in v["selects"]
                want = menu_id - first if selects else shown[button]
                run.command(menu_id)
                if selects:
                    m = run.wait_log(LAUNCH_SELECT, len(chosen) + 1)[-1]
                    if tuple(int(m.group(k)) for k in range(1, 4)) != (button, menu_id, want):
                        print("MISMATCH launcher: button %d, entry %d: the app logs %s" % (button, menu_id, m.group(0)))
                        bad += 1
                else:
                    time.sleep(0.3)                                        # nothing is to come
                later = [line for line in run.lines() if LAUNCH_SELECT.search(line)]
                if len(later) != len(chosen) + (1 if selects else 0) \
                        or run.ini() != (dict(ini_before, **{"type%d" % button: str(want)}) if selects else ini_before):
                    print("MISMATCH launcher: button %d, entry %d: the ini is %s, %d choice(s) logged; wanted variant %s" % (
                        button, menu_id, run.ini(), len(later) - len(chosen), want))
                    bad += 1
                shown[button] = want
                entries += 1
            saved = run.ini()
        with LaunchRun(ini=saved) as run:                   # the variant chosen last is the one it starts with
            if str(run.state["types"][button]) != saved["type%d" % button] or run.state["types"][button] != shown[button]:
                print("MISMATCH launcher: button %d starts with %s, the ini says %s, %d was chosen last" % (
                    button, run.state["types"], saved, shown[button]))
                bad += 1
    # a kind with no such variant: nothing starts
    with LaunchRun(ini={"type6": 5}) as run:
        run.click(6)
        if len(run.wait_log(LAUNCH_NOTHING)) != 1 or run.child_starts() or run.state["types"][6] != 5:
            print("MISMATCH launcher: photo stand with variant 5: %s" % ([line for line in run.lines() if "launcher: " in line])[-3:])
            bad += 1
    # 5. where it opens on this screen: the saved place while the screen is as large as when it was saved
    #    (and the window on a monitor - the remake does not open it on a screen that is gone), the middle
    #    of the screen otherwise
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    centred = [(px, py) for x, _y, _dx, _dy, pw, ph, px, py in v["places"] if x is None and (pw, ph) == (sw, sh)]
    assert centred, "the vectors have no opening place for this screen (%dx%d)" % (sw, sh)
    seen = set()
    for x, y, dx, dy, pw, ph, px, py in v["places"]:
        if (pw, ph) != (sw, sh) or (x, y, dx, dy) in seen:
            continue
        seen.add((x, y, dx, dy))
        ini = {} if x is None else {"x": x, "y": y, "desktopx": dx, "desktopy": dy}
        with LaunchRun(pos=None, ini=ini) as run:
            left, top, right, bottom = run.rect()
        same_screen = x is not None and (dx, dy) == (sw, sh)
        want = (px, py) if same_screen and launch_on_monitor(px, py, px + w, py + h) else centred[0]
        frames += 1
        if (left, top, right, bottom) != want + (want[0] + w, want[1] + h):
            print("MISMATCH launcher: opening with %s opens at %s, wanted %s" % (ini, (left, top, right, bottom), want))
            bad += 1
    print("launch_exact: %d frames, %d hit tests, %d menu entries, %d opening places, %d mismatch(es)" % (
        frames, hits, entries, len(seen), bad))
    return bad


def launch_program(v, button, type_):
    """(file, folder) the vectors say the original started for button `button` with variant `type_`;
    (None, None) where it started nothing."""
    return next(((f, d) for b, t, f, d in v["launches"] if b == button and t == type_), (None, None))


def process_exit_code(pid, timeout):
    """The exit code of the process `pid` once it has ended within `timeout` seconds; None where it is
    gone already or did not end."""
    handle = kernel32.OpenProcess(0x00100000 | 0x1000, False, pid)     # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        if kernel32.WaitForSingleObject(handle, int(timeout * 1000)) != 0:
            return None
        code = wt.DWORD()
        return code.value if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) else None
    finally:
        kernel32.CloseHandle(handle)


def launch_child_window(run, pid, timeout=5.0):
    """Waits until the process `pid` has a window of its own on the run's desktop; -> whether it has."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if windows_of(run.app.desk, pid):
            return True
        time.sleep(0.03)
    return False


def launch_child_log(run, name, timeout=6.0):
    """The log an accessory started by the launcher wrote, once it has created its window (its line
    'after OnCreated') or `timeout` is over; '' where there is none."""
    path = run.folder / "settings" / ("log-%s.txt" % name)
    deadline = time.time() + timeout
    text = ""
    while True:
        data = read_shared(path)
        text = data.decode("utf-8-sig", "replace") if data else ""
        if "after OnCreated" in text or time.time() >= deadline:
            return text
        time.sleep(0.05)


def launch_desktop():
    """(x, y, width, height) of the virtual screen: every monitor there is."""
    return (user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),     # SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN
            user32.GetSystemMetrics(78), user32.GetSystemMetrics(79))     # SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN


@register("launch_flow")
def case_launch_flow(_):
    """The launcher doing what it is for, on its private desktop.

    1. A click on each of the seven kinds that are in the archive starts that accessory - a second
       Yukikaze.exe, on the same desktop, with the launcher's language, settings folder and log - which
       shows itself, logs where it is, and ends by itself (a test run only ever starts test runs).
    2. What starts follows the variant chosen in the menu.
    3. The wallpaper and the two puzzles, which are not in the archive: their buttons are greyed out, and a
       press on one does nothing - no click logged, nothing started, no box.
    4. Dragged: the rectangle the system proposes (WM_MOVING) is left where the original's rule leaves
       it, on this screen - every drag of the vectors through the real window.  Told that the display
       changed, a launcher put wherever the vectors put one is brought where a drag could have left it
       (the original did nothing there: one left off every screen stayed lost).
    Returns the number of mismatches (0 = pass)."""
    v = launch_vectors()
    bad = starts = 0
    exe = str(EXE)
    # 1. the seven kinds that are in the archive  (menus are logged, not opened: opened, one would block
    #    the app's thread for good on a private desktop)
    with LaunchRun(extra=["--show", "menu"]) as run:
        desk = run.app.name
        started = []
        for button in range(7):
            type_ = run.state["types"][button]
            file, folder = launch_program(v, button, type_)
            name = launch_accessory(file)
            before = len(run.child_starts())
            run.click(button)
            m = run.wait_log(LAUNCH_STARTED, before + 1)[-1]
            click = run.wait_log(LAUNCH_CLICK, before + 1)[-1]
            command = run.wait_log(LAUNCH_COMMAND, before + 1)[-1].group(1)
            pid, got = int(m.group(1)), m.group(2)
            starts += 1
            if (pid, got) != (pid, name) or tuple(click.group(k) for k in (1, 2, 3, 4, 5)) != (
                    str(button), str(type_), name, file, folder):
                print("MISMATCH launcher: button %d (variant %d): the app logs %s / %s; wanted %s, the original's %s in %s" % (
                    button, type_, click.group(0), m.group(0), name, file, folder))
                bad += 1
            head = '"%s" --accessory %s ' % (exe, name)
            wanted = [command.startswith(head), " --lang ja " in command + " ", ' --settings-dir "%s" ' % (run.folder / "settings") in command + " ",
                      " --desktop %s " % desk in command + " ", " --log " in command + " ", command.endswith(" --quit-after %d" % LAUNCH_CHILD_MS)]
            if not all(wanted):
                print("MISMATCH launcher: button %d starts it with %r" % (button, command))
                bad += 1
            shown = launch_child_window(run, pid) if name != "mailcheck" else True   # (the mail checker's window hides at rest)
            started.append((button, name, pid, shown))
        for button, name, pid, shown in started:
            code = process_exit_code(pid, LAUNCH_CHILD_MS / 1000.0 + 5)
            log = launch_child_log(run, name)
            if code != 0 or not shown or "accessory=%s " % name not in log or "desktop=%s" % desk not in log \
                    or "lang=ja" not in log:
                print("MISMATCH launcher: %s ended with %s, shown %s, logged %s" % (
                    name, code, shown, [line[13:] for line in log.splitlines()[:4]]))
                bad += 1
        # 2. the variant chosen in the menu is the one that starts
        first, _count = v["menus"][2]
        if run.context(*run.centre(2)) != launch_menu_expectation(v, strings("ja"), run.state["types"], 2):
            print("MISMATCH launcher: the calendar's menu before choosing is not as recorded")
            bad += 1
        run.command(first + 1)
        chosen = [line for line in run.lines() if LAUNCH_SELECT.search(line)]
        run.wait_log(LAUNCH_SELECT, len(chosen) + 1)
        before = len(run.child_starts())
        run.click(2)
        m = run.wait_log(LAUNCH_STARTED, before + 1)[-1]
        starts += 1
        pid = int(m.group(1))
        if m.group(2) != "calendar2" or launch_program(v, 2, 1)[0] != "calendar2.exe":
            print("MISMATCH launcher: calendar with 'small' chosen starts %s" % m.group(2))
            bad += 1
        elif process_exit_code(pid, LAUNCH_CHILD_MS / 1000.0 + 5) != 0:
            print("MISMATCH launcher: calendar2 did not end by itself")
            bad += 1
    # 3. the kinds that are not in the archive: their buttons are greyed, and a press on one does nothing -
    #    no click logged, nothing started, no box, the frame as it was at rest
    presses = 0
    with LaunchRun() as run:
        rest = run.frame.bgra()
        for button in LAUNCH_GREYED:
            run.post(WM_LBUTTONDOWN, *run.centre(button), wparam=1)
            time.sleep(0.3)
            run.post(WM_LBUTTONUP, *run.centre(button))
            time.sleep(0.2)
            frame, state = settled(run.dump, lambda: run.states())
            presses += 1
            did = [line for line in run.lines() if LAUNCH_CLICK.search(line) or LAUNCH_NOTHING.search(line)]
            if frame.bgra() != rest or state["held"] != -1 or did or run.child_starts() or run.dialogs():
                print("MISMATCH launcher: button %d, greyed: a press did something - held %s, %s, %d started, %d boxes" % (
                    button, state["held"], did[-1][-90:] if did else "nothing of a click logged", len(run.child_starts()),
                    len(run.dialogs())))
                bad += 1
    # 4. the drag rule, through the real window
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    dx, dy, dw, dh = launch_desktop()
    desktop = (dx, dy, dx + dw, dy + dh)
    # (the vectors were recorded on single screens: on a desktop of several the app's bounds are not the
    # vectors', and only the rule's promise is checked - the size kept, the rectangle inside the desktop)
    one_screen = desktop == (0, 0, sw, sh)
    if not one_screen:
        print("NOTE launch_flow: the desktop is %s, not the one screen of %dx%d the vectors were recorded on: "
              "the drags are checked against the rule's promise only" % (desktop, sw, sh))
    where = [i for i, d in enumerate(v["drags"]) if d[4:6] == (sw, sh)]
    assert where, "the vectors have no drag lines for this screen (%dx%d)" % (sw, sh)

    def kept(got, want, size):
        """The vectors' answer - or, on a desktop of several, the same size inside the desktop."""
        if one_screen:
            return got == want
        return (got[2] - got[0], got[3] - got[1]) == size and dx <= got[0] and dy <= got[1] \
            and got[2] <= dx + dw and got[3] <= dy + dh

    wrong = 0
    # dragged: the window is asked from inside ("--show moving=<the vectors>": the system does not carry
    # WM_MOVING between processes), every drag line of the vectors, the i-th answer to the i-th line
    with LaunchRun(extra=["--show", "moving=" + str(LAUNCH_FILE)]) as run:
        answers = run.wait_log(LAUNCH_DRAG, len(v["drags"]))
        asked = int(run.wait_log(LAUNCH_DRAGS, 1)[-1].group(1))
        if asked != len(v["drags"]) or len(answers) != len(v["drags"]):
            print("MISMATCH launcher: the window was asked %d drags and answered %d; the vectors have %d" % (
                asked, len(answers), len(v["drags"])))
            bad += 1
        else:
            for i in where:
                l, t, r, b, _pw, _ph, wl, wt, wr, wb = v["drags"][i]
                got = tuple(int(x) for x in answers[i].groups()[4:8])
                bounds = tuple(int(x) for x in answers[i].groups()[8:])
                if (one_screen and bounds != desktop) or not kept(got, (wl, wt, wr, wb), (r - l, b - t)):
                    wrong += 1
                    if wrong <= 8:
                        print("MISMATCH launcher: dragged from %s gives %s, bounds %s; wanted %s" % (
                            (l, t, r, b), got, bounds, (wl, wt, wr, wb)))
    with LaunchRun() as run:                       # told the display changed, wherever the vectors put one
        for i in where:
            l, t, r, b, _pw, _ph, wl, wt, wr, wb = v["drags"][i]
            run.move(l, t)
            before, to, bounds = run.display_change()
            after = run.wait_rect(to)
            if before != (l, t, r, b) or to != (wl, wt, wr, wb) or (one_screen and bounds != desktop) \
                    or not kept(after, (wl, wt, wr, wb), (r - l, b - t)):
                wrong += 1
                if wrong <= 8:
                    print("MISMATCH launcher: a display change with it at %s: it says %s -> %s, bounds %s, "
                          "and it is at %s; wanted %s" % ((l, t, r, b), before, to, bounds, after, (wl, wt, wr, wb)))
    if wrong > 8:
        print("  ... %d wrong in all" % wrong)
    bad += wrong
    print("launch_flow: %d starts, %d presses on greyed buttons, %d drags, %d display changes, %d mismatch(es)" % (
        starts, presses, len(where), len(where), bad))
    return bad


def launch_tooltip_showing(run, timeout=2.0):
    """Waits for a tooltip window of the app's that is showing on the run's desktop; -> it, or None."""
    found = []

    def cb(hwnd, _):
        owner = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == run.app.proc.pid and user32.IsWindowVisible(hwnd) and describe(hwnd)[0] == "tooltips_class32":
            found.append(hwnd)
        return True

    deadline = time.time() + timeout
    while time.time() < deadline and not found:
        user32.EnumDesktopWindows(run.app.desk, WNDENUMPROC(cb), 0)
        time.sleep(0.05)
    return found[0] if found else None


@register("launch_shots")
def case_launch_shots(_):
    """The launcher as the system shows it.

    1. Its face with nothing held and with each of the ten buttons held (pressed on it, let go off it: no
       accessory is started), magnified - and the window itself as PrintWindow gives it.  The three greyed
       buttons are pressed too: nothing changes.
    2. At 150 % and 200 %.
    3. In each language: the three menus - EXIT on the face, the clocks' four sizes, large and small - as
       text panels (a popup cannot open on a private desktop), each compared with what the vectors and the
       strings say; and the ten tooltips' texts, compared the same way.
    4. The three buttons whose kinds are not in the archive, greyed out, next to a live one.
    5. A tooltip of the system's own, asked for by moving the mouse over a button by message: whether one
       shows on a private desktop is said in the output either way.
    Returns the number of mismatches (0 = pass)."""
    v = launch_vectors()
    folder = OUT / "launcher"
    folder.mkdir(parents=True, exist_ok=True)
    bad = 0
    texts = {lang: strings(lang) for lang in ("ja", "zh", "en")}
    names = texts["ja"]

    def around(frame, button, factor=4):
        bx, by, _bw, _bh, _id = v["buttons"][button]
        return zoom(frame, bx - 18, by - 18, 60, 60, factor)

    # 1. the face, button by button
    items = []
    with LaunchRun() as run:
        items.append(("the composed frame, x3", zoom(run.frame, 0, 0, run.frame.w, run.frame.h, 3)))
        shown = capture_printwindow(run.hwnd, 0x00E8E8E8)
        items.append(("the window as PrintWindow gives it, x3", zoom(shown, 0, 0, shown.w, shown.h, 3)))
        for button in range(10):
            run.post(WM_LBUTTONDOWN, *run.centre(button), wparam=1)
            if launcher_greyed(button):
                time.sleep(0.3)                              # nothing is to come: the frame is the one at rest
                frame, _state = settled(run.dump, lambda: run.states())
                caption = "button %d, greyed out, pressed: %s" % (button, names["accessory." + LAUNCH_LABELS[button]])
            else:
                frame, _state = run.settle(button)
                caption = "button %d held: %s" % (button, names["accessory." + LAUNCH_LABELS[button]])
            run.post(WM_MOUSEMOVE, 12, 29)                   # off the button: let go there is no click
            run.post(WM_LBUTTONUP, 12, 29)
            if launcher_greyed(button):
                time.sleep(0.05)
            else:
                run.settle(-1)
            items.append((caption, around(frame, button)))
        if run.child_starts():
            print("MISMATCH launcher: a button let go off it started %s" % [m.group(0) for m in run.child_starts()])
            bad += 1
    sheet(items, folder / "held.png", columns=4, cell=(500, 270),
          title="the launcher: its frame, the window as the system gives it, and each button pressed (60 x 60 around the button, x4)")
    # 2. at 150 % and 200 %
    items = []
    for scale, factor in (("1.5", 3), ("2", 2)):
        with LaunchRun(scale=scale) as run:
            items.append(("at %s: %dx%d, x%d" % (scale, run.frame.w, run.frame.h, factor),
                          zoom(run.frame, 0, 0, run.frame.w, run.frame.h, factor)))
    sheet(items, folder / "scales.png", columns=2, cell=(710, 310),
          title="what a monitor at 150 % and at 200 % shows (the face is resampled whole)")
    # 3. the menus and the tooltips, language by language (a variant other than the default chosen on two
    #    buttons, to see the radio mark where the choice put it)
    for lang in ("ja", "zh", "en"):
        lines = []
        with LaunchRun(lang=lang, ini={"type0": 1, "type2": 1}, extra=["--show", "menu"]) as run:
            types = run.state["types"]
            if types[0] != 1 or types[2] != 1:
                print("MISMATCH launcher (%s): it starts with %s, the ini chose 1 for buttons 0 and 2" % (lang, types))
                bad += 1
            tips = run.tooltips()
            if tips != launch_tooltips_expectation(v, lang, "1"):
                print("MISMATCH launcher (%s): the tooltips are %s" % (lang, tips))
                bad += 1
            for button in (-1, 0, 2):
                what = ("right click on the face" if button < 0 else
                        "right click on button %d (%s), variant %d selected" % (button, tips[button][2], types[button]))
                menu = run.context(12, 29) if button < 0 else run.context(*run.centre(button))
                if menu != launch_menu_expectation(v, texts[lang], types, button):
                    print("MISMATCH launcher (%s): the menu over button %d is %s" % (lang, button, menu))
                    bad += 1
                lines.append(what + ":")
                for kind, menu_id, state, text in menu or []:
                    lines.append("      %-5s id=%-6d %s %s" % ("radio" if kind == 0x0200 else "item", menu_id,
                                                             "(o)" if state & 8 else "   ", text))
            lines.append("the tooltips (one per button):")
            lines += ["      %2d  %s" % (button, text) for button, _rect, text, _added in tips]
        save_png(folder / ("menu_%s.png" % lang), text_surface(lines, width=640))
    # 4. the three kinds that are not in the archive: greyed out, next to a live button for comparison
    with LaunchRun() as run:
        items = [("button 6, live: " + names["accessory.photostand"], around(run.frame, 6, 5))]
        items += [("button %d, greyed out: %s" % (button, names["accessory." + LAUNCH_LABELS[button]]), around(run.frame, button, 5))
                  for button in LAUNCH_GREYED]
    sheet(items, folder / "greyed.png", columns=4, cell=(340, 340),
          title="the kinds that are not in the archive (wallpaper, the two puzzles): their buttons greyed out (60 x 60 around each, x5)")
    # 5. a tooltip of the system's own
    with LaunchRun() as run:
        run.post(WM_MOUSEMOVE, *run.centre(0))
        tip = launch_tooltip_showing(run)
        if tip:
            _cls, text, size = describe(tip)
            save_png(folder / "tooltip.png", capture_printwindow(tip, 0x00E8E8E8))
            print("tooltip: one showed over button 0 - %dx%d, %r (launcher/tooltip.png)" % (size[0], size[1], text))
        else:
            print("NOTE launch_shots: no tooltip showed on the private desktop (the cursor itself cannot be moved "
                  "there): the tooltips are verified by their texts in the log only")
    print("wrote launcher/held.png, launcher/scales.png, launcher/menu_ja.png, launcher/menu_zh.png, launcher/menu_en.png, "
          "launcher/greyed.png")
    return bad


# ---------------------------------------------------------------- the README's pictures
README_SCALE = "1.5"
MAIL_INI = {"server": "mail.example.com", "account": "yukikaze", "port": "995", "protocol": "0", "security": "2",
            "interval": "10", "sound": "1", "airframe": "0", "always": "1"}      # no password kept: the dialog is only shown


def _rgb(r, g, b):
    return r | (g << 8) | (b << 16)              # a COLORREF, as the surfaces take their colours


def sky(w, h, top, bottom):
    """An opaque vertical gradient from `top` to `bottom` (both COLORREFs)."""
    surf = Surface(w, h)
    for y in range(h):
        t = y / float(max(1, h - 1))
        colour = 0
        for shift in (0, 8, 16):
            a, b = (top >> shift) & 0xFF, (bottom >> shift) & 0xFF
            colour |= int(round(a + (b - a) * t)) << shift
        rect = RECT(0, y, w, y + 1)
        brush = gdi32.CreateSolidBrush(colour)
        user32.FillRect(surf.dc, ctypes.byref(rect), brush)
        gdi32.DeleteObject(brush)
    data = bytearray(surf.bgra())
    data[3::4] = b"\xff" * (w * h)
    surf.load(bytes(data))
    return surf


def pad_pair(pad):
    """The calendar and its pad where they stand relative to each other, as on screen (pad_pair_shot
    flattens them over grey; this keeps their alpha, to be laid over any background)."""
    rc_cal, rc_pad = RECT(), RECT()
    user32.GetWindowRect(pad.cal, ctypes.byref(rc_cal))
    user32.GetWindowRect(pad.memo, ctypes.byref(rc_pad))
    x0, y0 = min(rc_cal.left, rc_pad.left), min(rc_cal.top, rc_pad.top)
    dst = Surface(max(1, max(rc_cal.right, rc_pad.right) - x0), max(1, max(rc_cal.bottom, rc_pad.bottom) - y0), 0)
    cal = wait_dump(pad.dump)
    blend(dst, rc_cal.left - x0, rc_cal.top - y0, cal.w, cal.h, cal)
    memo = capture_region_window(pad.memo)
    gdi32.BitBlt(dst.dc, rc_pad.left - x0, rc_pad.top - y0, memo.w, memo.h, memo.dc, 0, 0, 0x00CC0020)
    return dst


def readme_picture(folder):
    """The picture the photo stands show in the README's pictures: a sky of the harness's own with the
    mascot's own plane on it (its first frame, the key colour left out) - there is no photograph here
    that could be shown.  -> the PNG's path."""
    tests_path()
    import pictures
    w, h = 240, 180
    bmp = exported_bmp("mascot", 101)                                   # rows of (r, g, b)
    ph, pw = len(bmp), len(bmp[0])
    ox, oy = (w - pw) // 2, (h - ph) // 2 - 4
    clouds = ((52, 136, 46, 11), (176, 148, 58, 13), (196, 44, 34, 8))

    def pixel(x, y):
        t = y / float(h - 1)
        colour = [int(round(a + (b - a) * t)) for a, b in zip((44, 88, 146), (206, 222, 232))]
        white = 0.0
        for cx, cy, rx, ry in clouds:
            white = max(white, max(0.0, 1.0 - (((x - cx) / float(rx)) ** 2 + ((y - cy) / float(ry)) ** 2)))
        px, py = x - ox, y - oy
        if 0 <= px < pw and 0 <= py < ph and bmp[py][px] != (255, 0, 255):
            return bmp[py][px]
        return tuple(int(round(c + (255 - c) * white * 0.9)) for c in colour)

    path = folder / "picture.png"
    path.write_bytes(pictures.png_bytes(w, h, pixel))
    return path


def readme_canvas(rows):
    """Rows of frames (alpha kept), each row centred and its frames side by side, over a sky: pale
    below, where the dark planes of the mascot and the mail checker stand."""
    gap, margin = 40, 48
    widths = [sum(s.w for s in row) + gap * (len(row) - 1) for row in rows]
    heights = [max(s.h for s in row) for row in rows]
    dst = sky(max(widths) + 2 * margin, sum(heights) + gap * (len(rows) - 1) + 2 * margin,
              _rgb(104, 138, 174), _rgb(206, 220, 234))
    y = margin
    for row, height, width in zip(rows, heights, widths):
        x = (dst.w - width) // 2
        for s in row:
            blend(dst, x, y + (height - s.h) // 2, s.w, s.h, s)
            x += s.w + gap
        y += height + gap
    return dst


def save_png_small(path, surface, alpha=False):
    """A PNG of a surface, every row filtered Sub and compressed hard: a tenth of what png_bytes makes
    of a picture with a gradient in it (these go into the repository).  Opaque by default; with alpha,
    the surface's premultiplied pixels are written as straight RGBA."""
    w, h = surface.w, surface.h
    data = bytearray(surface.bgra())
    if not alpha:
        data[3::4] = b"\xff" * (w * h)
    step = 4 if alpha else 3
    raw = bytearray()
    for y in range(h):
        row = data[y * w * 4:(y + 1) * w * 4]
        if alpha:
            px = bytearray()
            for x in range(w):
                b, g, r, a = row[x * 4], row[x * 4 + 1], row[x * 4 + 2], row[x * 4 + 3]
                px += bytes((r * 255 // a, g * 255 // a, b * 255 // a, a)) if a else b"\0\0\0\0"
        else:
            px = bytes(bytearray(row[i] for x in range(w) for i in (x * 4 + 2, x * 4 + 1, x * 4)))
        raw.append(1)                                        # filter: Sub
        raw += px[:step]
        raw += bytes((px[i] - px[i - step]) & 255 for i in range(step, len(px)))

    def chunk(tag, body):
        return len(body).to_bytes(4, "big") + tag + body + (zlib.crc32(tag + body) & 0xFFFFFFFF).to_bytes(4, "big")

    ihdr = w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes((8, 6 if alpha else 2, 0, 0, 0))
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                           + chunk(b"IEND", b""))


@register("readme_shots")
def case_readme_shots(_):
    """The README's pictures (read first, then copied into docs/screenshots/ by hand): the eight clocks
    - readme/clocks.png, the same in every language, which is checked - and in each of the three
    languages the other nine accessories at 150 % over a sky of the harness's own -
    readme/desk_<lang>.png; and the three languages side by side, in the calendar's art and in two
    settings dialogs - readme/languages.png.  Nothing of the program is judged here; the gates do
    that.  This insists only that every accessory gave a frame, that the clocks do not change with the
    language, and that the mail checker's dialog left no credential behind."""
    bad = 0
    folder = OUT / "readme"
    folder.mkdir(parents=True, exist_ok=True)
    picture = readme_picture(folder)

    def still(name, accessory, lang, extra=()):
        items = run_case("readme/%s_%s" % (name, lang),
                         ["--accessory", accessory, "--time", "2026-12-09T10:10:30", "--pos", "100,100", "--scale", README_SCALE,
                          "--lang", lang, "--settings-dir", "settings"] + list(extra), settle=0.6)
        frames = [s for caption, s in items if "Yukikaze." in caption]
        return frames[0] if len(frames) == 1 else None

    clocks = None                                  # the clocks' frames in Japanese: the same in every language
    for lang in ("ja", "zh", "en"):
        analog = [still("analog%d" % v, "analog%d" % v, lang) for v in range(4)]
        digital = [still("digital%d" % v, "digital%d" % v, lang) for v in range(4)]
        pad = Pad(1, (2026, 12, 9), memos={(2026, 12): {9: MEMO_TEXT[lang]}}, scale=README_SCALE, extra=["--lang", lang])
        try:
            pad.open((2026, 12), 9)
            pair = pad_pair(pad)
        finally:
            pad.close()
        upper = [pair, calendar_session(2, (2026, 12, 9), scale=README_SCALE, lang=lang)]
        upper += [calc_session(v, calc_clicks(CALC_SHOT_KEYS[v]), scale=README_SCALE, lang=lang)[-1][0] for v in (1, 2)]
        upper.append(still("launcher", "launcher", lang))
        lower = [photo_session(v, scale=README_SCALE, lang=lang, picture=picture, style=v - 1)[-1][0] for v in (1, 2)]
        lower += [mascot_hold(0, 7, README_SCALE)[0], mail_hold(0, 3, README_SCALE)[0]]      # nose-up with both exhausts; ENGAGE
        missing = sum(s is None for s in analog + digital + upper)
        if missing:
            print("FAIL readme (%s): %d accessories gave no frame" % (lang, missing))
            bad += missing
            continue
        if clocks is None:
            clocks = analog + digital
            save_png_small(folder / "clocks.png", readme_canvas([analog, digital]))
            # the README's logo: the largest clock's face alone at 300 px wide (shown at 150), its alpha kept
            items = run_case("readme/logo", ["--accessory", "analog0", "--time", "2026-12-09T10:10:30", "--pos", "100,100",
                                             "--scale", "3/4", "--lang", "ja", "--settings-dir", "settings"], settle=0.6)
            save_png_small(folder / "logo.png", items[0][1], alpha=True)
        else:
            for name, want, got in zip(("analog0", "analog1", "analog2", "analog3", "digital0", "digital1", "digital2", "digital3"),
                                       clocks, analog + digital):
                if got.bgra() != want.bgra():
                    print("FAIL readme: the %s frame in %s differs from the Japanese one" % (name, lang))
                    bad += 1
        save_png_small(folder / ("desk_%s.png" % lang), readme_canvas([upper, lower]))
    print("wrote readme/clocks.png, readme/desk_ja.png, readme/desk_zh.png, readme/desk_en.png")

    rows = []
    for lang in ("ja", "zh", "en"):
        cal = calendar_session(1, (2026, 12, 9), scale=README_SCALE, lang=lang)
        items = run_case("readme/clock_dialog_%s" % lang,
                         ["--accessory", "analog1", "--time", "2026-12-09T10:10:30", "--pos", "100,100", "--scale", README_SCALE,
                          "--lang", lang, "--settings-dir", "settings", "--show", "settings"], want_windows=2)
        dialogs = [s for caption, s in items if "cls_32770" in caption]
        with MailRun(show="settings", scale=README_SCALE, lang=lang, ini=MAIL_INI) as run:
            dlg = run.dialog()
            time.sleep(0.4)
            dialogs.append(capture_printwindow(dlg, 0x00E8E8E8))
        if len(dialogs) != 2:
            print("FAIL readme (%s): %d dialogs captured, wanted 2" % (lang, len(dialogs)))
            bad += 1
            continue
        rows.append([cal] + dialogs)
    save_png_small(folder / "languages.png", readme_canvas(rows))
    print("wrote readme/languages.png")
    left = mail_credentials_left()
    if left:
        print("MISMATCH readme: the tests' credentials are still kept: %s" % left)
        bad += len(left)
        for target in left:
            forget_password(target)
    return bad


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
