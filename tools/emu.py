"""Oracle for the rebuild: run pieces of the ORIGINAL binaries under the Unicorn CPU emulator with
every imported API replaced by a recording stub, so original behaviour can be captured as golden
vectors that the C++ rewrite is tested against.

The original code is interpreted by the emulator.  It is never executed natively, never loaded by the
Windows loader and never reaches the real GDI / USER32 / file system: each import resolves to a stub
that logs its arguments and returns whatever the current scenario wants.

    python -I -X utf8 tools/emu.py analog0 10 10 30      # ANALOG0 WM_PAINT at 10:10:30

From other tools:   from emu import PeEmu ; e = PeEmu("CLOCK/ANALOG0.EXE") ; e.call(va, [...])
"""
import collections
import math
import struct
import sys
from pathlib import Path

import pefile
from unicorn import Uc, UcError, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED, UC_HOOK_INTR
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_FPCW

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "extracted" / "YUKIKAZE"

STUB_BASE, STUB_SIZE = 0x00300000, 0x00010000   # one stub per import
TEB_BASE = 0x00310000
STACK_BASE, STACK_SIZE = 0x00100000, 0x00100000
HEAP_BASE, HEAP_SIZE = 0x01000000, 0x02000000
SENTINEL = 0x0F000000                          # unmapped "return here" address: emu_start() stops on it
FPUCW_MSVC = 0x27F                            # control word the MSVC CRT installs at start-up:
                                              # 53-bit precision, round to nearest, all exceptions masked.
                                              # Unicorn starts with 0x0000 = 24-bit precision: every product would be
                                              # rounded to single precision, so this must be set before anything runs.
STACK_TOP = STACK_BASE + STACK_SIZE - 0x1000

# DWORD argument count of every stdcall import we may meet (anything else is treated as cdecl).
# wsprintfA / wvsprintfA are cdecl despite living in user32: the caller cleans a variable number of
# arguments.  (BitBlt has NINE parameters - a wrong count here returns to garbage a few calls later.)
STDCALL = {
    "BitBlt": 9, "StretchBlt": 11, "TransparentBlt": 11, "AlphaBlend": 11, "PatBlt": 6, "MaskBlt": 12,
    "Polygon": 3, "PolyPolygon": 4, "Polyline": 3, "Rectangle": 5, "FillRect": 3, "InvertRect": 2,
    "SelectObject": 2, "DeleteObject": 1, "CreatePen": 3, "CreateSolidBrush": 1, "CreateCompatibleDC": 1,
    "CreateCompatibleBitmap": 3, "DeleteDC": 1, "SetPolyFillMode": 2, "GetStockObject": 1, "GetPixel": 3,
    "SetPixel": 4, "SetPixelV": 4, "GetDeviceCaps": 2, "GetTextMetricsA": 2, "GetTextExtentPoint32A": 4,
    "TextOutA": 5, "ExtTextOutA": 8, "DrawTextA": 5, "SetBkMode": 2, "SetBkColor": 2, "SetTextColor": 2,
    "SetWindowTextA": 2, "GetWindowTextLengthA": 1, "wvsprintfA": 0,
    "BeginPaint": 2, "EndPaint": 2, "GetDC": 1, "ReleaseDC": 2, "InvalidateRect": 3, "GetClientRect": 2,
    "GetWindowRect": 2, "GetCursorPos": 1, "ScreenToClient": 2, "ClientToScreen": 2, "SetWindowRgn": 3,
    "CreateRectRgn": 4, "CreateRectRgnIndirect": 1, "CreatePolygonRgn": 3, "CreatePolyPolygonRgn": 4,
    "CreateRoundRectRgn": 6, "CreateEllipticRgn": 4, "CombineRgn": 4, "PtInRegion": 3, "GetRgnBox": 2,
    "GetWindowLongA": 2, "SetWindowLongA": 3, "SetTimer": 4, "KillTimer": 2,
    "PostMessageA": 4, "SendMessageA": 4, "DefWindowProcA": 4, "DestroyWindow": 1, "PostQuitMessage": 1,
    "LoadBitmapA": 2, "LoadIconA": 2, "LoadCursorA": 2, "LoadMenuA": 2, "GetSubMenu": 2,
    "TrackPopupMenu": 7, "DestroyMenu": 1, "GetForegroundWindow": 0,
    "GetDesktopWindow": 0, "FindWindowA": 2, "Shell_NotifyIconA": 2, "DialogBoxParamA": 5,
    "GetDlgItem": 2, "CheckDlgButton": 3, "IsDlgButtonChecked": 2, "MessageBoxA": 4, "EndDialog": 2,
    "PlaySoundA": 3, "GetSystemMetrics": 1, "SystemParametersInfoA": 4, "EnumDisplaySettingsA": 3,
    "GetLocalTime": 1, "GetSystemTime": 1, "Sleep": 1, "CreateThread": 6, "CloseHandle": 1,
    "CreateMutexA": 3, "ReleaseMutex": 1, "GetPrivateProfileIntA": 4, "GetPrivateProfileStringA": 6,
    "WritePrivateProfileStringA": 4, "GetCurrentDirectoryA": 2, "SetForegroundWindow": 1,
    "GetModuleFileNameA": 3, "SetWindowPos": 7, "ShowWindow": 2, "UpdateWindow": 1, "MoveWindow": 7,
    "GetAsyncKeyState": 1, "GetKeyState": 1, "GetKeyboardState": 1, "WindowFromPoint": 2,
    "GetWindow": 2, "GetClassNameA": 3, "GetParent": 1, "IsWindow": 1, "SetFocus": 1,
    "RegOpenKeyExA": 5, "RegQueryValueExA": 6, "RegCloseKey": 1, "CreateFontIndirectA": 1, "CreateFontA": 14,
    "GetTextFaceA": 3, "MulDiv": 3, "SetMapperFlags": 2, "GetObjectA": 3, "SetStretchBltMode": 2,
    "GetWindowTextA": 3, "SetRect": 5, "OffsetRect": 3, "IntersectRect": 3, "UnionRect": 3, "CopyRect": 2,
    "PtInRect": 2, "InflateRect": 3, "GetSysColor": 1, "DrawEdge": 4, "DrawFrameControl": 4,
    "SetWindowOrgEx": 4, "SetWindowExtEx": 4, "SetViewportOrgEx": 4, "SetViewportExtEx": 4, "SetMapMode": 2,
    "CreatePatternBrush": 1, "CreateDIBitmap": 6, "CreateDIBSection": 6, "SetDIBits": 7, "GetDIBits": 7,
    "StretchDIBits": 13, "SetDIBitsToDevice": 12, "CreatePalette": 1, "SelectPalette": 3, "RealizePalette": 1,
    "CreateEllipticRgnIndirect": 1, "CreatePolygonRgnIndirect": 1, "ValidateRect": 2,
    "GetUpdateRect": 3, "GetUpdateRgn": 3, "RedrawWindow": 4, "SetGraphicsMode": 2,
    "SetWorldTransform": 2, "GetWindowDC": 1, "PrintWindow": 3, "ExitProcess": 1, "GetLastError": 0,
    "SetErrorMode": 1, "GetVersion": 0, "ShellExecuteA": 6, "WinExec": 2, "GetTempPathA": 2,
    "SetWindowTextW": 2, "CharUpperA": 1, "GetDriveTypeA": 1, "GetVolumeInformationA": 8,
    "SetCurrentDirectoryA": 1, "CreateDirectoryA": 2, "GetFileAttributesA": 1, "FindFirstFileA": 2,
    "FindClose": 1, "DeleteFileA": 1, "GetShortPathNameA": 3, "GetLongPathNameA": 3, "fmod": 0, "_ftol": 0,
    "HeapAlloc": 3, "HeapFree": 3, "HeapCreate": 5, "HeapDestroy": 1, "GetProcessHeap": 0,
}
STDIO = {"fopen": 2, "fclose": 1, "fread": 4, "fwrite": 4, "fseek": 3, "ftell": 1, "fgets": 3, "fputs": 2,
         "fprintf": -1, "printf": -1, "sprintf": -1, "_snprintf": -1}


class EmuError(Exception):
    pass


class PeEmu:
    """One original PE mapped into a Unicorn x86-32 VM with all imports stubbed."""

    def __init__(self, rel, on_api=None, python_math=False):
        self.path = SRC / rel
        self.pe = pefile.PE(str(self.path), fast_load=False)
        self.base = self.pe.OPTIONAL_HEADER.ImageBase
        self.uc = Uc(UC_ARCH_X86, UC_MODE_32)
        self.on_api = on_api            # callable(name, [args]) -> return value (None = 0)
        self.log = []                   # [(name, [args])] of the current call
        self.stubs = {}                 # stub address -> import name
        self.next_handle = 0x100
        self.heap_next = HEAP_BASE
        self._map()
        self._stub_imports()
        self.uc.hook_add(UC_HOOK_CODE, self._on_stub, begin=STUB_BASE, end=STUB_BASE + STUB_SIZE - 1)
        self.uc.reg_write(UC_X86_REG_FPCW, FPUCW_MSVC)
        self.x87_hooks = self._install_x87_hooks() if python_math else []
        self.uc.hook_add(UC_HOOK_MEM_UNMAPPED, self._on_unmapped)
        self.uc.hook_add(UC_HOOK_INTR, self._on_intr)

    # ------------------------------------------------------------------ setup
    def _map(self):
        pe, uc = self.pe, self.uc
        size = pe.OPTIONAL_HEADER.SizeOfImage
        uc.mem_map(self.base, (size + 0xFFF) & ~0xFFF)
        uc.mem_write(self.base, pe.header)
        for s in pe.sections:
            data = s.get_data()
            if data:
                uc.mem_write(self.base + s.VirtualAddress, data)
        uc.mem_map(STUB_BASE, STUB_SIZE)
        uc.mem_map(STACK_BASE, STACK_SIZE)
        uc.mem_map(HEAP_BASE, HEAP_SIZE)
        uc.mem_map(TEB_BASE, 0x1000)
        # minimal TEB: stack limits, self pointer at +0x18, "PEB" pointer at +0x30
        uc.mem_write(TEB_BASE + 0x00, struct.pack("<II", STACK_TOP, STACK_BASE))
        uc.mem_write(TEB_BASE + 0x18, struct.pack("<I", TEB_BASE))
        uc.mem_write(TEB_BASE + 0x30, struct.pack("<I", TEB_BASE))
        # NOTE: no FS/TEB is installed (Unicorn 2.1 refuses segment-register loads here).  Everything
        # emulated so far is plain C code without SEH / TLS; code that touches fs:[...] would fault on
        # the unmapped null page and fail loudly rather than silently misbehave.

    def _install_x87_hooks(self):
        """Optional cross-check: recompute every fsin / fcos / fsqrt in the application code in Python.
        The instruction's hook redirects the emulated CPU to `fstp qword [cell]; ret`, a second hook
        replaces the cell content, and `fld qword [cell]; ret` resumes after the replaced instruction.
        With unicorn==2.1.4 the built-in fsin/fcos already agree with Python bit for bit, so this is
        off by default; it stays as the positive control for that claim."""
        start = self.base + 0x1000
        end = self.base + self.pe.OPTIONAL_HEADER.AddressOfEntryPoint
        code = bytes(self.uc.mem_read(start, end - start))
        funcs = {b"\xD9\xFE": math.sin, b"\xD9\xFF": math.cos, b"\xD9\xFA": math.sqrt}
        found = []
        for opcode, fn in funcs.items():
            pos = code.find(opcode)
            while pos >= 0:
                addr = start + pos
                cell = self.malloc(16)
                tramp = self.malloc(16)                 # fstp qword [cell] ; ret   (DD /3; DD /0 is fld)
                self.uc.mem_write(tramp, b"\xDD\x1D" + struct.pack("<I", cell) + b"\xC3")
                apply_ = self.malloc(16)                # fld qword [cell] ; ret
                self.uc.mem_write(apply_, b"\xDD\x05" + struct.pack("<I", cell) + b"\xC3")

                def on_insn(uc, address, size, _ud, _tramp=tramp, _apply=apply_):
                    esp = uc.reg_read(UC_X86_REG_ESP)
                    uc.mem_write(esp - 4, struct.pack("<I", address + size))   # resume after fsin/fcos
                    uc.mem_write(esp - 8, struct.pack("<I", _apply))           # trampoline returns here
                    uc.reg_write(UC_X86_REG_ESP, esp - 8)
                    uc.reg_write(UC_X86_REG_EIP, _tramp)

                def on_apply(uc, address, size, _ud, _cell=cell, _fn=fn):
                    value = struct.unpack("<d", bytes(uc.mem_read(_cell, 8)))[0]
                    uc.mem_write(_cell, struct.pack("<d", _fn(value)))

                self.uc.hook_add(UC_HOOK_CODE, on_insn, begin=addr, end=addr)
                self.uc.hook_add(UC_HOOK_CODE, on_apply, begin=apply_, end=apply_)
                found.append(addr)
                pos = code.find(opcode, pos + 1)
        return found

    def _stub_imports(self):
        addr = STUB_BASE
        for desc in self.pe.DIRECTORY_ENTRY_IMPORT:
            for imp in desc.imports:
                name = imp.name.decode("ascii", "replace") if imp.name else "ord_%d" % imp.ordinal
                n = STDCALL.get(name, 0)
                self.uc.mem_write(addr, b"\xC2" + struct.pack("<H", 4 * n) if n > 0 else b"\xC3")   # ret n / ret
                self.stubs[addr] = name
                self.uc.mem_write(imp.address, struct.pack("<I", addr))
                addr += 16
        self.stub_end = addr
        if addr > STUB_BASE + STUB_SIZE:
            raise EmuError("stub area too small")

    # ------------------------------------------------------------------ hooks
    def _on_stub(self, uc, address, size, _):
        name = self.stubs.get(address)
        if name is None:
            raise EmuError("execution reached unknown stub 0x%08x" % address)
        esp = uc.reg_read(UC_X86_REG_ESP)
        n = max(STDCALL.get(name, 0), 0)
        raw = bytes(uc.mem_read(esp + 4, 4 * max(n, 1)))
        args = list(struct.unpack("<%dI" % max(n, 1), raw))
        self.log.append((name, args))
        ret = 0
        if self.on_api is not None:
            r = self.on_api(name, args)
            if r is not None:
                ret = r & 0xFFFFFFFF
        uc.reg_write(UC_X86_REG_EAX, ret)

    def _on_unmapped(self, uc, access, address, size, value, _):
        raise EmuError("unmapped memory access at 0x%08x (eip=0x%08x, size=%d, last api %s)" % (
            address, uc.reg_read(UC_X86_REG_EIP), size, self.log[-1] if self.log else None))

    def _on_intr(self, uc, intno, _):
        raise EmuError("interrupt %d at eip=0x%08x (last api %s)" % (intno, uc.reg_read(UC_X86_REG_EIP), self.log[-1] if self.log else None))

    # ------------------------------------------------------------------ running
    def call(self, entry, args=(), count=200_000_000, keep_log=False):
        """Call the function at VA `entry` with DWORD `args`; returns EAX.  Stack balance is restored
        afterwards regardless of who was supposed to clean up."""
        if not keep_log:
            self.log = []
        esp = STACK_TOP
        for a in reversed(args):
            esp -= 4
            self.uc.mem_write(esp, struct.pack("<I", a & 0xFFFFFFFF))
        esp -= 4
        self.uc.mem_write(esp, struct.pack("<I", SENTINEL))
        self.uc.reg_write(UC_X86_REG_ESP, esp)
        self.uc.reg_write(UC_X86_REG_EBP, STACK_TOP + 0x100)
        try:
            self.uc.emu_start(entry, SENTINEL, count=count)
        except UcError as ex:
            raise EmuError("%s at eip=0x%08x (last api %s)" % (ex, self.uc.reg_read(UC_X86_REG_EIP), self.log[-1] if self.log else None))
        return self.uc.reg_read(UC_X86_REG_EAX)

    def balanced(self):
        """True right after call() when the code returned with the stack exactly where a correct
        stdcall callee (or a cdecl caller's cleanup) leaves it: STACK_TOP.  An import stub with the
        wrong argument count makes this false - or, more often, derails the return first."""
        return self.uc.reg_read(UC_X86_REG_ESP) == STACK_TOP

    # ------------------------------------------------------------------ helpers
    def rd(self, va, n):
        return bytes(self.uc.mem_read(va, n))

    def wr(self, va, data):
        self.uc.mem_write(va, data)

    def code(self, va, data):
        """Write executable bytes at `va`.  Unicorn caches translated blocks per address, so code
        replaced under a previously executed address must drop that cache or the stale block runs."""
        self.uc.mem_write(va, data)
        self.uc.ctl_remove_cache(va, va + max(len(data), 1) - 1)

    def u32(self, va):
        return struct.unpack("<I", self.rd(va, 4))[0]

    def set_u32(self, va, value):
        self.wr(va, struct.pack("<I", value & 0xFFFFFFFF))

    def cstr(self, va, maxlen=520):
        out = bytearray()
        for i in range(maxlen):
            c = self.rd(va + i, 1)[0]
            if c == 0:
                break
            out.append(c)
        return bytes(out)

    def points(self, va, n):
        return [struct.unpack("<ii", self.rd(va + 8 * i, 8)) for i in range(n)]

    def new_handle(self):
        self.next_handle += 4
        return self.next_handle

    def malloc(self, size):
        addr = self.heap_next
        self.heap_next += (size + 15) & ~15
        return addr


# wndproc addresses (WNDCLASSEX.lpfnWndProc pushed right before RegisterClassExA in each WinMain)
WNDPROC = {"ANALOG0": 0x4011C0, "ANALOG1": 0x4011C0, "ANALOG2": 0x4011C0, "ANALOG3": 0x4011C0,
           "DIGITAL0": 0x401D40, "DIGITAL1": 0x401D30, "DIGITAL2": 0x401D30, "DIGITAL3": 0x401D30}

WM_CREATE, WM_DESTROY, WM_PAINT, WM_TIMER, WM_COMMAND = 0x0001, 0x0002, 0x000F, 0x0113, 0x0111

Blit = collections.namedtuple("Blit", "x y w h bmp sx sy rop")   # bmp = resource id (or None)


def bitmap_size(pe, res_id):
    """(w, h) of RT_BITMAP resource `res_id` of a parsed PE, read from its BITMAPINFOHEADER."""
    for kind in pe.DIRECTORY_ENTRY_RESOURCE.entries:          # RT_BITMAP = 2
        if kind.id != 2:
            continue
        for entry in kind.directory.entries:
            if entry.id == res_id:
                info = pe.get_data(entry.directory.entries[0].data.struct.OffsetToData, 16)
                w, h = struct.unpack_from("<ii", info, 4)
                return w, abs(h)
    return None


class GdiModel:
    """Handle-level stand-in for GDI so that a recorded blit names the bitmap it really reads.

    LoadBitmapA handles are 0x10000 + resource id; every CreateCompatibleDC gets its own handle and
    remembers its selected object; BitBlt is reported as a Blit resolved against the selection of its
    source DC.  Blits whose source rectangle leaves the bitmap are flagged in `out_of_bounds` - what
    GDI reads there is undefined, so such a blit is an original defect rather than a spec."""

    def __init__(self, e, size_of=None):
        self.e = e
        self.size_of = size_of or (lambda res_id: None)      # resource id -> (w, h)
        self.selected = {}                                    # dc -> selected handle
        self.blits = []                                       # Blits of the current message
        self.out_of_bounds = []                               # Blits reading outside their bitmap
        self.odd = []                                         # calls the model cannot make sense of

    def api(self, name, a):
        if name in ("LoadBitmapA", "LoadImageA"):
            res_id = a[1] if name == "LoadBitmapA" else a[3]
            return 0x10000 + (res_id & 0xFFFF) if res_id <= 0xFFFF else 0
        if name == "CreateCompatibleDC":
            hdc = self.e.new_handle()
            self.selected[hdc] = 0
            return hdc
        if name in ("GetDC", "GetWindowDC", "BeginPaint"):
            return self.e.new_handle()                        # a real DC: nothing is ever selected into it
        if name == "CreateCompatibleBitmap":
            return self.e.new_handle()
        if name == "SelectObject":
            hdc, obj = a[0], a[1]
            if hdc in self.selected:
                prev, self.selected[hdc] = self.selected[hdc], obj
                return prev
            self.odd.append(("SelectObject", a))
            return 0xFFFFFFFF                                # HGDI_ERROR: the selection is left alone
        if name == "BitBlt":
            blit = Blit(a[1], a[2], a[3], a[4], self.bitmap_of(a[5]), a[6], a[7], a[8])
            self.record(blit)
            return 1
        if name == "StretchBlt":
            blit = Blit(a[1], a[2], a[3], a[4], self.bitmap_of(a[5]), a[6], a[7], a[10])
            self.record(blit)
            return 1
        if name == "MaskBlt":
            blit = Blit(a[1], a[2], a[3], a[4], self.bitmap_of(a[5]), a[6], a[7], a[11])
            self.record(blit)
            return 1
        return 1

    def bitmap_of(self, hdc):
        """Resource id of the bitmap selected into DC `hdc` (None if unknown)."""
        handle = self.selected.get(hdc)
        return handle - 0x10000 if handle is not None and handle >= 0x10000 else None

    def record(self, blit):
        self.blits.append(blit)
        size = self.size_of(blit.bmp) if blit.bmp is not None else None
        if size and (blit.sx < 0 or blit.sy < 0 or blit.sx + blit.w > size[0] or blit.sy + blit.h > size[1]):
            self.out_of_bounds.append(blit)


class DigitalOracle:
    """The original DIGITAL<n> window procedure, interpreted, over the handle-level GDI model.

    `time` is what GetLocalTime hands out.  paint() runs one WM_PAINT and returns its BitBlt plan; the
    displayed-time latches and the flip counters inside the original carry over between calls exactly
    as between real WM_PAINTs, so a sequence of paints is a sequence of real frames.

    Every instance maps the binary afresh.  WM_CREATE resets the latched time but NOT the flip
    counters: on a shared, cached emulator a second instance would start with the counters the
    previous one stopped at, and record flip frames that never existed."""

    def __init__(self, variant, start=(0, 0, 0)):
        self.variant = variant
        self.e = PeEmu("CLOCK/DIGITAL%d.EXE" % variant)
        self.hwnd, self.inst = 0x100, 0x400000
        self.time = start
        self.gdi = GdiModel(self.e, lambda res_id: bitmap_size(self.e.pe, res_id))
        self.events = []                   # timer / sound / invalidate calls of the current message
        self.e.on_api = self.api
        self.message(WM_CREATE, self.inst)

    def api(self, name, a):
        if name == "GetLocalTime":
            h, m, s = self.time
            self.e.wr(a[0], struct.pack("<8H", 2026, 12, 9, 3, h, m, s, 0))
            return 0
        if name == "GetWindowLongA":
            return self.inst
        if name == "BeginPaint":
            self.e.wr(a[1], struct.pack("<I", 0x777))         # ps.hdc
            return 0x777
        if name == "HeapAlloc":                               # the CRT behind fopen()
            return self.e.malloc(a[2])
        if name == "SetTimer":
            self.events.append(("SetTimer", list(a)))
        elif name == "InvalidateRect":
            self.events.append(("InvalidateRect", a[1] == 0 or self.e.points(a[1], 1)[0], a[2]))
        elif name == "PlaySoundA":
            self.events.append(("PlaySoundA", self.e.cstr(a[0], 64).decode("ascii", "replace") if a[0] else None, a[1], a[2]))
        return self.gdi.api(name, a)

    def message(self, msg, wparam=0, lparam=0):
        self.gdi.blits, self.events = [], []
        self.e.call(WNDPROC["DIGITAL%d" % self.variant], [self.hwnd, msg, wparam, lparam])
        return list(self.gdi.blits)

    def paint(self, now):
        """One WM_PAINT with the clock reading `now` = (h, m, s); -> [Blit]."""
        self.time = now
        return self.message(WM_PAINT)

    def timer(self, now):
        """One WM_TIMER tick at `now` (it reads the clock, checks the alarm and invalidates); -> its events."""
        self.time = now
        self.message(WM_TIMER)
        return list(self.events)

    def frame(self, now):
        """What the screen shows after a timer tick at `now`: tick + the WM_PAINT it invalidates."""
        self.timer(now)
        return self.message(WM_PAINT)

_cache = {}


def emulator(rel, python_math=False):
    """PeEmu for an original binary, created once per process (mapping + import stubbing is the slow part)."""
    key = (rel, python_math)
    if key not in _cache:
        _cache[key] = PeEmu(rel, python_math=python_math)
    return _cache[key]


def analog_paint(variant, h, m, s, python_math=False, api_log=None):
    """Run the original ANALOG<n> WM_PAINT handler and return its three hand polygons.
    `api_log` (a list) receives every GDI call of the last paint with its arguments."""
    e = emulator("CLOCK/ANALOG%d.EXE" % variant, python_math)

    def api(name, a):
        if name == "BeginPaint":
            e.wr(a[1], struct.pack("<I", 0x777))            # ps.hdc
            return 0x777
        if name in ("CreateCompatibleDC", "CreatePen", "CreateSolidBrush", "GetStockObject"):
            return e.new_handle()
        return 1

    e.set_u32(0x40DE9C, e.new_handle())                     # dial bitmap
    e.set_u32(0x40DEA0, e.new_handle())                     # back buffer DC
    e.set_u32(0x40DEA4, e.new_handle())                     # back buffer bitmap
    e.set_u32(0x40DD18, h)
    e.set_u32(0x40DD1C, m)
    e.set_u32(0x40DD20, s)
    polys = []

    def recording(name, a):
        if name == "Polygon":
            # copy right now: the points live on the emulated stack and are reused by the next hand
            polys.append(e.points(a[1], a[2]))
            return 1
        return api(name, a)

    e.on_api = recording
    e.call(WNDPROC["ANALOG%d" % variant], [0x100, 0x000F, 0, 0])
    if api_log is not None:
        api_log[:] = e.log
    return polys


if __name__ == "__main__":
    variant = int(sys.argv[1])
    h, m, s = (int(x) for x in sys.argv[2:5])
    calls = []
    for name, p in zip(("hour", "minute", "second"), analog_paint(variant, h, m, s, api_log=calls)):
        print(name, p)
    print("gdi calls:", calls)
