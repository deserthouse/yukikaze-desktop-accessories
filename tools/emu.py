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
import re
import struct
import sys
from pathlib import Path

import pefile
from unicorn import Uc, UcError, UC_ARCH_X86, UC_MODE_32, UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED, UC_HOOK_INTR
from unicorn.x86_const import (UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_ECX,
                               UC_X86_REG_FPCW)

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
    "GetModuleFileNameA": 3, "SetWindowPos": 7, "ShowWindow": 2, "UpdateWindow": 1, "MoveWindow": 6,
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
    # ...and the rest of what the calendars import (their CRT start-up and window classes)
    "wsprintfA": 0, "CreateWindowExA": 12, "RegisterClassExA": 1, "GetMessageA": 4, "TranslateMessage": 1,
    "DispatchMessageA": 1, "GetStartupInfoA": 1, "GetCommandLineA": 0, "LCMapStringA": 6, "LCMapStringW": 6,
    "GetStringTypeA": 5, "GetStringTypeW": 5, "MultiByteToWideChar": 6, "WideCharToMultiByte": 8,
    "SetEndOfFile": 1, "GetOEMCP": 0, "GetACP": 0, "LoadLibraryA": 1, "CreateFileA": 7, "SetFilePointer": 5,
    "GetCPInfo": 2, "SetStdHandle": 3, "RtlUnwind": 4, "FlushFileBuffers": 1, "GetStdHandle": 1,
    "SetHandleCount": 1, "GetFileType": 1, "GetEnvironmentStrings": 0, "GetEnvironmentStringsW": 0,
    "FreeEnvironmentStringsA": 1, "FreeEnvironmentStringsW": 1, "UnhandledExceptionFilter": 1, "HeapSize": 3,
    "GetCurrentProcess": 0, "WriteFile": 5, "ReadFile": 5, "HeapReAlloc": 4, "TerminateProcess": 2,
    "VirtualFree": 3, "VirtualAlloc": 4, "GetVersionExA": 1, "GetEnvironmentVariableA": 4, "GetModuleHandleA": 1,
    "GetProcAddress": 2,
    # ...and the photo stands: their picture files and their menu's radio items
    "LoadImageA": 6, "GetOpenFileNameA": 1, "CheckMenuRadioItem": 5,
    # ...and the mail checker: its POP3 socket (WSOCK32), its threads and its modeless settings dialog
    "WSAStartup": 2, "WSACleanup": 0, "gethostbyname": 1, "socket": 3, "htons": 1, "connect": 3, "recv": 4,
    "send": 4, "closesocket": 1, "GetExitCodeThread": 2, "CreateDialogParamA": 5, "IsDialogMessageA": 2,
    # ...and the launcher: its buttons pass what they do not handle on to the BUTTON class's procedure
    "CallWindowProcA": 5,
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
        self.stub_esp = esp                            # for variable-argument calls: the rest is on the stack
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

    def balanced(self, leaves=0):
        """True right after call() when the code returned with the stack exactly where a correct
        stdcall callee (or a cdecl caller's cleanup) leaves it: STACK_TOP.  An import stub with the
        wrong argument count makes this false - or, more often, derails the return first.  `leaves`:
        the DWORDs a cdecl callee called directly leaves behind for its caller to clean up (they
        sit below STACK_TOP, where the stack grows to)."""
        return self.uc.reg_read(UC_X86_REG_ESP) == STACK_TOP - 4 * leaves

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

    def stub_function(self, va, ret):
        """Make the ORIGINAL's own (non-imported) function at VA return `ret` at once, as a cdecl callee
        (the caller cleans up).  `ret` may be a callable, asked for the value on every call.  Used to
        keep the CRT out of a scenario: the calendar's fopen() answers whatever handle the scenario
        wants here (NULL = no memo file exists)."""
        def on_entry(uc, address, size, _):
            esp = uc.reg_read(UC_X86_REG_ESP)
            caller = struct.unpack("<I", bytes(uc.mem_read(esp, 4)))[0]
            value = ret() if callable(ret) else ret
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EAX, value & 0xFFFFFFFF)
            uc.reg_write(UC_X86_REG_EIP, caller)
        return self.uc.hook_add(UC_HOOK_CODE, on_entry, begin=va, end=va)

    def hook_function(self, va, name, arity, fn):
        """Make the ORIGINAL's own function at VA - a cdecl callee with `arity` DWORD arguments - answer
        what `fn([args])` returns, and log the call under `name` like an import stub.  For the statically
        linked CRT's stdio wrappers, which must not run over a made-up FILE *.  -> the hook, for
        drop_hook() (the real function runs again once it is dropped)."""
        def on_entry(uc, address, size, _):
            esp = uc.reg_read(UC_X86_REG_ESP)
            values = struct.unpack("<%dI" % (arity + 1), bytes(uc.mem_read(esp, 4 * (arity + 1))))
            self.log.append((name, list(values[1:])))
            uc.reg_write(UC_X86_REG_ESP, esp + 4)
            uc.reg_write(UC_X86_REG_EAX, fn(list(values[1:])) & 0xFFFFFFFF)
            uc.reg_write(UC_X86_REG_EIP, values[0])
        return self.uc.hook_add(UC_HOOK_CODE, on_entry, begin=va, end=va)

    def drop_hook(self, hook, va):
        """Undo one hook_function() / stub_function() at `va`: the original code there runs again (the
        block is dropped from the translation cache first, so the hooked version does not linger)."""
        self.uc.hook_del(hook)
        self.uc.ctl_remove_cache(va, va)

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
    source DC.  Blits whose source rectangle leaves the bitmap are flagged in `out_of_bounds` - GDI's
    answer there is undefined by contract, but measured on this machine (Windows 11, a DIB section and
    a compatible bitmap alike: tests/gdi_oob.py, run by tools/test.py) it copies what the bitmap holds and
    leaves the rest of the destination alone, which is what the reference frames assume."""

    def __init__(self, e, size_of=None):
        self.e = e
        self.size_of = size_of or (lambda res_id: None)      # resource id -> (w, h); None = no such bitmap
        self.selected = {}                                    # dc -> selected handle
        self.blits = []                                       # Blit of the current message
        self.out_of_bounds = []                               # Blit reading outside their bitmap
        self.odd = []                                         # calls the model cannot make sense of

    def api(self, name, a):
        if name in ("LoadBitmapA", "LoadImageA"):
            res_id = a[1] if name == "LoadBitmapA" else a[3]
            # NULL for a resource the EXE does not have, as the real LoadBitmapA answers
            return 0x10000 + (res_id & 0xFFFF) if res_id <= 0xFFFF and self.size_of(res_id) else 0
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
            if hdc in self.selected and obj:
                prev, self.selected[hdc] = self.selected[hdc], obj
                return prev
            if hdc not in self.selected:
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
        """Resource id of the bitmap selected into DC `hdc` (None if unknown or none)."""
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


def _s32(v):
    return v - 0x100000000 if v & 0x80000000 else v


WSPRINTF = re.compile(r"%([-+0 #]*)(\d+)?(?:\.(\d+))?([ds])")


def cdecl_wsprintf(e):
    """What the original's wsprintfA call wrote: (length, text).  wsprintfA is cdecl, so dest, format
    and the arguments are all on the stack the stub was entered on.  %d and %s with the CRT's flags and
    width are understood, nothing else (the originals use nothing else)."""
    esp = e.stub_esp
    text = e.cstr(e.u32(esp + 8)).decode("cp932")
    at, out, pos = 12, "", 0
    for m in WSPRINTF.finditer(text):
        out += text[pos:m.start()]
        value = _s32(e.u32(esp + at))
        at += 4
        width = m.group(2) or ""
        if m.group(4) == "d":
            out += ("%" + m.group(1) + width + "d") % value
        else:
            out += ("%" + ("-" if "-" in m.group(1) else "") + width + "s") % e.cstr(value).decode("cp932")
        pos = m.end()
    out += text[pos:]
    data = out.encode("cp932")
    e.wr(e.u32(esp + 4), data + b"\0")
    return len(data), out


class CalendarOracle:
    """The original CALENDAR<n> window procedures (the month window and its "memo" pop-up), interpreted
    over the handle-level GDI model.  CALENDAR1 and CALENDAR2 share their code and global addresses and
    differ only in constants, so everything below is the same for both.

    The month on display and "today" are the two inputs of a frame: show() walks there one month at a
    time, exactly as the ◀ ▶ buttons do (each step rebuilds the day grid in the original), set_today()
    writes the date the original read once in WM_CREATE.  grid() returns what the original computed:
    42 cells of day number and day type (0 weekday, 1 Saturday, 2 Sunday, 3 holiday).

    The original only accepts the years 2000..2010: outside them the grid builder answers FALSE and the
    month does not change - which on a machine set to any later year made the window destroy itself on
    creation."""

    MAIN_WNDPROC, MEMO_WNDPROC, ACTION, REGION_BUILDER = 0x401AA0, 0x4027A0, 0x401210, 0x401740
    FOPEN, FREAD, FWRITE, FCLOSE = 0x40300E, 0x402F06, 0x403264, 0x402EB0     # its statically linked CRT's
    G_DAY, G_TYPE = 0x411338, 0x41149C                 # 42 bytes each
    G_SHOW_Y, G_SHOW_M = 0x4115A0, 0x4115A4
    G_TODAY_Y, G_TODAY_M, G_TODAY_D = 0x411368, 0x41136C, 0x411370
    G_SEL_Y, G_SEL_M, G_SEL_D = 0x411490, 0x411494, 0x411498
    G_MEMO, MEMO_RECORD = 0x40DCB8, 450                # 31 records of 450 bytes, one per day
    NAME_BUF = 0x4114C8                                # "<yyyy><mm>.dat" of the month built last
    WM_DRAWITEM, WM_COMMAND, WM_LBUTTONDOWN = 0x002B, 0x0111, 0x0201

    def __init__(self, variant, today=(2003, 2, 23)):
        self.variant = variant
        self.e = PeEmu("CALENDAR/CALENDAR%d.EXE" % variant)
        self.hwnd, self.memo_hwnd, self.inst, self.paint_dc = 0x100, 0x200, 0x400000, 0x777
        self.today = today
        self.cursor = (0, 0)
        self.screen = (1920, 1080)                      # GetSystemMetrics(0 / 1)
        self.windows, self.classes = [], []             # every CreateWindowExA / RegisterClassExA
        self.texts = []                                 # SetWindowTextA texts of the current message
        self.file_handle = 0                            # what the original's fopen() answers: 0 = no file
        self.gdi = GdiModel(self.e, lambda res_id: bitmap_size(self.e.pe, res_id))
        self.e.on_api = self.api
        # The stdio wrappers of its CRT are answered by the model: every grid it builds opens the
        # month's memo file and reads it whole, SAVE writes it whole.
        whole = lambda a: a[1] * a[2] if a[3] else 0
        self.e.hook_function(self.FOPEN, "fopen", 2, lambda a: self.file_handle)
        self.e.hook_function(self.FREAD, "fread", 4, whole)
        self.e.hook_function(self.FWRITE, "fwrite", 4, whole)
        self.e.hook_function(self.FCLOSE, "fclose", 1, lambda a: 0)
        # The region builder (0x401740) copies the loaded bitmap into a compatible bitmap and reads it
        # back with one GetPixel per pixel to cut a window region out of the colour key.  Its result is
        # not part of any recorded frame, and the model's DCs do not carry pixel copies, so it is
        # skipped: the rebuild derives the same shape from the key colour itself.
        self.e.stub_function(self.REGION_BUILDER, 0)
        self.message(WM_CREATE, self.inst)

    def api(self, name, a):
        e = self.e
        if name == "GetLocalTime":
            y, m, d = self.today
            e.wr(a[0], struct.pack("<8H", y, m, 0, d, 0, 0, 0, 0))
            return 0
        if name == "GetWindowLongA":
            return self.inst if a[1] == 0xFFFFFFFA else 0            # GWL_HINSTANCE
        if name == "GetCursorPos":
            e.wr(a[0], struct.pack("<ii", *self.cursor))
            return 1
        if name == "BeginPaint":
            e.wr(a[1], struct.pack("<I", self.paint_dc))             # ps.hdc
            return self.paint_dc
        if name == "wsprintfA":
            # the one format the calendar uses: its memo file name "%d%.2d.dat" of (year, month),
            # which follow the format on the stack
            buf, fmt = a[0], struct.unpack("<I", bytes(e.uc.mem_read(self.e.stub_esp + 8, 4)))[0]
            assert e.cstr(fmt) == b"%d%.2d.dat", e.cstr(fmt)
            year, month = struct.unpack("<2I", bytes(e.uc.mem_read(self.e.stub_esp + 12, 8)))
            text = b"%d%02d.dat" % (_s32(year), month)
            e.wr(buf, text + b"\0")
            return len(text)
        if name == "CreateWindowExA":
            win = {"class": e.cstr(a[1], 64).decode("ascii", "replace"), "text": e.cstr(a[2], 64) if a[2] else b"",
                   "style": a[3], "x": _s32(a[4]), "y": _s32(a[5]), "w": _s32(a[6]), "h": _s32(a[7]),
                   "parent": a[8], "id": a[9]}
            win["hwnd"] = e.new_handle()
            self.windows.append(win)
            return win["hwnd"]
        if name == "RegisterClassExA":
            wc = a[0]                                                 # WNDCLASSEXA: wndproc +8, name +40
            self.classes.append({"name": e.cstr(e.u32(wc + 40)).decode("ascii", "replace"), "wndproc": e.u32(wc + 8),
                                 "style": e.u32(wc + 4)})
            return 1
        if name == "SetWindowTextA":
            self.texts.append(e.cstr(a[1]).decode("cp932", "replace") if a[1] else "")
            return 1
        if name == "SendMessageA":
            self.events.append(("SendMessageA", [_s32(v) for v in a[:3]]))
            return 0
        if name in ("PatBlt", "SetWindowRgn", "SetWindowPos", "Shell_NotifyIconA", "DestroyWindow", "PostQuitMessage",
                    "InvalidateRect", "PostMessageA", "SetForegroundWindow", "TrackPopupMenu", "ShowWindow",
                    "GetWindowRect"):
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "GetSystemMetrics":
            return self.screen[a[0]] if 0 <= a[0] < 2 else 0
        if name == "HeapAlloc":
            return e.malloc(a[2])
        if name in ("LoadMenuA", "GetSubMenu", "CreatePolyPolygonRgn", "CreateFontA", "LoadIconA", "LoadCursorA"):
            return e.new_handle()
        if name == "DefWindowProcA":
            return 1                                                  # WM_NCHITTEST of a plain popup: HTCLIENT
        return self.gdi.api(name, a)

    # ------------------------------------------------------------------ the month window
    def message(self, msg, wparam=0, lparam=0):
        self.gdi.blits, self.events, self.texts = [], [], []
        self.e.call(self.MAIN_WNDPROC, [self.hwnd, msg, wparam, lparam])
        return list(self.gdi.blits)

    def paint(self):
        """One WM_PAINT of the month window; -> [Blit] (plate, plaques, day numbers, today's marker)."""
        return self.message(WM_PAINT)

    def draw_item(self, ctl_id, selected):
        """WM_DRAWITEM for one of the five owner-drawn buttons; -> [Blit] into the button's DC."""
        dis = self.e.malloc(48)                                       # DRAWITEMSTRUCT
        self.e.wr(dis, struct.pack("<7I", 0, ctl_id, 0, 1, 1 if selected else 0, 0x300, self.paint_dc) +
                  struct.pack("<4iI", 0, 0, 0, 0, 0))
        return self.message(self.WM_DRAWITEM, ctl_id, dis)

    def shown(self):
        return self.e.u32(self.G_SHOW_Y), self.e.u32(self.G_SHOW_M)

    def selected(self):
        return tuple(_s32(self.e.u32(va)) for va in (self.G_SEL_Y, self.G_SEL_M, self.G_SEL_D))

    def grid(self):
        """What the original computed for the month on display: (year, month, days[42], types[42])."""
        y, m = self.shown()
        return y, m, list(self.e.rd(self.G_DAY, 42)), list(self.e.rd(self.G_TYPE, 42))

    def step(self, action):
        """One button press (1 ◀ month, 2 ▶ month, 3 ◀ year, 4 ▶ year; 0 = today); -> TRUE if in range.
        The original's signature is (int* year_month, int action)."""
        return self.e.call(self.ACTION, [self.G_SHOW_Y, action]) & 0xFF

    def show(self, year, month):
        """Walk to (year, month) one ◀ / ▶ press at a time, as the buttons do; each step rebuilds the grid.
        False when the original would refuse (outside 2000/1 .. 2010/12).  The buttons never ask for such
        a step; the function behind them would move the month and then fail to rebuild the grid."""
        if not (2000, 1) <= (year, month) <= (2010, 12):
            return False
        for _ in range(400):
            current = self.shown()
            if current == (year, month):
                return True
            self.step(1 if current > (year, month) else 2)
            if self.shown() == current:
                return False
        return False

    def set_today(self, year, month, day):
        for va, v in ((self.G_TODAY_Y, year), (self.G_TODAY_M, month), (self.G_TODAY_D, day)):
            self.e.set_u32(va, v)

    def click(self, x, y):
        """WM_LBUTTONDOWN at client (x, y) on a window with nothing selected: -> (year, month, day) the
        original selected afterwards, or None when the click did not reach the grid.  An empty cell
        selects day 0; the strip right of the grid and its last row make the original read past its
        42-cell array and "select" whatever byte lies there."""
        for va in (self.G_SEL_Y, self.G_SEL_M, self.G_SEL_D):
            self.e.set_u32(va, 0)
        self.cursor = (x, y)
        self.message(self.WM_LBUTTONDOWN)
        return self.selected() if self.e.u32(self.G_SEL_Y) else None

    # ------------------------------------------------------------------ the memo window
    def memo_message(self, msg, wparam=0, lparam=0):
        self.gdi.blits, self.events, self.texts = [], [], []
        self.e.call(self.MEMO_WNDPROC, [self.memo_hwnd, msg, wparam, lparam])
        return list(self.gdi.blits)

    def memo_create(self):
        return self.memo_message(WM_CREATE, self.inst)

    def memo_paint(self):
        return self.memo_message(WM_PAINT)

    def memo_draw(self, ctl_id, selected):
        """WM_DRAWITEM for SAVE (1010) or EXIT (1011); -> [Blit] into the button's DC."""
        dis = self.e.malloc(48)
        self.e.wr(dis, struct.pack("<7I", 0, ctl_id, 0, 1, 1 if selected else 0, 0x300, self.paint_dc) +
                  struct.pack("<4iI", 0, 0, 0, 0, 0))
        return self.memo_message(self.WM_DRAWITEM, ctl_id, dis)

    def set_memo(self, day, text):
        """Bytes of the memo of `day` (1..31), where the original keeps them."""
        self.e.wr(self.G_MEMO + self.MEMO_RECORD * (day - 1), text + b"\0" * (self.MEMO_RECORD - len(text)))

    # ------------------------------------------------------------------ the memo file
    def file_calls(self):
        """The stdio calls of the last call into the original: [(name, [args])]."""
        return [(name, list(args)) for name, args in self.e.log if name in ("fopen", "fread", "fwrite", "fclose")]

    def file_name(self):
        """The memo file name the original made for the month it built last ("%d%.2d.dat")."""
        return self.e.cstr(self.NAME_BUF, 64).decode("ascii", "replace")

    def select(self, year, month, day):
        for va, v in ((self.G_SEL_Y, year), (self.G_SEL_M, month), (self.G_SEL_D, day)):
            self.e.set_u32(va, v)

    def memo_save(self):
        """WM_COMMAND of the memo window's SAVE button; -> (where the edit text went, its limit)."""
        self.memo_message(self.WM_COMMAND, 1010)
        calls = [(name, list(args)) for name, args in self.e.log if name == "GetWindowTextA"]
        assert len(calls) == 1, calls
        return calls[0][1][1], calls[0][1][2]


class CalculatorOracle:
    """The original CALCULATOR<n> window procedure, interpreted over the handle-level GDI model.

    CALCULATOR1 and CALCULATOR2 are the same code over the same globals; they differ in constants
    (the window's size, the keys' rectangles, where the digits go) and in which key got which id.

    The keys were owner-drawn BUTTON windows: press() sends the WM_COMMAND a click on one of them
    made, draw_item() the WM_DRAWITEM it answered, key() the WM_KEYDOWN the original also took (it
    clicks a key for it).  What the original keeps - the strings its panels show, its flags - is
    read back from its globals; put() writes them, so a paint can be recorded for any state.
    """

    WNDPROC, COMMAND, KEYBOARD = 0x401D20, 0x4027D0, 0x403860
    COMPUTE, APPEND, RESET, HAS_POINT = 0x401000, 0x403260, 0x403350, 0x403330
    MAKE_BUTTON, REGION_BUILDER = {1: 0x403650, 2: 0x4035E0}, {1: 0x4036C0, 2: 0x403650}
    SIZE = {1: (315, 191), 2: (190, 115)}              # the window, which is also the body bitmap
    # its state: six 32-byte strings, then the flags
    G_EXPRESSION, G_ENTRY, G_DISPLAY, G_MEMORY, G_LINE_B, G_LINE_C = 0x40D9D8, 0x40D9F8, 0x40DA18, 0x40DA38, 0x40DA58, 0x40DA78
    G_PREVOP, G_FLAG_M, G_OK, G_HAS_POINT, G_PENDING, G_FLAG_E, G_MODE = (
        0x40DA98, 0x40DA99, 0x40DA9C, 0x40DAA0, 0x40DAA1, 0x40DAA2, 0x40DAA3)
    G_BUTTONS, G_SHOW_DIGITS = 0x40D974, 0x40DB18      # the keys' window handles by index; 0 = still the start picture
    WM_CREATE, WM_DESTROY, WM_DRAWITEM, WM_KEYDOWN, WM_TIMER, WM_NCHITTEST, WM_RBUTTONDOWN = (
        0x0001, 0x0002, 0x002B, 0x0100, 0x0113, 0x0084, 0x0204)
    WM_TRAY = 0x8064                                     # the tray icon's callback message (lParam = the mouse message)
    VK_SHIFT, VK_CONTROL = 0x10, 0x11

    def __init__(self, variant):
        self.variant = variant
        self.e = PeEmu("CALCULATOR/CALCULATOR%d.EXE" % variant)
        self.hwnd, self.inst, self.paint_dc = 0x100, 0x400000, 0x777
        self.cursor = (0, 0)
        self.rect = (0, 0) + self.SIZE[variant]         # GetWindowRect's answer
        self.screen = (1920, 1080)
        self.keys = {}                                   # what GetKeyState answers, by virtual key
        self.windows, self.classes = [], []
        self.gdi = GdiModel(self.e, lambda res_id: bitmap_size(self.e.pe, res_id))
        self.e.on_api = self.api
        # as with the calendars: the region builder reads the body bitmap back pixel by pixel to cut the
        # window region out of the colour key; the rebuild takes the same shape from the key itself
        self.e.stub_function(self.REGION_BUILDER[variant], 0)
        self.commands = []                               # (wparam, lparam) of every call of the key handler

        def on_command(uc, _address, _size, _user):
            esp = uc.reg_read(UC_X86_REG_ESP)
            self.commands.append(struct.unpack("<2I", bytes(uc.mem_read(esp + 4, 8))))
        self.e.uc.hook_add(UC_HOOK_CODE, on_command, begin=self.COMMAND, end=self.COMMAND)
        self.message(WM_CREATE, self.inst)

    def api(self, name, a):
        e = self.e
        if name == "GetWindowLongA":
            return self.inst if a[1] == 0xFFFFFFFA else 0            # GWL_HINSTANCE
        if name == "GetCursorPos":
            e.wr(a[0], struct.pack("<ii", *self.cursor))
            return 1
        if name == "BeginPaint":
            e.wr(a[1], struct.pack("<I", self.paint_dc))             # ps.hdc
            return self.paint_dc
        if name == "GetWindowRect":
            e.wr(a[1], struct.pack("<4i", *self.rect))
            return 1
        if name == "GetKeyState":
            return self.keys.get(a[0], 0)
        if name == "GetSystemMetrics":
            return self.screen[a[0]] if 0 <= a[0] < 2 else 0
        if name == "GetPrivateProfileIntA":
            self.events.append((name, [e.cstr(v).decode("cp932", "replace") if v else None for v in a[:2]] + [_s32(a[2])]))
            return a[2]                                             # the default: no ini is read here
        if name == "GetPrivateProfileStringA":
            text = e.cstr(a[2]) if a[2] else b""
            e.wr(a[3], text + b"\0")
            return len(text)
        if name == "CreateWindowExA":
            win = {"class": e.cstr(a[1], 64).decode("ascii", "replace"), "text": e.cstr(a[2], 64) if a[2] else b"",
                   "style": a[3], "x": _s32(a[4]), "y": _s32(a[5]), "w": _s32(a[6]), "h": _s32(a[7]),
                   "parent": a[8], "id": a[9]}
            win["hwnd"] = e.new_handle()
            self.windows.append(win)
            return win["hwnd"]
        if name == "RegisterClassExA":
            wc = a[0]                                                 # WNDCLASSEXA: wndproc +8, name +40
            self.classes.append({"name": e.cstr(e.u32(wc + 40)).decode("ascii", "replace"), "wndproc": e.u32(wc + 8),
                                 "style": e.u32(wc + 4)})
            return 1
        if name in ("HeapAlloc", "LoadMenuA", "GetSubMenu", "LoadIconA", "LoadCursorA", "CreatePolyPolygonRgn"):
            return e.malloc(a[2]) if name == "HeapAlloc" else e.new_handle()
        if name in ("SendMessageA", "PostMessageA"):
            # the keyboard handler clicks a key through these: (window, message, wparam, lparam)
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name in ("WritePrivateProfileStringA",):
            self.events.append((name, [e.cstr(v).decode("cp932", "replace") if v else None for v in a[:3]]))
            return 1
        if name in ("Sleep", "SetFocus", "SetForegroundWindow", "SetWindowLongA", "CallWindowProcA", "KillTimer",
                    "SetWindowRgn", "ShowWindow", "UpdateWindow", "DestroyWindow", "PostQuitMessage", "TrackPopupMenu",
                    "SetTimer", "Shell_NotifyIconA", "InvalidateRect", "SetWindowPos", "PatBlt", "GetMenu",
                    "AppendMenuA", "CreatePopupMenu"):
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "DefWindowProcA":
            # the default hit test: inside the window's rectangle is its client area, outside nothing
            if a[1] == self.WM_NCHITTEST:
                x, y = _s32(a[3] & 0xFFFF), _s32((a[3] >> 16) & 0xFFFF)
                return 1 if 0 <= x < self.rect[2] and 0 <= y < self.rect[3] else -1
            return 1
        return self.gdi.api(name, a)

    def message(self, msg, wparam=0, lparam=0):
        self.gdi.blits, self.events = [], []
        self.e.call(self.WNDPROC, [self.hwnd, msg, wparam, lparam])
        return list(self.gdi.blits)

    def text(self, va):
        """One of the original's 32-byte strings, as text."""
        return self.e.cstr(va, 32).decode("latin-1")

    # ------------------------------------------------------------------ what it shows
    def state(self):
        """What the original keeps, as a dict: its six strings (the big display, the memory, the
        two tape lines, the expression, the entry) and its flags (M shown, the E state, digits
        shown, the operator waiting, fine / error, a point typed, an operator pending, the mode)."""
        e = self.e
        return {"display": self.text(self.G_DISPLAY), "memory": self.text(self.G_MEMORY),
                "line_b": self.text(self.G_LINE_B), "line_c": self.text(self.G_LINE_C),
                "expression": self.text(self.G_EXPRESSION), "entry": self.text(self.G_ENTRY),
                "flag_m": e.rd(self.G_FLAG_M, 1)[0], "flag_e": e.rd(self.G_FLAG_E, 1)[0],
                "show": e.rd(self.G_SHOW_DIGITS, 1)[0], "prevop": e.rd(self.G_PREVOP, 1)[0],
                "ok": _s32(e.u32(self.G_OK)), "has_point": e.rd(self.G_HAS_POINT, 1)[0],
                "pending": e.rd(self.G_PENDING, 1)[0], "mode": e.rd(self.G_MODE, 1)[0]}

    def put(self, display=None, line_b=None, line_c=None, flag_m=None, flag_e=None, show=None):
        """Writes what state() reads (any subset), so that paint() can be asked about any state."""
        e = self.e
        for text, va in ((display, self.G_DISPLAY), (line_b, self.G_LINE_B), (line_c, self.G_LINE_C)):
            if text is not None:
                assert len(text) < 32
                e.wr(va, text.encode("latin-1") + b"\0" * (32 - len(text)))
        for value, va in ((flag_m, self.G_FLAG_M), (flag_e, self.G_FLAG_E), (show, self.G_SHOW_DIGITS)):
            if value is not None:
                e.wr(va, bytes([value]))

    def paint(self):
        """One WM_PAINT; -> [Blit]."""
        return self.message(WM_PAINT)

    def power_on(self):
        """The one WM_TIMER the original arms at creation, a second later: the face it opens with
        (the star map) gives way to the calculator's, and the keys answer from here on."""
        self.message(WM_TIMER, 1)

    def buttons(self):
        """{id: (x, y, w, h)} of the original's key windows."""
        return {w["id"]: (w["x"], w["y"], w["w"], w["h"]) for w in self.windows if w["class"] == "BUTTON"}

    def order(self):
        """The keys' ids in the order the original created them (its keyboard handler's index)."""
        return [w["id"] for w in self.windows if w["class"] == "BUTTON"]

    def draw_item(self, ctl_id, selected):
        """WM_DRAWITEM for one of the keys; -> [Blit] into the key's DC.  The original draws a key
        pressed only while it is selected AND focused (ODS_SELECTED | ODS_FOCUS), as a clicked
        BUTTON is once it has taken the focus."""
        dis = self.e.malloc(48)                                       # DRAWITEMSTRUCT
        self.e.wr(dis, struct.pack("<7I", 4, ctl_id, 0, 1, 0x11 if selected else 0, 0x300, self.paint_dc) +
                  struct.pack("<4iI", 0, 0, 0, 0, 0))
        return self.message(self.WM_DRAWITEM, ctl_id, dis)

    # ------------------------------------------------------------------ what it takes
    def press(self, ctl_id):
        """A click on the key `ctl_id`: its WM_COMMAND; -> True if the original repainted."""
        hwnd = next(w["hwnd"] for w in self.windows if w["id"] == ctl_id and w["class"] == "BUTTON")
        self.message(WM_COMMAND, ctl_id, hwnd)
        return any(name == "InvalidateRect" for name, _ in self.events)

    def key(self, vk, shift=False, control=False):
        """A WM_KEYDOWN of virtual key `vk` with Shift / Ctrl held or not; -> the key id the
        original clicks for it, or None when it answers nothing to it."""
        self.keys = {self.VK_SHIFT: 0x8001 if shift else 0, self.VK_CONTROL: 0x8001 if control else 0}
        self.message(self.WM_KEYDOWN, vk)
        clicks = [a[0] for name, a in self.events if name == "SendMessageA" and a[1] == 0x0201]
        assert len(clicks) <= 1, clicks
        return next((w["id"] for w in self.windows if w["hwnd"] == clicks[0]), None) if clicks else None

    def hit_test(self, x, y):
        """WM_NCHITTEST at (x, y) in the window; -> the original's answer (signed, as Windows takes it)."""
        self.cursor = (x, y)
        self.e.call(self.WNDPROC, [self.hwnd, self.WM_NCHITTEST, 0, ((y & 0xFFFF) << 16) | (x & 0xFFFF)])
        result = self.e.uc.reg_read(UC_X86_REG_EAX) & 0xFFFF
        return result - 0x10000 if result & 0x8000 else result

    def right_click(self):
        """WM_RBUTTONDOWN on the window (outside the keys): the tray menu; -> [event]."""
        self.message(self.WM_RBUTTONDOWN, 0, 0)
        return list(self.events)

    def tray(self, mouse_message):
        """The tray icon's callback (lParam = the mouse message); -> [event]."""
        self.message(self.WM_TRAY, 1, mouse_message)
        return list(self.events)

    def destroy(self):
        """WM_DESTROY: position saved, tray icon removed, quit posted; -> [event]."""
        self.message(self.WM_DESTROY, 0, 0)
        return list(self.events)

    def compute(self, a, op, b):
        """The original's string arithmetic, called directly: dest = a <op> b (op 0..3 = + - * /);
        -> (what it wrote, its return value: 1 = fine, -1 = error)."""
        e = self.e
        dest, va, vb = e.malloc(64), e.malloc(32), e.malloc(32)
        e.wr(va, a.encode("latin-1") + b"\0")
        e.wr(vb, b.encode("latin-1") + b"\0")
        ret = e.call(self.COMPUTE, [dest, va, vb, op])
        return e.cstr(dest, 64).decode("latin-1"), _s32(ret)


class PhotoStandOracle:
    """The original PHOTOSTAND<n> window procedure, interpreted over the handle-level GDI model.

    PHOTOSTAND1 and PHOTOSTAND2 are the same code; they differ in constants (the window's size, the
    strips' width, the EXIT plate's rectangles).

    A photo stand is a frame of four strips around a picture: the picture a BMP file holds, centred
    on the canvas at its own size (a larger one is cropped by the frame) - or plain white until a
    file is chosen.  The EXIT plate is an owner-drawn BUTTON: draw_item() is the WM_DRAWITEM it
    answered, plate_click() the WM_COMMAND a click on it sent (which closes the window).
    settings() is what WinMain read from the ini before the window existed, frame() runs the
    WM_COMMAND of a menu entry 'フレーム１..３', pick() the one of '画像選択'.
    """

    WNDPROC, READ_SETTINGS, SAVE_SETTINGS = 0x4014A0, 0x401000, 0x401160
    TABLE = 0x407088                    # per frame style: the plate's x, y, w, h and the row of its pressed look
    SIZE = {1: (500, 400), 2: (300, 240)}   # the window (= what size() reads off its back buffer)
    G_X, G_Y = 0x4095A8, 0x4095AC       # where the window opens
    G_FILE, G_PICTURE, G_BITMAP = 0x409738, 0x409718, 0x409720      # the path (ANSI, 260), the HBITMAP, its BITMAP
    G_PLATE, G_TYPE = 0x4096B4, 0x409840                             # the plate's window, the frame style
    PLATE, STRIPS_UPRIGHT, STRIPS_ACROSS = 101, 102, 103
    PICTURE = 1000                    # how a recorded blit names the user's picture (its handle reads as 0x10000)
    WM_CREATE, WM_DESTROY, WM_PAINT, WM_DRAWITEM, WM_NCHITTEST, WM_COMMAND = (0x0001, 0x0002, 0x000F, 0x002B, 0x0084,
                                                                              0x0111)
    WM_NCRBUTTONDOWN, WM_TRAY = 0x00A4, 0x8064
    PLATE_CLICK, PICK, FRAME_FIRST = 100, 40001, 40002
    LR_LOADFROMFILE = 0x10

    def __init__(self, variant, ini=None, screen=(1920, 1080)):
        self.variant = variant
        self.e = PeEmu("PHOTOSTAND/PHOTOSTAND%d.EXE" % variant)
        self.hwnd, self.inst, self.paint_dc = 0x100, 0x400000, 0x777
        self.rect = (0, 0) + self.SIZE[variant]     # GetWindowRect's answer, for the default hit test
        self.screen, self.folder, self.ini = screen, "C:\\GAME\\", dict(ini or {})
        self.pictures = {}              # path -> (w, h) of the bitmap LoadImageA makes of that file
        self.pick_answer = None         # what GetOpenFileNameA answers: a path, or None = cancelled
        self.cursor = (300, 200)
        self.windows, self.events = [], []
        self.gdi = GdiModel(self.e, lambda res_id: bitmap_size(self.e.pe, res_id))
        self.e.on_api = self.api
        # as WinMain leaves it before the window exists: no file, then whatever the ini says
        self.e.wr(self.G_FILE, b"no\0" + b"\0" * 0x102)
        self.events = []
        self.e.call(self.READ_SETTINGS)
        self.start_reads = list(self.events)
        self.start = self.settings()
        self.message(WM_CREATE, self.inst)

    def api(self, name, a):
        e = self.e
        if name == "GetWindowLongA":
            return self.inst if a[1] == 0xFFFFFFFA else 0            # GWL_HINSTANCE
        if name == "wsprintfA":                                      # cdecl: (dest, format, ...)
            esp = e.stub_esp
            text, at, out = self.cstr(e.u32(esp + 8)).decode("cp932"), 12, ""
            i = 0
            while i < len(text):
                if text[i] == "%" and i + 1 < len(text) and text[i + 1] in "ds":   # all the originals ever use
                    out += str(_s32(e.u32(esp + at))) if text[i + 1] == "d" else self.cstr(e.u32(esp + at)).decode("cp932")
                    at += 4
                    i += 2
                else:
                    out += text[i]
                    i += 1
            e.wr(e.u32(esp + 4), out.encode("cp932") + b"\0")
            return len(out)
        if name == "GetCurrentDirectoryA":
            data = self.folder.encode("cp932")
            e.wr(a[1], data + b"\0")
            return len(data)
        if name == "GetPrivateProfileIntA":
            key = (self.cstr(a[0]).decode("cp932"), self.cstr(a[1]).decode("cp932"))
            self.events.append((name, [key[0], key[1], _s32(a[2])]))
            return int(self.ini[key]) if key in self.ini else _s32(a[2])
        if name == "GetPrivateProfileStringA":
            key = (self.cstr(a[0]).decode("cp932"), self.cstr(a[1]).decode("cp932"))
            self.events.append((name, [key[0], key[1], self.cstr(a[2]).decode("cp932") if a[2] else ""]))
            text = self.ini.get(key, self.cstr(a[2]) if a[2] else b"")
            text = text if isinstance(text, bytes) else text.encode("cp932")
            e.wr(a[3], text + b"\0")
            return len(text)
        if name == "WritePrivateProfileStringA":
            self.events.append((name, [self.cstr(v).decode("cp932", "replace") if v else None for v in a[:3]]))
            return 1
        if name == "GetSystemMetrics":
            return self.screen[a[0]] if 0 <= a[0] < 2 else 0
        if name == "GetCursorPos":
            e.wr(a[0], struct.pack("<ii", *self.cursor))
            return 1
        if name == "BeginPaint":
            e.wr(a[1], struct.pack("<I", self.paint_dc))            # ps.hdc
            return self.paint_dc
        if name == "CreateWindowExA":
            win = {"class": e.cstr(a[1], 64).decode("ascii", "replace"),
                   "style": a[3], "x": _s32(a[4]), "y": _s32(a[5]), "w": _s32(a[6]), "h": _s32(a[7]),
                   "parent": a[8], "id": a[9]}
            win["hwnd"] = e.new_handle()
            self.windows.append(win)
            self.events.append((name, [win["class"], win["style"], win["x"], win["y"], win["w"], win["h"], win["id"]]))
            return win["hwnd"]
        if name == "RegisterClassExA":
            wc = a[0]                                                 # WNDCLASSEXA: wndproc +8, name +40
            self.events.append((name, [e.cstr(e.u32(wc + 40)).decode("ascii", "replace")]))
            return 1
        if name == "MoveWindow":
            self.events.append((name, [_s32(v) for v in a]))
            for win in self.windows:
                if win["hwnd"] == a[0]:
                    win["x"], win["y"], win["w"], win["h"] = _s32(a[1]), _s32(a[2]), _s32(a[3]), _s32(a[4])
            return 1
        if name == "LoadImageA" and a[5] & self.LR_LOADFROMFILE:
            path = self.cstr(a[1]).decode("cp932")
            size = self.pictures.get(path)
            self.events.append((name, [path, size]))
            if size is None:
                return 0                                             # no such file, or not a bitmap: LoadImage answers NULL
            self.picture_size = size
            return 0x20000
        if name == "GetObjectA" and a[0] == 0x20000:
            w, h = self.picture_size
            e.wr(a[2], struct.pack("<4lHH", 0, w, h, w * 4, 1, 24) + struct.pack("<I", 0))   # BITMAP
            return a[1]
        if name == "GetOpenFileNameA":
            ofn = a[0]
            strings = []                                              # the filter's pairs, up to the empty pair
            at = e.u32(ofn + 12)
            while at and e.cstr(at, 80):
                strings.append(self.cstr(at, 80).decode("cp932"))
                at += len(e.cstr(at, 80)) + 1
            self.events.append((name, {"filter": strings, "defext": self.cstr(e.u32(ofn + 60), 16).decode("cp932"),
                                       "flags": e.u32(ofn + 52), "size": e.u32(ofn + 32)}))
            if self.pick_answer is None:
                return 0                                              # cancelled
            data = self.pick_answer.encode("cp932") + b"\0"
            assert len(data) <= e.u32(ofn + 32), "the picked path does not fit what the original asked for"
            e.wr(e.u32(ofn + 28), data)
            return 1
        if name == "Shell_NotifyIconA":
            nid = a[1]
            self.events.append((name, [_s32(a[0]), e.u32(nid + 16), self.cstr(nid + 24, 128).decode("cp932", "replace")]))
            return 1
        if name in ("CheckMenuRadioItem", "TrackPopupMenu"):
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name in ("LoadMenuA", "GetSubMenu", "LoadIconA", "LoadCursorA", "CreateMutexA"):
            return e.new_handle()
        if name in ("DestroyWindow", "PostQuitMessage", "InvalidateRect", "DeleteObject", "DeleteDC", "ReleaseDC",
                    "SetForegroundWindow", "ReleaseMutex", "CloseHandle", "PatBlt", "EndPaint"):
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "DefWindowProcA":
            # the default hit test: inside the window's rectangle is its client area, outside nothing
            if a[1] == self.WM_NCHITTEST:
                x, y = _s32(a[3] & 0xFFFF), _s32((a[3] >> 16) & 0xFFFF)
                return 1 if 0 <= x < self.rect[2] and 0 <= y < self.rect[3] else -1
            return 1
        return self.gdi.api(name, a)

    def cstr(self, va, maxlen=520):
        return self.e.cstr(va, maxlen) if va else b""

    def message(self, msg, wparam=0, lparam=0):
        self.gdi.blits, self.events = [], []
        self.e.call(self.WNDPROC, [self.hwnd, msg, wparam, lparam])
        return [b._replace(bmp=self.PICTURE) if b.bmp == 0x10000 else b for b in self.gdi.blits]

    # ------------------------------------------------------------------ what it keeps
    def text(self, va):
        return self.e.cstr(va, 260).decode("cp932", "replace")

    def settings(self):
        """Where the window opens, with which frame style and which picture file."""
        e = self.e
        return {"x": _s32(e.u32(self.G_X)), "y": _s32(e.u32(self.G_Y)), "type": e.u32(self.G_TYPE),
                "file": self.text(self.G_FILE)}

    def table(self):
        """[(x, y, w, h, pressed_row)] of the EXIT plate, per frame style."""
        return [struct.unpack("<5i", self.e.rd(self.TABLE + 20 * i, 20)) for i in range(3)]

    def plate(self):
        """The EXIT plate's window: its id and where it last was moved to."""
        win = next(w for w in self.windows if w["class"] == "BUTTON")
        return {"id": win["id"], "rect": (win["x"], win["y"], win["w"], win["h"])}

    # ------------------------------------------------------------------ what it shows
    def paint(self, type, picture=None):
        """One WM_PAINT for frame style `type` (0..2) with a picture of `picture` = (w, h) pixels, or
        with none; -> [Blit] into the back buffer, the last one carrying the buffer to the window."""
        self.e.set_u32(self.G_TYPE, type)
        self.e.set_u32(self.G_PICTURE, 0x20000 if picture else 0)
        if picture:
            w, h = picture
            self.e.wr(self.G_BITMAP, struct.pack("<4lHH", 0, w, h, w * 4, 1, 24) + struct.pack("<I", 0))
        blits = self.message(WM_PAINT)
        assert not any(name == "LoadImageA" for name, _ in self.events)
        return blits

    def size(self):
        """(w, h) of the window, as its back buffer measures."""
        last = self.paint(0)[-1]
        return last.w, last.h

    def draw_item(self, type, selected):
        """WM_DRAWITEM for the EXIT plate of frame style `type`, shown pressed or not; -> [Blit]."""
        self.e.set_u32(self.G_TYPE, type)
        plate = next(w for w in self.windows if w["class"] == "BUTTON")
        dis = self.e.malloc(48)                                       # DRAWITEMSTRUCT
        self.e.wr(dis, struct.pack("<7I", 4, plate["id"], 0, 1, 1 if selected else 0, plate["hwnd"], self.paint_dc) +
                  struct.pack("<4iI", 0, 0, 0, 0, 0))
        return self.message(self.WM_DRAWITEM, self.PLATE_CLICK, dis)

    # ------------------------------------------------------------------ what it takes
    def frame(self, type):
        """The menu entry of frame style `type`: the plate moves to its place; -> where it went."""
        self.message(WM_COMMAND, self.FRAME_FIRST + type, 0)
        moves = [a for name, a in self.events if name == "MoveWindow"]
        return {"type": self.e.u32(self.G_TYPE), "move": tuple(moves[-1][1:5]) if moves else None,
                "repaint": any(name == "InvalidateRect" for name, _ in self.events)}

    def pick(self, path=None, size=None):
        """'画像選択': the file dialog answers `path` (or is cancelled when None); a file of `size`
        = (w, h) is a bitmap the original can load, of None one it cannot; -> what it keeps afterwards."""
        self.pick_answer = path
        if path is not None:
            self.pictures[path] = size
        self.message(WM_COMMAND, self.PICK, 0)
        return {"file": self.text(self.G_FILE), "picture": self.e.u32(self.G_PICTURE) != 0, "size": self.picture_size,
                "repaint": any(name == "InvalidateRect" for name, _ in self.events)}

    def plate_click(self):
        """A click on the EXIT plate; -> [event]."""
        self.message(WM_COMMAND, self.PLATE_CLICK, 0)
        return list(self.events)

    def menu(self):
        """WM_NCRBUTTONDOWN (what a right click arrives as: the face answers HTCAPTION); -> [event]."""
        self.message(self.WM_NCRBUTTONDOWN, 2, 0)
        return list(self.events)

    def tray(self, mouse_message):
        """The tray icon's callback (lParam = the mouse message); -> [event]."""
        self.message(self.WM_TRAY, 1, mouse_message)
        return list(self.events)

    def hit_test(self, x, y):
        """WM_NCHITTEST at (x, y) in the window; -> the original's answer (signed, as Windows takes it)."""
        self.cursor = (x, y)
        self.e.call(self.WNDPROC, [self.hwnd, self.WM_NCHITTEST, 0, ((y & 0xFFFF) << 16) | (x & 0xFFFF)])
        result = self.e.uc.reg_read(UC_X86_REG_EAX) & 0xFFFF
        return result - 0x10000 if result & 0x8000 else result

    def destroy(self):
        """WM_DESTROY: settings saved, objects deleted, tray icon removed, quit posted; -> [event]."""
        self.message(WM_DESTROY, 0, 0)
        return list(self.events)


class MascotOracle:
    """The original MASCOT window procedure and its 33 ms timer tick, interpreted over the handle-level
    GDI model.

    The mascot is one shaped 119 x 117 window - a fighter seen from above, one of two airframes, 24
    frames each (three banks of the frame table per direction) - that flies over the desktop: with
    'action' 0 it goes for the mouse cursor, with 'action' 1 for the foreground window.  Every tick()
    sets what the desktop answers during it and runs WM_TIMER, returning where the window went, which
    frame it shows, and every global the tick left behind.

    Its random numbers come from its own CRT (srand(time(0)) at creation): `seed` is what time()
    answers here.  The window regions are cut from the colour key with one GetPixel per pixel
    (REGION_BUILDER); they are not part of a recorded tick, so by default the builder is skipped - with
    regions=True it runs for real over the exported bitmaps and every region it builds is kept as the
    rectangles it was made of (region_rectangles()).

    `executed` collects the blocks of the mascot's own code (0x401000..0x4022ff) that every message ran,
    for a coverage report of what the recorded scenarios reach.
    """

    WNDPROC, TICK, REGION_BUILDER = 0x402190, 0x401000, 0x401E60
    TIME, SRAND, RAND = 0x402D5B, 0x402AC0, 0x402ACA                # its statically linked CRT's
    SECTORS = 0x40B1A0                 # 12 sectors of the heading -> (direction, bank) of the frame shown
    G_X, G_Y = 0x40FC60, 0x40FC64      # the window's place
    G_REGIONS = 0x40FC68               # 24 region handles [bank][direction]
    G_DIR, G_SUB = 0x40FCC8, 0x40FCCC  # the frame shown: direction 0..7, bank 0..2
    G_ANGLE = 0x40FCD8                 # float: the heading
    G_DX, G_DY = 0x40FCDC, 0x40FCE0    # its target
    G_TYPE, G_ACTION = 0x40FCE4, 0x40FCE8
    G_COUNT, G_STATE, G_TX, G_TY, G_PATIENCE = 0x40FCEC, 0x40FCF0, 0x40FCF4, 0x40FCF8, 0x40FCFC
    G_MODE, G_SIDE, G_CASE = 0x40FD04, 0x40FD00, 0x40FD08
    G_BITMAPS = 0x40FE10               # 24 bitmap handles [bank][direction]
    G_RAND = 0x40D084                  # its CRT's rand() seed
    SIZE = (119, 117)
    WM_TRAY, EXIT, MOUSE, WINDOW, SYLPH, MAVEN = 0x8064, 40001, 40002, 40003, 40006, 40007
    RT_RGN_COPY = 5

    def __init__(self, ini=None, screen=(1920, 1080), folder="C:\\GAME\\", seed=0, regions=False):
        self.e = PeEmu("MASCOT/MASCOT.EXE")
        self.hwnd, self.inst, self.paint_dc = 0x100, 0x400000, 0x777
        self.foreground, self.desktop, self.tray = 0x200, 0x300, 0x400
        self.screen, self.folder, self.ini = screen, folder, dict(ini or {})
        self.cursor, self.rects = (960, 540), {self.desktop: (0, 0) + screen, self.tray: (0, screen[1] - 40) + screen}
        self.windows, self.events, self.classes = [], [], []
        self.has_tray = True
        self.executed = set()                   # (address, size) of every block of its own code the ticks ran
        self.uc_hook = self.e.uc.hook_add(UC_HOOK_BLOCK, self._on_block, begin=0x401000, end=0x4022FF)
        self.copied, self.region_rects = {}, {}  # compatible bitmap -> the bitmap copied into it; region -> its rectangles
        self.pixels = {}                           # bitmap -> (r, g, b) rows, with regions=True
        self.gdi = GdiModel(self.e, lambda res_id: bitmap_size(self.e.pe, res_id))
        self.e.on_api = self.api
        self.e.hook_function(self.TIME, "time", 1, lambda a: seed)
        if regions:
            self.gdi.size_of = lambda res_id: self.SIZE if self._load_pixels(res_id) else None
        else:
            def skip_region(args):                                     # (hwnd, dc, w, h, HRGN *): a region of nothing
                self.e.set_u32(args[4], self.e.new_handle())
                return 0
            self.e.hook_function(self.REGION_BUILDER, "MakeRegion", 5, skip_region)
        self.message(WM_CREATE, self.inst)
        s = self.state()
        self.rects[self.hwnd] = (s["x"], s["y"], s["x"] + self.SIZE[0], s["y"] + self.SIZE[1])

    def _on_block(self, _uc, address, size, _):
        self.executed.add((address, size))

    def _load_pixels(self, res_id):
        if res_id not in self.pixels:
            path = ROOT / "src" / "res" / "assets" / "mascot" / ("bmp%d.bmp" % res_id)
            if not path.exists():
                return None
            sys.path.insert(0, str(ROOT / "tools"))
            from bmp_colors import read_bmp
            self.pixels[res_id] = read_bmp(path)[4]
        return True

    def api(self, name, a):
        e = self.e
        if name == "HeapAlloc":                                       # the CRT behind the region builder's malloc()
            return e.malloc(a[2])
        if name == "GetWindowLongA":
            return self.inst if a[1] == 0xFFFFFFFA else 0            # GWL_HINSTANCE
        if name == "wsprintfA":                                      # cdecl: (dest, format, ...)
            return cdecl_wsprintf(e)[0]
        if name == "GetCurrentDirectoryA":
            data = self.folder.encode("cp932")
            e.wr(a[1], data + b"\0")
            return len(data)
        if name == "GetPrivateProfileIntA":
            key = (e.cstr(a[0]).decode("cp932"), e.cstr(a[1]).decode("cp932"))
            self.events.append((name, [key[0], key[1], _s32(a[2]), e.cstr(a[3], 270).decode("cp932")]))
            return int(self.ini[key]) if key in self.ini else _s32(a[2])
        if name == "WritePrivateProfileStringA":
            self.events.append((name, [e.cstr(v).decode("cp932", "replace") if v else None for v in a[:3]]))
            return 1
        if name == "GetSystemMetrics":
            return self.screen[a[0]] if 0 <= a[0] < 2 else 0
        if name == "GetCursorPos":
            e.wr(a[0], struct.pack("<ii", *self.cursor))
            return 1
        if name == "GetForegroundWindow":
            return self.foreground
        if name == "GetDesktopWindow":
            return self.desktop
        if name == "GetLastError":
            return 0                                                  # the mutex is new: never ERROR_ALREADY_EXISTS
        if name == "FindWindowA":                                     # (class, name)
            return self.tray if self.has_tray and e.cstr(a[0]) == b"Shell_TrayWnd" else 0
        if name == "GetWindowRect":
            rect = self.rects.get(a[0])
            if rect is None:
                return 0
            e.wr(a[1], struct.pack("<4i", *rect))
            return 1
        if name == "BeginPaint":
            e.wr(a[1], struct.pack("<I", self.paint_dc))            # ps.hdc
            return self.paint_dc
        if name == "CreateWindowExA":
            win = {"class": e.cstr(a[1], 64).decode("ascii", "replace"), "text": e.cstr(a[2], 64).decode("cp932", "replace"),
                   "style": a[3], "ex_style": a[0], "x": _s32(a[4]), "y": _s32(a[5]), "w": _s32(a[6]), "h": _s32(a[7])}
            win["hwnd"] = e.new_handle()
            self.windows.append(win)
            self.events.append(("CreateWindowExA", [win["class"], _s32(a[0]), _s32(a[3]), win["x"], win["y"], win["w"], win["h"]]))
            return win["hwnd"]
        if name == "RegisterClassExA":
            wc = a[0]                                                 # WNDCLASSEXA: style +4, wndproc +8, name +40
            self.classes.append({"name": e.cstr(e.u32(wc + 40)).decode("ascii", "replace"), "wndproc": e.u32(wc + 8),
                                 "style": e.u32(wc + 4)})
            return 1
        if name == "Shell_NotifyIconA":
            nid = a[1]
            self.events.append((name, [_s32(a[0]), e.u32(nid + 4), e.u32(nid + 8), e.u32(nid + 12), e.u32(nid + 16),
                                       e.cstr(nid + 24, 128).decode("cp932", "replace")]))
            return 1
        if name == "LoadMenuA":
            self.events.append((name, [_s32(v) for v in a]))
            return e.new_handle()
        if name == "SetWindowPos":
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "CombineRgn":                                      # (dest, src1, src2, mode)
            self.events.append((name, [_s32(v) for v in a]))
            if a[3] == self.RT_RGN_COPY:                               # dest becomes a copy of src1
                self.region_rects[a[0]] = list(self.region_rects.get(a[1], []))
            return 0                                                   # SIMPLEREGION is as good as any
        if name in ("CheckMenuRadioItem", "TrackPopupMenu", "SendMessageA", "InvalidateRect", "KillTimer", "SetTimer",
                    "SetForegroundWindow", "ReleaseMutex", "CloseHandle", "PostQuitMessage", "ShowWindow", "GetSubMenu",
                    "UpdateWindow"):
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "CreateMutexA":
            self.events.append((name, [a[0], a[1], e.cstr(a[2], 64).decode("cp932", "replace") if a[2] else None]))
            return e.new_handle()
        if name == "GetMessageA":
            return 0                                                  # WM_QUIT at once: no message is ever delivered
        if name in ("LoadIconA", "LoadCursorA", "CreateRectRgn"):
            return e.new_handle()
        if name == "CreateCompatibleBitmap":
            handle = e.new_handle()
            self.copied[handle] = None                                # empty until something is blitted into it
            return handle
        if name == "BitBlt":
            blit = Blit(a[1], a[2], a[3], a[4], self.gdi.bitmap_of(a[5]), a[6], a[7], a[8])
            self.gdi.record(blit)
            dest = self.gdi.selected.get(a[0])
            if dest in self.copied and a[8] == 0xCC0020 and a[1] == 0 and a[2] == 0:
                self.copied[dest] = blit.bmp                 # the region builder's copy of a frame
            return 1
        if name == "GetPixel":                                        # COLORREF 0x00BBGGRR of what the DC shows
            handle = self.gdi.selected.get(a[0])
            res_id = handle - 0x10000 if handle is not None and handle >= 0x10000 else self.copied.get(handle)
            rows = self.pixels.get(res_id)
            if rows is None or not (0 <= a[1] < self.SIZE[0] and 0 <= a[2] < self.SIZE[1]):
                return 0
            r, g, b = rows[a[2]][a[1]]
            return (b << 16) | (g << 8) | r
        if name == "SetWindowRgn":                                    # (hwnd, region, redraw): the window takes the region
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "CreatePolyPolygonRgn":                            # (points, counts, polygons, fill mode)
            # the builder's polygons are (x0,y0) (x1,y0) (x1,y1) (x0,y1): rectangles kept as (x0, y0, x1, y1)
            rects = [(p[0][0], p[0][1], p[2][0], p[2][1])
                     for p in (e.points(a[0] + 32 * i, 4) for i in range(a[2]))]
            handle = e.new_handle()
            self.region_rects[handle] = rects
            return handle
        if name == "DefWindowProcA":
            return 1                                                  # WM_NCHITTEST of a plain popup: HTCLIENT
        return self.gdi.api(name, a)

    def message(self, msg, wparam=0, lparam=0):
        self.gdi.blits, self.events = [], []
        self.e.call(self.WNDPROC, [self.hwnd, msg, wparam, lparam])
        assert self.e.balanced(), (msg, self.e.log[-3:])
        return list(self.gdi.blits)

    # ------------------------------------------------------------------ what it keeps
    def frames(self):
        """The 24 frames of the airframe shown, by resource id, by slot = direction + bank * 8 (None
        where none was loaded)."""
        return [self.e.u32(self.G_BITMAPS + 4 * slot) - 0x10000 or None for slot in range(24)]

    def sectors(self):
        """[(direction, bank)] for each of the twelve 30-degree sectors of the heading."""
        return [struct.unpack("<ii", self.e.rd(self.SECTORS + 8 * i, 8)) for i in range(12)]

    def constant(self, va):
        """The double the original keeps at `va`."""
        return struct.unpack("<d", self.e.rd(va, 8))[0]

    def state(self):
        """Every global of the flight, as the last tick left it (the heading as its float's bits)."""
        e = self.e

        def i32(va):
            return _s32(e.u32(va))
        return {"x": i32(self.G_X), "y": i32(self.G_Y), "dir": i32(self.G_DIR), "bank": i32(self.G_SUB),
                "angle": e.u32(self.G_ANGLE), "dx": i32(self.G_DX), "dy": i32(self.G_DY), "type": e.u32(self.G_TYPE),
                "action": e.u32(self.G_ACTION), "count": i32(self.G_COUNT), "state": i32(self.G_STATE),
                "tx": i32(self.G_TX), "ty": i32(self.G_TY), "patience": i32(self.G_PATIENCE),
                "mode": i32(self.G_MODE), "side": i32(self.G_SIDE), "case": i32(self.G_CASE),
                "rand": e.u32(self.G_RAND)}

    def rand(self):
        """The next number of its own rand(), which runs here in the emulator."""
        return self.e.call(self.RAND) & 0xFFFFFFFF

    # ------------------------------------------------------------------ what it does
    def tick(self, cursor=None, foreground=False, tray=False):
        """One WM_TIMER.  What the desktop answers during it: the mouse at `cursor` (None = where it was);
        the foreground window - `foreground` = None (there is none), "self" (the mascot's own window is),
        or the RECT it covers; the task bar - `tray` = None (FindWindow finds none) or its RECT; False for
        either = as the tick before.  -> state() plus "moves" (how many SetWindowPos calls placed the
        window) and "region" (the slot whose region it was cut to; None = it kept its shape)."""
        if cursor is not None:
            self.cursor = cursor
        if foreground is not False:
            self.foreground = 0 if foreground is None else (self.hwnd if foreground == "self" else 0x200)
            if isinstance(foreground, tuple):
                self.rects[0x200] = foreground
        if tray is not False:
            self.has_tray = tray is not None
            if tray is not None:
                self.rects[self.tray] = tray
        self.message(WM_TIMER, 1, 0)
        out = self.state()
        out["moves"] = sum(1 for name, a in self.events if name == "SetWindowPos" and a[6] & 1 and not a[6] & 2)
        out["region"] = self._cut_to(self.events)
        self.rects[self.hwnd] = (out["x"], out["y"], out["x"] + self.SIZE[0], out["y"] + self.SIZE[1])   # its own rect
        return out

    def _cut_to(self, events):
        """Which slot's region of the original's table (as it stands now: the airframe entries rebuild it)
        the CombineRgn of these events cut the window to; None = none."""
        slots = {self.e.u32(self.G_REGIONS + 4 * slot): slot for slot in range(24)}
        for name, a in events:
            if name == "CombineRgn":
                return slots.get(a[1])
        return None

    def region_rectangles(self, slot):
        """With regions=True: the rectangles the original cut the region of slot `slot` from - one per run
        of non-key pixels in a row - as (x0, y0, x1, y1)."""
        return list(self.region_rects.get(self.e.u32(self.G_REGIONS + 4 * slot), ()))

    def paint(self):
        """One WM_PAINT; -> [Blit]: the frame shown, at (0, 0) off its bitmap."""
        return self.message(WM_PAINT)

    def paint_slot(self, slot):
        """One WM_PAINT with the flight showing slot `slot` (direction + bank * 8): as only the flight
        itself ever sets those two globals, this is the WM_PAINT it would run then; -> the bitmap blitted."""
        self.e.set_u32(self.G_DIR, slot & 7)
        self.e.set_u32(self.G_SUB, slot // 8)
        return self.paint()[0].bmp

    def command(self, menu_id):
        """One WM_COMMAND of the tray menu; -> [event]."""
        self.message(WM_COMMAND, menu_id, 0)
        return list(self.events)

    def command_shape(self, menu_id):
        """One WM_COMMAND of the tray menu; -> the slot whose region it cut the window to at once (an
        airframe entry that switches the airframe does; None = it left its shape alone)."""
        return self._cut_to(self.command(menu_id))

    def tray_menu(self, at=(300, 200), mouse_message=0x0204):
        """The tray icon's callback (lParam = the mouse message) with the mouse at `at`; -> [event]."""
        self.cursor = at
        self.message(self.WM_TRAY, 1, mouse_message)
        return list(self.events)

    def destroy(self):
        """WM_DESTROY: settings saved, the frames deleted, timer killed, tray icon removed, quit posted."""
        self.message(WM_DESTROY, 0, 0)
        return list(self.events)

    def creation(self):
        """WinMain up to its first GetMessage (answered at once with WM_QUIT): the mutex, the window
        class, the window, its tray icon; -> [event].  No message is delivered meanwhile."""
        self.events = []
        self.e.call(0x402020, [self.inst, 0, self.e.malloc(16), 1])
        assert self.e.balanced(), self.e.log[-3:]
        return list(self.events)


class MailCheckOracle:
    """The original MAILCHECK.EXE, interpreted over the handle-level GDI model.

    A tray program whose only window is an 82 x 80 pop-up parked at (9999, 9999): every so many minutes
    a POP3 conversation counts the mail on the server, and when there is some a plane flies across the
    screen with a sound.  Its pieces are driven one at a time: creation() runs WinMain up to its first
    GetMessage, create() runs WM_CREATE, check() runs the POP3 conversation over a scripted socket,
    timer() runs the timer procedure on a check's result, flight() runs the animation thread one Sleep(40)
    at a time, and dialog_message() delivers to the settings dialog.

    `settings` is what mailsave.dat holds (None = there is no such file) - or `block`, its very bytes, when
    what matters is what the original makes of them; `result`, when given, is what CheckMail answers the
    timer procedure with, so that its decisions are recorded without a socket.  `ini` = what yukikaze.ini
    holds, {(section, key): value}; `dialog_rect` = what GetWindowRect answers for the settings dialog.
    `box` answers its message boxes (default: recorded, answered with OK).  The window regions are cut
    from the colour key with one GetPixel per pixel (REGION_BUILDER) when mail is found; by default the
    builder is skipped - with regions=True it runs for real over the exported bitmaps and every region
    it builds is kept as the rectangles it was made of.
    """

    WINMAIN, WNDPROC, DLGPROC = 0x401A20, 0x401BC0, 0x401000
    CHECK, TIMERPROC, FLIGHT, REGION_BUILDER = 0x401EA0, 0x402450, 0x402750, 0x401860
    FOPEN, FREAD, FWRITE, FCLOSE = 0x402CB6, 0x402CC9, 0x402B8C, 0x402B36     # its statically linked CRT's
    G_SERVER, G_ACCOUNT, G_PASSWORD = 0x40DF48, 0x40E048, 0x40E088   # 256, 64, 64 bytes; XOR 0xC0 on disk
    G_INTERVAL, G_SOUND, G_AIRFRAME = 0x40E0C8, 0x40E0CC, 0x40E0D0  # ...these three plain
    G_TIMER, G_FLIGHT_THREAD, G_DIALOG = 0x40DF44, 0x40E130, 0x40E180
    G_BITMAPS, G_REGIONS = 0x40E138, 0x40DDE0                      # 17 bitmap handles, 17 region handles
    G_SHOWN = 0x40B15C                 # the airframe the bitmaps loaded are of
    SPIN_VALUE = 0x40DDC8              # the last interval the spin button agreed to
    A_X, A_Y, A_COUNT, A_STATE = 0x40DDD8, 0x40DDDC, 0x40DE24, 0x40DE28     # the animation thread's state
    A_STOP, A_LIMIT, A_FRAME, A_SPEED, A_ANGLE = 0x40DE2C, 0x40DE30, 0x40DE34, 0x40DE38, 0x40DE3C
    DEGREES = 0x40A1E8                 # float pi / 180
    BLOCK = 396                        # mailsave.dat: the three strings, then the three numbers
    SIZE = (82, 80)                     # its frames: 82 wide, 80 high
    FRAMES = {0: [123 + i for i in range(17)], 1: [104 + i for i in range(17)]}   # by airframe: Super Sylph, Mave
    WM_TRAY, WM_NOTIFY, WM_INITDIALOG = 0x8064, 0x004E, 0x0110
    SETTINGS, EXIT, SYLPH, MAVEN = 40001, 40002, 40003, 40004
    STILL_ACTIVE = 0x103
    RT_RGN_COPY = 5
    CB_ADDSTRING, CB_GETCURSEL, CB_SETCURSEL = 0x0143, 0x0147, 0x014E

    def __init__(self, settings=None, screen=(1920, 1080), ini=None, folder="C:\\GAME\\", regions=False,
                 result=None, box=None, dialog_rect=(10, 20, 270, 260), block=None):
        self.e = PeEmu("MAILCHECK/MAILCHECK.EXE")
        self.hwnd, self.inst, self.dialog, self.window_dc = 0x100, 0x400000, 0x300, 0x777
        self.screen, self.folder, self.ini = screen, folder, dict(ini or {})
        self.settings, self.block, self.box, self.cursor = settings, block, box, (960, 540)
        self.dialog_rect = tuple(dialog_rect)
        self.events, self.classes, self.windows, self.boxes, self.files = [], [], [], [], []
        self.copied, self.region_rects, self.region_frame, self.pixels = {}, {}, {}, {}
        self.controls, self.combo = {}, -1                 # (dialog, id) -> its text; the sound list's selection
        self.replies, self.fail, self.sent = [], {}, []    # what recv() answers, where the socket calls fail
        self.ticks, self.stop_after = [], None
        self.thread_running, self.window_exists, self.ended = False, True, None
        self.nm = self.e.malloc(20)                        # an NM_UPDOWN put down for a WM_NOTIFY: hwnd, id, code, iPos, iDelta
        self.gdi = GdiModel(self.e, lambda res_id: bitmap_size(self.e.pe, res_id))
        self.e.on_api = self.api
        if regions:
            self.gdi.size_of = lambda res_id: self.SIZE if self._load_pixels(res_id) else None
        else:
            def skip_region(args):                                     # (hwnd, dc, w, h, HRGN *): a region of nothing
                self.e.set_u32(args[4], self.e.new_handle())
                return 0
            self.e.hook_function(self.REGION_BUILDER, "MakeRegion", 5, skip_region)
        self.e.hook_function(self.FOPEN, "fopen", 2, self._fopen)
        self.e.hook_function(self.FREAD, "fread", 4, self._fread)
        self.e.hook_function(self.FWRITE, "fwrite", 4, self._fwrite)
        self.e.hook_function(self.FCLOSE, "fclose", 1, lambda args: 0)
        self.result = result                       # what CheckMail answers; may be changed between calls
        if result is not None:
            self.e.stub_function(self.CHECK, lambda: self.result)

    @staticmethod
    def encode(settings):
        """mailsave.dat as the original wrote it: every byte of the three strings XOR 0xC0, the numbers plain."""
        out = bytearray()
        for key, size in (("server", 256), ("account", 64), ("password", 64)):
            data = settings[key].encode("cp932")[:size - 1]         # GetWindowTextA's limit leaves room for the NUL
            out += bytes(c ^ 0xC0 for c in data.ljust(size, b"\0"))
        return bytes(out) + struct.pack("<3i", settings["interval"], settings["sound"], settings["airframe"])

    @classmethod
    def decode(cls, block):
        """The settings a mailsave.dat holds, from its bytes."""
        def text(at, size):
            data = bytes(c ^ 0xC0 for c in block[at:at + size])
            return data[:data.find(b"\0") if b"\0" in data else size].decode("cp932", "replace")
        out = {"server": text(0, 256), "account": text(256, 64), "password": text(320, 64)}
        out.update(zip(("interval", "sound", "airframe"), struct.unpack_from("<3i", block, 384)))
        return out

    def _load_pixels(self, res_id):
        if res_id not in self.pixels:
            path = ROOT / "src" / "res" / "assets" / "mailcheck" / ("bmp%d.bmp" % res_id)
            if not path.exists():
                return None
            sys.path.insert(0, str(ROOT / "tools"))
            from bmp_colors import read_bmp
            self.pixels[res_id] = read_bmp(path)[4]
        return True

    def _fopen(self, args):                                            # (path, mode)
        name, mode = self.e.cstr(args[0]), self.e.cstr(args[1])
        self.files.append(("fopen", name.decode("cp932"), mode.decode("ascii")))
        if not name.endswith(b"mailsave.dat"):
            return 0
        if mode == b"w" or self.settings is not None or self.block is not None:
            return 0x900
        return 0

    def _fread(self, args):                                            # (buffer, size, count, file)
        if self.settings is None and self.block is None:
            return 0
        block = self.block if self.block is not None else self.encode(self.settings)
        self.e.wr(args[0], block[:self.BLOCK].ljust(self.BLOCK, b"\0"))   # what the file holds; the rest stays
        return 1 if len(block) >= self.BLOCK else 0

    def _fwrite(self, args):                                           # (buffer, size, count, file)
        self.saved = self.e.rd(args[0], args[1] * args[2])
        return args[2]

    def api(self, name, a):
        e = self.e
        text = lambda va, n=520: e.cstr(va, n).decode("cp932", "replace") if va else None   # noqa: E731
        if name == "HeapAlloc":                                        # the CRT behind the region builder's malloc()
            return e.malloc(a[2])
        if name == "wsprintfA":                                        # cdecl: (dest, format, ...)
            return cdecl_wsprintf(e)[0]
        if name == "GetCurrentDirectoryA":
            data = self.folder.encode("cp932")
            e.wr(a[1], data + b"\0")
            return len(data)
        if name == "GetPrivateProfileIntA":
            key = (text(a[0]), text(a[1]))
            self.events.append((name, [key[0], key[1], _s32(a[2]), text(a[3], 270)]))
            return int(self.ini[key]) if key in self.ini else _s32(a[2])
        if name == "WritePrivateProfileStringA":
            self.events.append((name, [text(v) for v in a[:3]]))
            return 1
        if name == "GetSystemMetrics":
            return self.screen[a[0]] if 0 <= a[0] < 2 else 0
        if name == "GetLastError":
            return 0                                                  # the mutex is new: never ERROR_ALREADY_EXISTS
        if name == "CreateMutexA":
            self.events.append((name, [a[0], a[1], text(a[2], 64)]))
            return e.new_handle()
        if name == "RegisterClassExA":
            wc = a[0]                                                 # WNDCLASSEXA: style +4, wndproc +8, name +40
            self.classes.append({"name": text(e.u32(wc + 40), 64), "wndproc": e.u32(wc + 8), "style": e.u32(wc + 4)})
            self.events.append((name, [self.classes[-1]["name"]]))
            return 1
        if name == "CreateWindowExA":
            win = {"class": text(a[1], 64), "text": text(a[2], 128), "style": a[3], "ex_style": a[0],
                   "x": _s32(a[4]), "y": _s32(a[5]), "w": _s32(a[6]), "h": _s32(a[7])}
            self.windows.append(win)
            self.events.append((name, [win["class"], _s32(a[0]), _s32(a[3]), win["x"], win["y"], win["w"], win["h"]]))
            return self.hwnd
        if name == "Shell_NotifyIconA":
            nid = a[1]
            self.events.append((name, [_s32(a[0]), e.u32(nid + 8), e.u32(nid + 12), e.u32(nid + 16), text(nid + 24, 64)]))
            return 1
        if name in ("LoadIconA", "LoadCursorA"):
            return e.new_handle()
        if name == "GetMessageA":
            return 0                                                  # WM_QUIT at once: no message is ever delivered
        if name in ("GetDC",):
            self.events.append((name, [_s32(v) for v in a]))
            return self.window_dc
        if name in ("IsDialogMessageA", "TranslateMessage", "DispatchMessageA", "ShowWindow", "UpdateWindow",
                    "SetForegroundWindow", "DestroyMenu", "PostQuitMessage", "ReleaseMutex", "CloseHandle",
                    "ReleaseDC", "KillTimer", "GetSubMenu"):
            self.events.append((name, [_s32(v) for v in a]))
            return 0 if name == "IsDialogMessageA" else 1
        if name == "SetTimer":                                         # (hwnd, id, ms, proc)
            self.events.append((name, [_s32(v) for v in a]))
            return 0x1000 + sum(1 for what, _x in self.events if what == "SetTimer")
        if name == "MessageBoxA":                                      # (hwnd, text, caption, type)
            self.events.append((name, [text(a[2]), text(a[1]), a[3]]))
            self.boxes.append(self.events[-1][1])
            return self.box(*self.events[-1][1]) if self.box else 1
        if name == "PlaySoundA":                                       # (path, hmod, flags)
            self.events.append((name, [text(a[0]), a[1], a[2]]))
            return 1
        if name == "CreateThread":                                     # (attrs, stack, proc, param, flags, id *)
            self.events.append((name, [_s32(v) for v in a[:5]]))
            self.thread_running = True
            return e.new_handle()
        if name == "GetExitCodeThread":                                # (thread, DWORD *)
            self.events.append((name, [_s32(v) for v in a]))
            e.wr(a[1], struct.pack("<I", self.STILL_ACTIVE if self.thread_running else 1))
            return 1
        if name == "FindWindowA":                                      # (class, name)
            self.events.append((name, [text(a[0]), text(a[1])]))
            return self.hwnd if self.window_exists else 0
        if name == "GetCursorPos":
            e.wr(a[0], struct.pack("<ii", *self.cursor))
            return 1
        if name in ("LoadMenuA", "TrackPopupMenu"):
            self.events.append((name, [_s32(v) for v in a]))
            return e.new_handle() if name == "LoadMenuA" else 1
        if name == "CheckMenuRadioItem":
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "DestroyWindow":
            self.events.append((name, [_s32(v) for v in a]))
            if a[0] == self.hwnd:
                self.window_exists = False
            return 1
        if name == "DefWindowProcA":
            return 0
        if name == "GetWindowLongA":
            return self.inst if a[1] == 0xFFFFFFFA else 0            # GWL_HINSTANCE
        if name in ("SetWindowLongA", "SetWindowPos"):
            self.events.append((name, [_s32(v) for v in a]))
            return 0 if name == "SetWindowLongA" else 1
        if name == "GetWindowRect":
            rect = self.dialog_rect if a[0] == self.dialog else (9999, 9999, 9999 + self.SIZE[0],
                                                                  9999 + self.SIZE[1])
            e.wr(a[1], struct.pack("<4i", *rect))
            return 1
        if name == "CreateDialogParamA":                               # (instance, template, owner, proc, param)
            self.events.append((name, [_s32(v) for v in a]))
            return self.dialog
        if name == "GetDlgItem":                                       # (dialog, id)
            self.events.append((name, [a[0], a[1]]))
            return 0x2000 + a[1]
        if name == "SetWindowTextA":                                   # (window, text)
            self.controls[a[0]] = e.cstr(a[1], 600)
            self.events.append((name, [a[0], text(a[1], 600)]))
            return 1
        if name == "GetWindowTextA":                                   # (window, buffer, max)
            data = self.controls.get(a[0], b"")[:max(0, a[2] - 1)]
            e.wr(a[1], data + b"\0")
            self.events.append((name, [a[0], data.decode("cp932", "replace")]))
            return len(data)
        if name == "SendMessageA":                                     # (window, message, wparam, lparam)
            wnd, msg, wp, lp = a
            if msg == self.CB_ADDSTRING:
                self.events.append(("CB_ADDSTRING", [text(lp)]))
                return sum(1 for what, _x in self.events if what == "CB_ADDSTRING") - 1
            if msg == self.CB_SETCURSEL:
                self.combo = _s32(wp)
                self.events.append(("CB_SETCURSEL", [self.combo]))
                return 0
            if msg == self.CB_GETCURSEL:
                self.events.append(("CB_GETCURSEL", [self.combo]))
                return self.combo & 0xFFFFFFFF
            self.events.append((name, [_s32(v) for v in a]))
            return 0
        if name == "CombineRgn":                                       # (dest, src1, src2, mode)
            self.events.append((name, [_s32(v) for v in a]))
            if a[3] == self.RT_RGN_COPY:                               # dest becomes a copy of src1
                self.region_rects[a[0]] = list(self.region_rects.get(a[1], []))
                if self._frame_of(a[1]) is not None:
                    self.region_frame[a[0]] = self._frame_of(a[1])
            return 0                                                   # SIMPLEREGION is as good as any
        if name == "SetWindowRgn":                                     # (hwnd, region, redraw)
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "CreatePolyPolygonRgn":                             # (points, counts, polygons, fill mode)
            # the builder's polygons are (x0,y0) (x1,y0) (x1,y1) (x0,y1): rectangles kept as (x0, y0, x1, y1)
            rects = [(p[0][0], p[0][1], p[2][0], p[2][1])
                     for p in (e.points(a[0] + 32 * i, 4) for i in range(a[2]))]
            handle = e.new_handle()
            self.region_rects[handle] = rects
            return handle
        if name == "CreateRectRgn":
            handle = e.new_handle()
            self.region_rects[handle] = [(a[0], a[1], a[2], a[3])] if any(a[:4]) else []
            return handle
        if name == "CreateCompatibleBitmap":
            handle = e.new_handle()
            self.copied[handle] = None                                # empty until something is blitted into it
            return handle
        if name == "BitBlt":
            blit = Blit(a[1], a[2], a[3], a[4], self.gdi.bitmap_of(a[5]), a[6], a[7], a[8])
            self.gdi.record(blit)
            dest = self.gdi.selected.get(a[0])
            if dest in self.copied and a[8] == 0xCC0020 and a[1] == 0 and a[2] == 0:
                self.copied[dest] = blit.bmp                 # the region builder's copy of a frame
            return 1
        if name == "GetPixel":                                         # COLORREF 0x00BBGGRR of what the DC shows
            handle = self.gdi.selected.get(a[0])
            res_id = handle - 0x10000 if handle is not None and handle >= 0x10000 else self.copied.get(handle)
            rows = self.pixels.get(res_id)
            if rows is None or not (0 <= a[1] < self.SIZE[0] and 0 <= a[2] < self.SIZE[1]):
                return 0
            r, g, b = rows[a[2]][a[1]]
            return (b << 16) | (g << 8) | r
        if name == "Sleep":
            self._slept()
            return 0
        # ...its POP3 conversation, over a scripted socket
        if name == "WSAStartup":
            e.wr(a[1], struct.pack("<HH", 0x101, 0x101) + bytes(384))   # the WSADATA it is handed
            return 0xFFFFFFFF if self.fail == "wsa" else 0
        if name == "gethostbyname":
            self.events.append((name, [text(a[0], 255)]))
            if self.fail == "host":
                return 0
            if not hasattr(self, "hostent"):
                self.hostent = e.malloc(32)                          # hostent: name, aliases, type, length, the list
                e.wr(self.hostent, struct.pack("<IIHHI", self.hostent + 30, 0, 2, 4, self.hostent + 16))
                e.wr(self.hostent + 16, struct.pack("<II", self.hostent + 24, 0))   # the list: one address, then its end
                e.wr(self.hostent + 24, struct.pack("<I", 0x7F000001))             # 127.0.0.1
            return self.hostent
        if name == "socket":
            return 0xFFFFFFFF if self.fail == "socket" else 0x500
        if name == "htons":
            return ((a[0] & 0xFF) << 8) | ((a[0] >> 8) & 0xFF)
        if name == "connect":
            return 0xFFFFFFFF if self.fail == "connect" else 0
        if name == "recv":                                             # (socket, buffer, length, flags)
            if not self.replies:
                raise EmuError("the script has no reply left for recv(): " + repr([n for n, _x in self.e.log[-4:]]))
            data = self.replies.pop(0).encode("cp932")
            e.wr(a[1], data + b"\0")
            return len(data)
        if name == "send":                                             # (socket, buffer, length, flags)
            self.sent.append(e.cstr(a[1], a[2]).decode("cp932", "replace"))
            self.events.append((name, [self.sent[-1]]))
            return a[2]
        if name in ("closesocket", "WSACleanup"):
            return 0
        return self.gdi.api(name, a)

    def _frame_of(self, region):
        """The frame whose region `region` is - one of the seventeen the timer procedure cut, or a copy
        of one made for a SetWindowRgn; None when it is neither."""
        for frame in range(17):
            if self.e.u32(self.G_REGIONS + 4 * frame) == region:
                return frame
        return self.region_frame.get(region)

    def _slept(self):
        """One Sleep(40) of the animation thread: the step before it was one tick - keep it, and past
        `stop_after` of them end the thread's call by way of its return address."""
        step, self.events = self.events, []               # what the thread did since the tick before
        placed = [a for what, a in step if what == "SetWindowPos"]
        shaped = [a for what, a in step if what == "SetWindowRgn"]
        tick = self.flight_state()
        tick["shape"] = self._frame_of(shaped[-1][1]) if shaped else None   # the frame whose region was set
        tick["win"] = (placed[-1][2], placed[-1][3]) if placed else None    # where the window was put
        self.ticks.append(tick)
        if self.stop_after is not None and len(self.ticks) >= self.stop_after:
            self.e.wr(self.e.stub_esp, struct.pack("<I", SENTINEL))   # the stub's own ret lands there

    def flight_state(self):
        """The animation thread's globals: where its step got to, and the state machine's."""
        i32 = lambda va: _s32(self.e.u32(va))                           # noqa: E731
        return {"x": i32(self.A_X), "y": i32(self.A_Y), "count": i32(self.A_COUNT), "state": i32(self.A_STATE),
                "frame": i32(self.A_FRAME), "speed": i32(self.A_SPEED), "angle": i32(self.A_ANGLE)}

    # ------------------------------------------------------------------ what it is asked
    def message(self, msg, wparam=0, lparam=0):
        """One message to its window procedure; -> [event]."""
        self.events = []
        self.e.call(self.WNDPROC, [self.hwnd, msg, wparam, lparam])
        assert self.e.balanced(), self.e.log[-3:]
        return list(self.events)

    def create(self):
        """WM_CREATE: mailsave.dat read; either its timer armed, or (no such file) the defaults and the
        settings dialog opened; -> [event]."""
        return self.message(WM_CREATE, self.inst)

    def open_dialog(self):
        """The settings dialog opened the way the tray's double click and the menu's first item do it
        (WM_COMMAND 40001): created, then given its WM_INITDIALOG; -> [event] of both."""
        events = self.message(WM_COMMAND, self.SETTINGS)
        return events + self.dialog_message(self.WM_INITDIALOG, self.hwnd)

    def dialog_message(self, msg, wparam=0, lparam=0, spin=None):
        """One message to the settings dialog.  `spin`: (iPos, iDelta) of the WM_NOTIFY's NM_UPDOWN (the
        spin button's UDN_DELTAPOS, -722), which is put down for the message; -> [event]."""
        if spin is not None:
            self.e.wr(self.nm, struct.pack("<Iiiii", 0x2000 + 1004, 1004, -722, spin[0], spin[1]))
            lparam = self.nm
        self.events = []
        self.e.call(self.DLGPROC, [self.dialog, msg, wparam, lparam])
        assert self.e.balanced(), self.e.log[-3:]
        return list(self.events)

    def set_control(self, ctl_id, text):
        """What an edit of the settings dialog holds (GetWindowTextA answers it)."""
        self.controls[0x2000 + ctl_id] = text.encode("cp932")

    def set_spin_value(self, value):
        """What the spin agreed to last (its global at 0x40ddc8): what an out-of-range interval is replaced with."""
        self.e.set_u32(self.SPIN_VALUE, value)

    def control(self, ctl_id):
        return self.controls.get(0x2000 + ctl_id, b"").decode("cp932", "replace")

    def check(self, replies=(), fail=None):
        """CheckMail over a scripted socket: `replies` is what recv() answers, one per call, in order;
        `fail` names where it breaks before any reply ("wsa", "host", "socket", "connect").
        -> (the number of messages it counted, negative when something went wrong, what it sent)."""
        self.replies, self.fail, self.sent, self.events = list(replies), fail, [], []
        result = _s32(self.e.call(self.CHECK, [self.hwnd]) & 0xFFFFFFFF)
        assert self.e.balanced(1), self.e.log[-3:]                        # cdecl: the window stays on the stack
        return result, list(self.sent)

    def timer(self):
        """One call of the timer procedure, CheckMail answering what the oracle was made with; -> [event].
        The animation thread it may start is not run here: flight() does that."""
        self.events = []
        self.e.call(self.TIMERPROC, [self.hwnd, WM_TIMER, 2, 0])
        assert self.e.balanced(), self.e.log[-3:]
        return list(self.events)

    def flight(self, max_steps=None):
        """The animation thread from where the timer procedure left it, one Sleep(40) at a time, until it
        ends by itself (the plane is off the screen's left, or its window is gone) or after `max_steps`
        ticks; -> [tick] (see _slept).  `ended` says which: "left" when the thread returned by itself
        (the plane off the screen's left, the window put back at (9999, 9999)), "cut" otherwise."""
        self.ticks, self.stop_after, self.events = [], max_steps, []
        self.thread_running = True
        self.e.call(self.FLIGHT, [self.hwnd])
        # (it returns only once the plane is off the screen's left and its window is still there; with the
        # window gone the original's thread goes round for ever - the remake will not copy that)
        self.ended = "left" if self.e.balanced() else "cut"
        self.thread_running = False
        parked = ("SetWindowPos", [self.hwnd, -1, 9999, 9999, 0, 0, 1])
        self.parked = self.ended == "left" and parked in self.events
        return list(self.ticks)

    def step_math(self, speed, angle):
        """The step the animation thread takes with a given speed and angle, as its own code rounds it:
        (dx, dy) from (0, 0) - its arithmetic at 0x402957 run directly, up to the second _ftol."""
        e = self.e
        got = []
        after_cos = e.uc.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _u: got.append(uc.reg_read(UC_X86_REG_EAX)),
                                  begin=0x402976, end=0x402976)
        e.set_u32(self.A_SPEED, speed)
        e.set_u32(self.A_ANGLE, angle)
        e.set_u32(self.A_X, 0)
        e.set_u32(self.A_Y, 0)
        e.uc.reg_write(UC_X86_REG_ESP, STACK_TOP - 0x100)           # _ftol works on the stack
        try:
            e.uc.emu_start(0x402957, 0x40298B)
        finally:
            e.uc.hook_del(after_cos)
        assert e.uc.reg_read(UC_X86_REG_EIP) == 0x40298B, "the step's arithmetic did not run to its end"
        return _s32(got[0]), _s32(e.uc.reg_read(UC_X86_REG_EAX))   # x was stored already, y not yet: EAX

    def settings_state(self):
        """Its settings as they stand in memory: the three strings as the bytes they hold (NUL ended, as far
        as the C string goes), the three numbers."""
        e = self.e
        return {"server": e.cstr(self.G_SERVER), "account": e.cstr(self.G_ACCOUNT), "password": e.cstr(self.G_PASSWORD),
                "interval": _s32(e.u32(self.G_INTERVAL)), "sound": _s32(e.u32(self.G_SOUND)),
                "airframe": _s32(e.u32(self.G_AIRFRAME))}

    def frames(self):
        """The 17 bitmaps loaded, by slot: a resource id, or None where none was loaded."""
        return [(self.e.u32(self.G_BITMAPS + 4 * i) - 0x10000) if self.e.u32(self.G_BITMAPS + 4 * i) else None
                for i in range(17)]

    def region_rectangles(self, frame):
        """With regions=True: the rectangles the original cut the region of frame `frame` from - one per
        run of non-key pixels in a row - as (x0, y0, x1, y1)."""
        return list(self.region_rects.get(self.e.u32(self.G_REGIONS + 4 * frame), ()))

    def creation(self):
        """WinMain up to its first GetMessage (answered at once with WM_QUIT): the mutex, the window
        class, the window, its tray icon; -> [event].  No message is delivered meanwhile."""
        self.events = []
        self.e.call(self.WINMAIN, [self.inst, 0, self.e.malloc(16), 1])
        assert self.e.balanced(), self.e.log[-3:]
        return list(self.events)


class LauncherOracle:
    """The original LAUNCHER.EXE, interpreted: WinMain's start-up, its window procedure, the five
    subclassed button procedures and the two ini routines.

    The launcher is one 150 x 58 popup: a background with ten owner-drawn BUTTONs in two rows of five
    over it.  A click on a button starts the program its kind has selected - which of the four clock
    sizes, which of the two calendars, ... - and a right click on a button opens the menu that selects
    it (four sizes for the clocks, large/small for the calendar, the calculator and the photo stand,
    nothing for the rest).  Everything is dragged by its face, which answers HTCAPTION."""

    WINMAIN, WNDPROC = 0x4017F0, 0x401960
    BUTTON_PROC = {0: 0x401290, 1: 0x4013B0, 2: 0x4014D0, 3: 0x4015C0, 6: 0x4016C0}
    READ_SETTINGS, SAVE_SETTINGS = 0x401000, 0x401150
    TRAY_ADD, TRAY_REMOVE = 0x402480, 0x4024F0       # thiscall: ecx = the NOTIFYICONDATA
    G_X, G_Y, G_TYPES = 0x40A798, 0x40A79C, 0x40A7A0
    G_BUTTON, G_TOOLTIP, G_NID, G_BITMAPS, G_INI = 0x40A934, 0x40A7DC, 0x40A960, 0x40A9B8, 0x40A804
    BACKGROUND, PRESSED, SHOWN = 102, 103, 104
    WM_NCHITTEST, WM_DRAWITEM, WM_RBUTTONDOWN, WM_NCRBUTTONUP = 0x0084, 0x002B, 0x0204, 0x00A4
    WM_MOVING, WM_TRAY = 0x0216, 0x8064           # WM_MOVING: a rectangle is being dragged, lParam is its address
    MENU_EXIT, MENU_SIZE_FIRST, MENU_BIG_FIRST, BUTTON_FIRST = 40001, 40002, 40006, 2000
    ODS_SELECTED, ODS_FOCUS = 0x0001, 0x0010
    TTM_ADDTOOLW = 0x0404
    GWL_WPROC, GWL_HINSTANCE = 0xFFFFFFFC, 0xFFFFFFFA
    DESKTOP, TRAY = 0x900, 0x901                   # the two windows FindWindowA / GetDesktopWindow answer

    def __init__(self, ini=None, screen=(1920, 1080), folder="C:\\GAME\\", tray=(0, 1040, 1920, 1080)):
        self.e = PeEmu("LAUNCHER.EXE")
        self.hwnd, self.inst, self.paint_dc = 0x100, 0x400000, 0x777
        self.screen, self.folder, self.ini = screen, folder, dict(ini or {})
        self.rect = (0, 0, 150, 58)              # GetWindowRect's answer for the launcher
        self.rects = {self.DESKTOP: (0, 0) + tuple(screen), self.TRAY: tuple(tray)}
        self.cursor = (300, 200)
        self.windows, self.events, self.menus, self.procs = [], [], {}, {}
        self.gdi = GdiModel(self.e, lambda res_id: bitmap_size(self.e.pe, res_id))
        self.e.on_api = self.api
        self.startup = self.run_startup()
        self.message(WM_CREATE, self.inst)
        self.created = list(self.events)

    def api(self, name, a):
        e = self.e
        if name == "GetWindowLongA":
            return self.inst if a[1] == self.GWL_HINSTANCE else self.procs.get(a[0], 0)
        if name == "SetWindowLongA":                                     # (window, GWL_WPROC, procedure)
            old = self.procs.get(a[0], 0)
            if a[1] == self.GWL_WPROC:
                self.procs[a[0]] = a[2]
                self.events.append((name, [a[0], _s32(a[2])]))
            return old
        if name == "wsprintfA":                                          # cdecl: (dest, format, ...)
            esp = e.stub_esp
            text, at, out = self.text(e.u32(esp + 8)), 12, ""
            i = 0
            while i < len(text):
                if text[i] == "%" and i + 1 < len(text) and text[i + 1] in "ds":   # all the original ever uses
                    out += str(_s32(e.u32(esp + at))) if text[i + 1] == "d" else self.text(e.u32(esp + at))
                    at += 4
                    i += 2
                else:
                    out += text[i]
                    i += 1
            data = out.encode("cp932") + b"\0"
            e.wr(e.u32(esp + 4), data)
            return len(out)
        if name == "GetCurrentDirectoryA":
            data = self.folder.encode("cp932")
            e.wr(a[1], data + b"\0")
            return len(data)
        if name == "GetPrivateProfileIntA":
            key = (self.text(a[0]), self.text(a[1]))
            self.events.append((name, [key[0], key[1], _s32(a[2])]))
            return int(self.ini[key]) if key in self.ini else _s32(a[2])
        if name == "WritePrivateProfileStringA":
            self.events.append((name, [self.text(v) if v else None for v in a[:3]]))
            return 1
        if name == "GetSystemMetrics":
            return self.screen[a[0]] if 0 <= a[0] < 2 else 0
        if name == "GetCursorPos":
            e.wr(a[0], struct.pack("<ii", *self.cursor))
            return 1
        if name == "GetWindowRect":
            e.wr(a[1], struct.pack("<4i", *self.rects.get(a[0], self.rect)))
            return 1
        if name == "SetRect":
            e.wr(a[0], struct.pack("<4i", *[_s32(v) for v in a[1:5]]))
            return 1
        if name == "BeginPaint":
            e.wr(a[1], struct.pack("<I", self.paint_dc))               # ps.hdc
            return self.paint_dc
        if name == "CreateWindowExA":
            win = {"class": self.text(a[1]), "text": self.text(a[2]), "style": a[3], "x": _s32(a[4]), "y": _s32(a[5]),
                   "w": _s32(a[6]), "h": _s32(a[7]), "parent": a[8], "id": a[9]}
            win["hwnd"] = e.new_handle()
            self.windows.append(win)
            self.events.append((name, [win["class"], win["style"], win["x"], win["y"], win["w"], win["h"], win["id"], win["text"]]))
            return win["hwnd"]
        if name == "RegisterClassExA":                                   # WNDCLASSEXA: style +4, wndproc +8, brush +32, name +40
            wc = a[0]
            self.events.append((name, {"style": e.u32(wc + 4), "wndproc": e.u32(wc + 8), "brush": e.u32(wc + 32),
                                       "class": self.text(e.u32(wc + 40))}))
            return 1
        if name == "SendMessageA":
            if a[1] == self.TTM_ADDTOOLW:
                ti = a[3]                                                # TOOLINFO: flags +4, hwnd +8, id +12, rect +16, text +36
                self.events.append((name, [self.TTM_ADDTOOLW, e.u32(ti + 4), e.u32(ti + 12), list(struct.unpack("<4i", e.rd(ti + 16, 16))),
                                           self.text(e.u32(ti + 36))]))
                return 1
            self.events.append((name, [_s32(v) for v in a]))
            return 0
        if name == "LoadMenuA":
            menu = e.new_handle()
            self.menus[menu] = a[1]
            self.events.append((name, [a[1]]))
            return menu
        if name in ("CheckMenuRadioItem", "TrackPopupMenu"):
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "ShellExecuteA":
            self.events.append((name, [self.text(a[1]) if a[1] else None, self.text(a[2]), self.text(a[3]) if a[3] else None,
                                       self.text(a[4]) if a[4] else None, _s32(a[5])]))
            return 42
        if name == "Shell_NotifyIconA":
            nid = a[1]
            self.events.append((name, [a[0], {"size": e.u32(nid), "hwnd": e.u32(nid + 4), "id": e.u32(nid + 8),
                                              "flags": e.u32(nid + 12), "message": e.u32(nid + 16),
                                              "tip": self.text(nid + 24) if a[0] != 2 else None}]))
            return 1
        if name == "PlaySoundA":
            self.events.append((name, [self.text(a[0]), a[2]]))
            return 1
        if name in ("LoadIconA", "LoadCursorA", "LoadBitmapA"):
            if name != "LoadBitmapA":
                self.events.append((name, [a[1]]))
            return e.new_handle() if name != "LoadBitmapA" else self.gdi.api(name, a)
        if name == "CreateMutexA":
            self.events.append((name, [self.text(a[2])]))
            return e.new_handle()
        if name == "FindWindowA":
            self.events.append((name, [self.text(a[0]) if a[0] else None]))
            return self.TRAY if a[0] and self.text(a[0]) == "Shell_TrayWnd" else 0
        if name in ("ShowWindow", "UpdateWindow", "DestroyMenu", "SetForegroundWindow", "PostQuitMessage", "ReleaseMutex",
                    "CloseHandle", "DeleteObject", "DeleteDC", "EndPaint", "CallWindowProcA"):
            self.events.append((name, [_s32(v) for v in a]))
            return 1
        if name == "GetDesktopWindow":
            return self.DESKTOP
        if name == "GetMessageA":                                        # no message is ever waiting: WM_QUIT at once
            return 0
        if name == "DefWindowProcA":
            # the default hit test: inside the window's rectangle is its client area, outside nothing
            if a[1] == self.WM_NCHITTEST:
                x, y = _s32(a[3] & 0xFFFF), _s32((a[3] >> 16) & 0xFFFF)
                return 1 if 0 <= x < self.rect[2] and 0 <= y < self.rect[3] else -1
            return 1
        return self.gdi.api(name, a)

    def text(self, va):
        return self.e.cstr(va, 520).decode("cp932", "replace") if va else ""

    def message(self, msg, wparam=0, lparam=0):
        """One message to the launcher's window procedure; -> [Blit] it drew."""
        self.gdi.blits, self.events = [], []
        self.e.call(self.WNDPROC, [self.hwnd, msg, wparam, lparam])
        return list(self.gdi.blits)

    # ------------------------------------------------------------------ start-up
    def run_startup(self):
        """WinMain up to its first GetMessage: the mutex, the sound, the window class, the ini, the
        window, the tray icon; -> [event].  No message is delivered to the window meanwhile."""
        self.events = []
        self.e.call(self.WINMAIN, [self.inst, 0, self.e.malloc(16), 1])
        assert self.e.balanced(), self.e.log[-3:]
        return list(self.events)

    def types(self):
        """Which variant of each of the ten kinds is selected (type0 .. type9)."""
        return [self.e.u32(self.G_TYPES + 4 * i) for i in range(10)]

    def set_types(self, values):
        for i, v in enumerate(values):
            self.e.set_u32(self.G_TYPES + 4 * i, v & 0xFFFFFFFF)

    def place(self):
        return _s32(self.e.u32(self.G_X)), _s32(self.e.u32(self.G_Y))

    def read_settings(self):
        """WinMain's ini routine once more, with the ini and the screen as they are now; -> (x, y) it
        decided, and the types."""
        self.events = []
        self.e.call(self.READ_SETTINGS)
        assert self.e.balanced(), self.e.log[-3:]
        return self.place()

    def buttons(self):
        """[(id, x, y, w, h, text)] of the ten BUTTON windows WM_CREATE made, in their order."""
        return [(w["id"], w["x"], w["y"], w["w"], w["h"], w["text"]) for w in self.windows if w["class"] == "BUTTON"]

    def bitmaps(self):
        """Resource ids of the three bitmaps WM_CREATE loaded, in the order of their globals
        (GdiModel hands a loaded bitmap out as 0x10000 + resource id)."""
        return [self.e.u32(self.G_BITMAPS + 4 * i) - 0x10000 for i in range(3)]

    def button(self, i):
        return self.e.u32(self.G_BUTTON + 4 * i)

    # ------------------------------------------------------------------ what it shows
    def draw_item(self, button, state):
        """WM_DRAWITEM for button `button` with DRAWITEMSTRUCT.itemState = `state`; -> [Blit]."""
        dis = self.e.malloc(48)
        self.e.wr(dis, struct.pack("<7I", 4, self.BUTTON_FIRST + button, 0, 1, state, self.button(button), self.paint_dc) +
                  struct.pack("<4iI", 0, 0, 24, 24, 0))
        return self.message(self.WM_DRAWITEM, self.BUTTON_FIRST + button, dis)

    # ------------------------------------------------------------------ what it takes
    def button_message(self, button, msg, wparam=0, lparam=0):
        """A message to the procedure of the subclassed button `button` (0, 1, 2, 3 or 6); -> [event]."""
        self.events = []
        self.e.call(self.BUTTON_PROC[button], [self.button(button), msg, wparam, lparam])
        return list(self.events)

    def command(self, button, menu_id):
        """A menu entry chosen over button `button`: WM_COMMAND to its own procedure; -> the type it keeps."""
        self.button_message(button, WM_COMMAND, menu_id, 0)
        return self.e.u32(self.G_TYPES + 4 * button)

    def launch(self, button):
        """A click on button `button`: WM_COMMAND to the window; -> [event]."""
        self.message(WM_COMMAND, self.BUTTON_FIRST + button, 0)
        return list(self.events)

    def hit_test(self, x, y):
        """WM_NCHITTEST at (x, y) in the window; -> the original's answer (signed, as Windows takes it)."""
        self.e.call(self.WNDPROC, [self.hwnd, self.WM_NCHITTEST, 0, ((y & 0xFFFF) << 16) | (x & 0xFFFF)])
        result = self.e.uc.reg_read(UC_X86_REG_EAX) & 0xFFFF
        return result - 0x10000 if result & 0x8000 else result

    def tray_click(self, mouse_message):
        """The tray icon's callback (lParam = the mouse message); -> [event]."""
        self.message(self.WM_TRAY, 7, mouse_message)
        return list(self.events)

    def save(self):
        """What exit writes to the ini; -> [(key, value)]."""
        self.events = []
        self.e.call(self.SAVE_SETTINGS, [self.hwnd])
        assert self.e.balanced(1), self.e.log[-3:]           # cdecl: its one argument is left for the caller
        return [tuple(a[1:]) for name, a in self.events if name == "WritePrivateProfileStringA"]

    def tray_remove(self):
        """What WM_DESTROY does with the tray icon; -> [event]."""
        self.events = []
        self.e.uc.reg_write(UC_X86_REG_ECX, self.G_NID)
        self.e.call(self.TRAY_REMOVE)
        return list(self.events)

    def moving(self, where, tray=None):
        """WM_MOVING - the launcher is being dragged, lParam the address of its rectangle (l, t, r, b): the
        rectangle the original leaves there.  The screen is `screen`'s; the taskbar's rectangle is `tray`
        meanwhile (None: whatever the scenario set last)."""
        self.rects[self.DESKTOP] = (0, 0) + tuple(self.screen)
        if tray is not None:
            self.rects[self.TRAY] = tuple(tray)
        rect = self.e.malloc(16)
        self.e.wr(rect, struct.pack("<4i", *where))
        self.message(self.WM_MOVING, 8, rect)
        return struct.unpack("<4i", self.e.rd(rect, 16))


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
