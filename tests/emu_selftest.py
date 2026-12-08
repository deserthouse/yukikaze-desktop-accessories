"""Positive control for tools/emu.py: proves the emulator executes real x86/x87 code correctly
(arithmetic, x87 rounding, stack balance, stdcall cleanup) BEFORE its recordings are trusted, and
cross-checks the needle geometry of ANALOG0..3 against an independent hand transcription."""
import math
import random
import struct
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from emu import PeEmu, STACK_TOP, HEAP_BASE, FPUCW_MSVC
from unicorn.x86_const import UC_X86_REG_FPCW

fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += 0 if ok else 1
    print("%s %-34s got=%r want=%r" % ("OK  " if ok else "FAIL", name, got, want))


# 1. the emulator starts with the MSVC control word (Unicorn's own default is 0x0000 = 24-bit precision,
#    which silently rounds every product to single precision)
e = PeEmu("CLOCK/ANALOG0.EXE", on_api=lambda name, a: 0)
check("FPU control word is MSVC 0x27F", e.uc.reg_read(UC_X86_REG_FPCW), FPUCW_MSVC)

# 2. plain integer code: (a*3+1) ^ b, stdcall ret 8
e.code(HEAP_BASE, b"\x55\x8b\xec\x8b\x45\x08\x6b\xc0\x03\x83\xc0\x01\x33\x45\x0c\x5d\xc2\x08\x00")
check("integer arithmetic", e.call(HEAP_BASE, [7, 0x100]), ((7 * 3 + 1) ^ 0x100))

# 3. the EXE's own __ftol (0x402800): truncate-toward-zero of st0
ftol = 0x402800
for value, want in ((2.7, 2), (-2.7, -2), (0.9999, 0), (-0.5, 0), (70.710678, 70), (69.99999999999993, 69)):
    stub = HEAP_BASE + 0x100
    e.code(stub, b"\xDD\x05" + struct.pack("<I", HEAP_BASE + 0x200) + b"\xE8" + struct.pack("<i", ftol - (stub + 10)) + b"\xC3")
    e.wr(HEAP_BASE + 0x200, struct.pack("<d", value))
    check("__ftol(%r)" % value, struct.unpack("<i", struct.pack("<I", e.call(stub)))[0], want)

# 4. stdcall argument cleanup: GetSystemMetrics takes one argument, so its stub is `ret 4`.
stub = HEAP_BASE + 0x500
getsystemmetrics = next(a for a, n in e.stubs.items() if n == "GetSystemMetrics")
e.code(stub, b"\x68\x07\x00\x00\x00\xE8" + struct.pack("<i", getsystemmetrics - (stub + 10)) + b"\x8B\xC4\xC3")
check("stdcall stub leaves ESP balanced", e.call(stub), (STACK_TOP - 4) & 0xFFFFFFFF)
check("stdcall stub logged with args", e.log[-1], ("GetSystemMetrics", [7]))

# 5. code replaced under an already executed address must not run the stale translated block
e.code(stub, b"\xB8\x2A\x00\x00\x00\xC3")       # mov eax, 42 ; ret
check("stale translated block dropped", e.call(stub), 42)

# 6. an import the EXE does not have: every stub must be the real `ret n` the import table points at
wsprintf = next(a for a, n in e.stubs.items() if n == "wsprintfA")
check("cdecl wsprintfA stub is a bare ret", e.rd(wsprintf, 1), b"\xC3")

# 6b. ... and `ret n` with the RIGHT n: BitBlt has nine parameters.  A wrong count here does not fail
#     where it happens - it returns into garbage a few calls later, or leaves the caller's frame off
imports = {name: addr for addr, name in e.stubs.items()}
for name, argc in (("BitBlt", 9), ("StretchBlt", 11), ("CreatePolyPolygonRgn", 4), ("CreatePolygonRgn", 3),
                   ("CreatePolygonRgnIndirect", 1)):
    if name in imports:
        check("%s stub is ret %d" % (name, 4 * argc), e.rd(imports[name], 3), b"\xC2" + struct.pack("<H", 4 * argc))

# 7. the original's needle code against an independent transcription (tests/golden/analog_hands.txt has
#    the complete domain; here a pseudo-random grid, with the emulator's own fsin and with Python's)
from emu import analog_paint
DEG = (lambda h, m, s: 30 * h - 90 + m // 2, lambda h, m, s: 6 * m - 90, lambda h, m, s: 6 * s - 90)
NEEDLES = {                                 # variant: (cx, cy, [(w, l, t) for hour, minute, second])
    0: (198, 185, [(8, 70, 9), (7, 90, 8), (3, 95, 7)]),
    1: (120, 110, [(6, 35, 8), (5, 50, 8), (2, 60, 8)]),
    2: (90, 82, [(5, 30, 7), (4, 40, 7), (2, 45, 7)]),
    3: (73, 66, [(4, 26, 6), (4, 33, 6), (2, 38, 6)]),
}


def model(variant, hand, deg):
    cx, cy, table = NEEDLES[variant]
    w, length, tail = table[hand]
    th = deg * 0.017453293005625408
    s, c = math.sin(th), math.cos(th)
    return [(cx + int(w * s), cy - int(w * c)), (cx + int(length * c), cy + int(length * s)),
            (cx - int(w * s), cy + int(w * c)), (cx - int(tail * c), cy - int(tail * s))]


rng = random.Random(20031001)
times = [(rng.randrange(24), rng.randrange(60), rng.randrange(60)) for _ in range(40)]
times += [(0, 0, 0), (3, 0, 0), (10, 10, 30), (12, 30, 15), (23, 59, 59), (0, 15, 15), (6, 45, 30)]
for python_math in (False, True):
    bad = 0
    for variant in range(4):
        for t in times:
            polys = analog_paint(variant, *t, python_math=python_math)
            want = [model(variant, hand, DEG[hand](*t)) for hand in range(3)]
            if [list(map(tuple, p)) for p in polys] != [list(map(tuple, p)) for p in want]:
                bad += 1
                if bad <= 3:
                    print("   variant %d %r\n     got  %r\n     want %r" % (variant, t, polys, want))
    check("needles == transcription (%s)" % ("python math" if python_math else "emulator fsin"), bad, 0)
from emu import emulator
check("python-math trampoline sites in ANALOG0", len(emulator("CLOCK/ANALOG0.EXE", python_math=True).x87_hooks), 6)

# 8. the digital clocks over the handle-level GDI model: WM_CREATE (through the region builder and
#    its 95,760 GetPixel calls) and every WM_PAINT must leave the stack exactly where they found it,
#    and a fresh window flaps 12:34:56 in the way the golden vectors describe (column, row)
from emu import DigitalOracle


def cells(plan, cell_w, cell_h):
    return [(plan[2 + 2 * d].sx // cell_w, plan[2 + 2 * d].sy // cell_h) for d in range(6)]


o = DigitalOracle(0)
check("DIGITAL0 WM_CREATE returns balanced", o.e.balanced(), True)
check("DIGITAL0 WM_CREATE loads 14 bitmaps + 50 ms timer", [ev for ev in o.events if ev[0] == "SetTimer"], [("SetTimer", [0x100, 1, 50, 0])])
first = o.frame((12, 34, 56))
check("DIGITAL0 first repaint still shows 0:0:0", cells(first, 36, 39), [(0, 0)] * 6)
for _ in range(4):
    o.frame((12, 34, 56))
check("DIGITAL0 fifth repaint shows 12:34:56", cells(o.frame((12, 34, 56)), 36, 39), [(1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0)])
check("DIGITAL0 frames leave the stack balanced", o.e.balanced(), True)
check("DIGITAL0 plan has 15 blits, none out of bounds", (len(first), len(o.gdi.out_of_bounds), len(o.gdi.odd)), (15, 0, 0))

print("emu self-test: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
