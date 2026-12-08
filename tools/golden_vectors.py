"""Record golden vectors from the ORIGINAL binaries (through the Unicorn oracle) for the tests.

    python -I -X utf8 tools/golden_vectors.py          # rewrite tests/golden/*.txt

Requires the extracted originals (extracted/YUKIKAZE, untrusted, only ever *interpreted* by the
emulator) and unicorn; the generated files are committed so the tests themselves need neither.
"""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from emu import analog_paint

GOLDEN = ROOT / "tests" / "golden"


def analog_hands():
    """Every angle each hand of ANALOG0..3 can ever show.

    The original derives the hour angle from 30*h - 90 + minute/2 and the other two from 6*x - 90, so
    the complete domain is 720 + 60 + 60 integer angles per face.  Recorded through WM_PAINT, so
    each polygon is exactly the array of POINTs the original handed to GDI Polygon()."""
    out = []
    for variant in range(4):
        seen = {}
        for h in range(24):
            for m in range(60):
                hour, minute, _second = analog_paint(variant, h, m, 0)
                seen.setdefault((0, 30 * h - 90 + m // 2), hour)
                seen.setdefault((1, 6 * m - 90), minute)
        for s in range(60):
            _hour, _minute, second = analog_paint(variant, 0, 0, s)
            seen.setdefault((2, 6 * s - 90), second)
        assert len(seen) == 840, (variant, len(seen))
        for (hand, deg) in sorted(seen):
            pts = [c for p in seen[(hand, deg)] for c in p]
            assert len(pts) == 8
            out.append([variant, hand, deg] + pts)
    return out


def crosscheck():
    """The optional Python-math trampoline and the emulator's own fsin/fcos must agree."""
    rng = random.Random(77)
    for _ in range(40):
        v, h, m, s = rng.randrange(4), rng.randrange(24), rng.randrange(60), rng.randrange(60)
        assert analog_paint(v, h, m, s) == analog_paint(v, h, m, s, python_math=True), (v, h, m, s)
    print("cross-check: emulator fsin/fcos == Python math on 40 random faces")


def write(name, header, rows):
    GOLDEN.mkdir(parents=True, exist_ok=True)
    path = GOLDEN / name
    with open(path, "w", encoding="ascii", newline="\n") as f:
        for line in header:
            f.write("# %s\n" % line)
        for row in rows:
            f.write(" ".join(str(v) for v in row) + "\n")
    print("wrote %s: %d rows" % (path.relative_to(ROOT), len(rows)))


def main():
    crosscheck()
    write("analog_hands.txt", [
        "Golden vectors: hand polygons of the original ANALOG<n>.EXE, recorded through tools/emu.py",
        "(original WM_PAINT code interpreted by Unicorn, MSVC control word 0x27F).",
        "Columns: variant hand(0=hour,1=minute,2=second) angle-in-degrees x0 y0 x1 y1 x2 y2 x3 y3",
        "Complete domain: every integer angle each hand can take (720 hour + 60 minute + 60 second).",
    ], analog_hands())


if __name__ == "__main__":
    main()
