"""Derive the per-variant hand formula of ANALOG0..3 from the emulator oracle.

Every coordinate of every polygon point is assumed to be  `base +/- trunc(k * f)`  with
base = centre x or y, f = sin or cos of the hand angle and k one of the variant's double constants
(or twice one of them: the smaller variants double a register with `fadd st(0), st(0)`).
The oracle is sampled on a fixed pseudo-random grid; the candidates that survive every sample are
printed, one per coordinate.

    python -I -X utf8 tools/fit_analog_hands.py
"""
import math
import random
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from emu import analog_paint, emulator

CENTRE = {0: (198, 185), 1: (120, 110), 2: (90, 82), 3: (73, 66)}
HANDS = ("hour", "minute", "second")
DEG = (lambda h, m, s: 30 * h - 90 + m // 2, lambda h, m, s: 6 * m - 90, lambda h, m, s: 6 * s - 90)


def constants(variant):
    e = emulator("CLOCK/ANALOG%d.EXE" % variant)
    vals = []
    for a in range(0x40A1D0, 0x40A228, 8):
        v = struct.unpack("<d", e.rd(a, 8))[0]
        if abs(v) > 1e-10:
            vals.append((a, v))
    return vals


def trunc(x):
    return int(x)          # Python int() truncates toward zero, like the original __ftol


def main():
    rng = random.Random(20031001)
    times = [(rng.randrange(24), rng.randrange(60), rng.randrange(60)) for _ in range(160)]
    times += [(h, 0, 0) for h in range(24)] + [(0, m, 0) for m in range(0, 60, 5)] + [(0, 0, s) for s in range(0, 60, 5)]
    for variant in range(4):
        consts = constants(variant)
        mults = sorted({v for _, v in consts} | {2 * v for _, v in consts if abs(v) < 100})
        kdeg = next(v for _, v in consts if 0.01 < abs(v) < 0.02)
        cx, cy = CENTRE[variant]
        data = [(t, analog_paint(variant, *t)) for t in times]
        print("=== ANALOG%d  centre (%d, %d)  deg->rad %r" % (variant, cx, cy, kdeg))
        for hand in range(3):
            rows = []
            for p in range(4):
                for axis in range(2):
                    base = cx if axis == 0 else cy
                    hits = []
                    for f_idx, fname in ((0, "sin"), (1, "cos")):
                        for k in mults:
                            ok = True
                            for (h, m, s), polys in data:
                                th = DEG[hand](h, m, s) * kdeg
                                f = math.sin(th) if f_idx == 0 else math.cos(th)
                                want = polys[hand][p][axis]
                                got = base + trunc(k * f)
                                if got != want:
                                    ok = False
                                    break
                            if ok:
                                hits.append((fname, k, "+"))
                            ok = True
                            for (h, m, s), polys in data:
                                th = DEG[hand](h, m, s) * kdeg
                                f = math.sin(th) if f_idx == 0 else math.cos(th)
                                if base - trunc(k * f) != polys[hand][p][axis]:
                                    ok = False
                                    break
                            if ok:
                                hits.append((fname, k, "-"))
                    rows.append("%s%s: %s" % ("xy"[axis], p, "  ".join("%s %s trunc(%r*%s)" % (
                        "cx" if axis == 0 else "cy", sg, k, fn) for fn, k, sg in hits) or "NO FORMULA"))
            print("  %-6s %s" % (HANDS[hand], " | ".join(rows)))


if __name__ == "__main__":
    main()
