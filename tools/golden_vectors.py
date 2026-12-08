"""Record golden vectors from the ORIGINAL binaries (through the Unicorn oracle) for the tests.

    python -I -X utf8 tools/golden_vectors.py          # rewrite tests/golden/*.txt
    python -I -X utf8 tools/golden_vectors.py digital  # only the digital clock vectors

Requires the extracted originals (extracted/YUKIKAZE, untrusted, only ever *interpreted* by the
emulator) and unicorn; the generated files are committed so the tests themselves need neither.
"""
import collections
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from emu import DigitalOracle, analog_paint
from digital_model import K_GLYPH, K_MASK, RefClock

GOLDEN = ROOT / "tests" / "golden"

SRCAND, SRCPAINT, SRCCOPY = 0x8800C6, 0xEE0086, 0xCC0020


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


# ---------------------------------------------------------------- digital clocks

Template = collections.namedtuple("Template", "variant plate_w plate_h colon_x colon_y colon_w colon_h cell_w cell_h digits")
# digits = ((x, y) of digit 0 .. digit 5); every digit is blitted cell_w-1 x cell_h-1 pixels


def digital_times():
    """One time per timer tick.  Walks a window through every state its digits can be drawn in.

    What a digit's cell depends on: its group's latched value, that group's flip counter (0..3) and
    whether the latched value equals the current second (the original's quirk: then the ones digit
    does not flap).  So the domain to see is, per group: every value x every counter x both
    outcomes of that comparison - plus column 10 of the hour ones (23:59:59) - plus counters left
    over after the clock stepped BACK mid-flap (latched == clock again, counter still 1..3)."""
    times = []

    def frames(t, n):
        times.extend([t] * n)

    def away(a, sec):
        """A later moment that differs from `a[:2]` in hour and minute and shows second `sec`."""
        h, m = (a[0] + 5) % 24, (a[1] + 11) % 60
        return (h, (m + 1) % 60 if m == a[1] else m, sec)

    a_list = [(i % 24, (7 * i) % 60, (13 * i + 5) % 60) for i in range(60)]       # covers every value
    for mode in ("second unlike hour and minute", "second == latched hour", "second == latched minute"):
        for a in a_list:
            frames(a, 4)                                    # settle there ...
            if mode == "second unlike hour and minute":
                sec = (a[2] + 29) % 60
                while sec in (a[0], a[1], a[2]):
                    sec = (sec + 1) % 60
            elif mode == "second == latched hour":
                sec = a[0]
            else:
                sec = a[1]
            frames(away(a, sec), 4)                        # ... then move on: counters 0..3
    # column 10: the hour ones shows its 3 -> 0 flap only at exactly 23:59:59
    for b, n in (((0, 0, 0), 4), ((5, 7, 23), 4), ((5, 7, 23), 1), ((23, 59, 59), 1), ((5, 7, 23), 2),
                 ((23, 59, 59), 1), ((5, 7, 23), 3), ((23, 59, 59), 1)):
        frames((23, 59, 59), 4)
        frames(b, n)
    # clock stepped back mid-flap: counters stay at 1 (every second), 2 (seconds 0..9), 3 (0..4)
    for s in range(60):
        for r in ((1,) if s > 9 else (1, 2) if s > 4 else (1, 2, 3)):
            a = (s % 24, (7 * s + 3) % 60, s)
            frames(away(a, (s + 17) % 60), 4)                # leave cleanly (a stale counter would
            frames(a, 4)                                     # otherwise carry into the next round) ...
            frames(away(a, (s + 17) % 60), r)                # r ticks away: counters 1..r
            frames(a, 1)                                     # ... and back on a: the counter stays at r
    # settled states whose second equals their hour / their minute (counter 0, no flap)
    for i in range(24):
        frames((i, (5 * i + 2) % 60, i), 4)
    for i in range(60):
        frames((i % 24, (7 * i + 1) % 60, (7 * i + 1) % 60), 4)
    rng = random.Random(2026)
    for _ in range(60):
        frames((rng.randrange(24), rng.randrange(60), rng.randrange(60)), rng.choice((1, 4, 4, 5)))
    return times


def digital_keys(ref, now):
    """What the three digit groups' cells depend on, read BEFORE the frame is drawn."""
    (H, M, S), (ch, cm, cs), sec = ref.latched, ref.count, now[2]
    return (("h", H, ch, H == sec, (H, M, S) == (23, 59, 59)), ("m", M, cm, M == sec), ("s", S, cs, S == sec))


def digital_domain():
    hour = {("h", h, k, eq, False) for h in range(24) for k in range(4) for eq in (False, True)}
    hour |= {("h", 23, k, eq, True) for k in range(4) for eq in (False, True)}
    minute = {("m", m, k, eq) for m in range(60) for k in range(4) for eq in (False, True)}
    second = {("s", s, k, False) for s in range(60) for k in range(4)} | {("s", s, 0, True) for s in range(60)}
    second |= {("s", s, 1, True) for s in range(60)} | {("s", s, 2, True) for s in range(10)} | {("s", s, 3, True) for s in range(5)}
    return {"h": hour, "m": minute, "s": second}


def digital_template(plan, variant):
    """The constant part of a variant's plan, read off one frame."""
    cell = plan[2]
    return Template(variant, plan[0].w, plan[0].h, plan[1].x, plan[1].y, plan[1].w, plan[1].h, cell.w + 1, cell.h + 1,
                    tuple((plan[2 + 2 * d].x, plan[2 + 2 * d].y) for d in range(6)))


def check_plan(plan, t):
    """True when `plan` has the shape every recorded frame must have (plate, colon, 12 digit blits, present)."""
    if len(plan) != 15:
        return False
    plate, colon, present = plan[0], plan[1], plan[14]
    if (plate.x, plate.y, plate.w, plate.h, plate.bmp, plate.sx, plate.sy, plate.rop) != (0, 0, t.plate_w, t.plate_h, 101, 0, 0, SRCCOPY):
        return False
    if (colon.x, colon.y, colon.w, colon.h, colon.bmp, colon.sx, colon.sy, colon.rop) != (
            t.colon_x, t.colon_y, t.colon_w, t.colon_h, 116, 0, 0, SRCCOPY):
        return False
    if (present.x, present.y, present.w, present.h, present.bmp, present.sx, present.sy, present.rop) != (0, 0, t.plate_w, t.plate_h, None, 0, 0, SRCCOPY):
        return False
    for d in range(6):
        mask, glyph = plan[2 + 2 * d], plan[3 + 2 * d]
        rect = (t.digits[d][0], t.digits[d][1], t.cell_w - 1, t.cell_h - 1)
        if (mask.x, mask.y, mask.w, mask.h) != rect or (glyph.x, glyph.y, glyph.w, glyph.h) != rect:
            return False
        if (glyph.sx, glyph.sy) != (mask.sx, mask.sy):
            return False
        if (mask.rop, glyph.rop, mask.bmp, glyph.bmp) != (SRCAND, SRCPAINT, K_MASK[d], K_GLYPH[d]):
            return False
        if mask.sx % t.cell_w or mask.sy % t.cell_h:
            return False
    return True


def digital_frames():
    """-> (lines, templates): every BitBlt the original DIGITAL0..3 issues per timer tick.

    Both the emulator and the disassembly transcription (digital_model.py) are run over the same
    ticks; one disagreement, one malformed plan or one state left unseen stops the recording."""
    times = digital_times()
    lines, templates, seen = [], [], {"h": set(), "m": set(), "s": set()}
    for variant in range(4):
        oracle = DigitalOracle(variant)
        ref = RefClock()
        assert ref.latched == [0, 0, 0]
        lines.append("I %d 0 0 0" % variant)
        t = None
        for now in times:
            for group, key in zip("hms", digital_keys(ref, now)):
                seen[group].add(key)
            want = ref.frame(now)
            plan = oracle.frame(now)
            assert oracle.e.balanced(), "an import stub left the stack unbalanced"
            if t is None:
                t = digital_template(plan, variant)
                templates.append(t)
            assert check_plan(plan, t), (variant, now, plan)
            cells = []
            for d in range(6):
                mask = plan[2 + 2 * d]
                got = (mask.sx // t.cell_w, mask.sy // t.cell_h)
                assert got == want[d], ("transcription disagrees with the original", variant, now, d, got, want[d])
                cells.append(got[0] * 4 + got[1])
            lines.append(("P %d %d %d %d " % ((variant,) + now)) + " ".join(str(c) for c in cells))
        assert not oracle.gdi.out_of_bounds and not oracle.gdi.odd, (variant, oracle.gdi.out_of_bounds, oracle.gdi.odd)
        print("digital%d: %d frames" % (variant, len(times)))
    domain = digital_domain()
    for group in "hms":
        missing = domain[group] - seen[group]
        assert not missing, "states never reached for %s: %s" % (group, sorted(missing)[:10])
    return lines, templates


def write(name, header, rows):
    """`rows`: lists of numbers (one line each) or preformatted lines."""
    GOLDEN.mkdir(parents=True, exist_ok=True)
    path = GOLDEN / name
    with open(path, "w", encoding="ascii", newline="\n") as f:
        for line in header:
            f.write("# %s\n" % line)
        for row in rows:
            f.write((row if isinstance(row, str) else " ".join(str(v) for v in row)) + "\n")
    print("wrote %s: %d rows" % (path.relative_to(ROOT), len(rows)))


def write_digital():
    lines, templates = digital_frames()
    write("digital_frames.txt", [
        "Golden vectors: BitBlt plans of the original DIGITAL<n>.EXE, recorded through tools/emu.py",
        "(original WM_TIMER + WM_PAINT code interpreted by Unicorn over a handle-level GDI model).",
        "I v h m s            reset: the window starts showing h:m:s (as WM_CREATE leaves it), counters 0",
        "T v plate_w plate_h colon_x colon_y colon_w colon_h cell_w cell_h then (x y) of digits 0..5",
        "P v h m s c0..c5     one timer tick at h:m:s: each digit's sheet cell as column*4 + row",
        "                     (order matters: consecutive P lines of a variant are consecutive ticks)",
        "Digit order: hour tens, hour ones, minute tens, minute ones, second tens, second ones.",
        "Every plan is: plate (101) SRCCOPY; colon (116) SRCCOPY; per digit mask SRCAND then glyph",
        "SRCPAINT at the same rectangle and source cell; back buffer SRCCOPY to the window.",
        "Complete domain: each group's latched value x flip counter (0..3) x (latched == current second),",
        "the 23:59:59 column, and counters surviving a backward clock step (1 for every second, 2 and 3",
        "for part).  Verified against the disassembly transcription frame by frame while recording.",
    ], ["T %d %s" % (t.variant, " ".join(str(v) for v in t[1:9])) + " " + " ".join("%d %d" % p for p in t.digits) for t in templates]
       + lines)


def main():
    crosscheck()
    wanted = sys.argv[1:]
    if not wanted or "analog" in wanted:
        write("analog_hands.txt", [
            "Golden vectors: hand polygons of the original ANALOG<n>.EXE, recorded through tools/emu.py",
            "(original WM_PAINT code interpreted by Unicorn, MSVC control word 0x27F).",
            "Columns: variant hand(0=hour,1=minute,2=second) angle-in-degrees x0 y0 x1 y1 x2 y2 x3 y3",
            "Complete domain: every integer angle each hand can take (720 hour + 60 minute + 60 second).",
        ], analog_hands())
    if not wanted or "digital" in wanted:
        write_digital()


if __name__ == "__main__":
    main()
