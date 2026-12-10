"""Record golden vectors from the ORIGINAL binaries (through the Unicorn oracle) for the tests.

    python -I -X utf8 tools/golden_vectors.py          # rewrite tests/golden/*.txt
    python -I -X utf8 tools/golden_vectors.py digital  # only the digital clock vectors

Requires the extracted originals (extracted/YUKIKAZE, untrusted, only ever *interpreted* by the
emulator) and unicorn; the generated files are committed so the tests themselves need neither.
"""
import collections
import itertools
import math
import random
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_assets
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


# ---------------------------------------------------------------- calendar

from emu import CalendarOracle
import calendar_model as cm

WM_COMMAND = 0x0111
# months whose click mapping is recorded: starts Saturday / Sunday / Saturday with six rows / Thursday / Sunday
CLICK_MONTHS = ((2003, 2), (2000, 10), (2000, 7), (2001, 2), (2002, 9))
# (month, today) pairs whose paint plan is recorded
PLAN_FRAMES = (((2003, 2), (2003, 2, 23)), ((2000, 10), (2000, 10, 1)), ((2001, 12), (2001, 12, 31)),
               ((2008, 5), (2008, 5, 6)), ((2009, 9), (2009, 9, 23)), ((2010, 12), (1900, 1, 1)),
               ((2000, 1), (2000, 1, 1)), ((2005, 7), (2005, 7, 18)))
# (month, today, selected day) whose paint plan is recorded with that day selected: a weekday, a Saturday,
# a Sunday, today itself, a holiday (1 Jan 2000), and a selection left over from the month shown before
SELECT_FRAMES = (((2003, 2), (2003, 2, 23), (2003, 2, 5)), ((2003, 2), (2003, 2, 23), (2003, 2, 8)),
                 ((2003, 2), (2003, 2, 23), (2003, 2, 9)), ((2003, 2), (2003, 2, 23), (2003, 2, 23)),
                 ((2003, 2), (2003, 2, 5), (2003, 2, 5)), ((2003, 2), (2003, 2, 8), (2003, 2, 8)),
                 ((2000, 1), (1900, 1, 1), (2000, 1, 1)), ((2000, 1), (1900, 1, 1), (2000, 1, 2)),
                 ((2000, 1), (1900, 1, 1), (2000, 1, 3)), ((2000, 2), (1900, 1, 1), (2000, 1, 31)))
GRID = {1: (20, 58, 24, 23), 2: (14, 47, 19, 17)}    # day grid origin and cell pitch, logical pixels
# months whose memo file handling is recorded: the read that comes with every grid, and SAVE's write
MEMO_FILE_MONTHS = ((2003, 2), (2000, 1), (2010, 12))
NAVIGATIONS = (((2003, 2), [1004] * 3 + [1001] * 2 + [1003] + [1002] * 3 + [1001, 1002] + [1003] * 3),
               ((2000, 1), [1003, 1001, 1004, 1002]), ((2010, 12), [1004, 1002, 1003, 1001]),
               ((2000, 6), [1001] * 3 + [1002] * 3), ((2010, 1), [1002, 1002] * 2 + [1001] * 3),
               ((2005, 12), [1004, 1001, 1003, 1002, 1004, 1001]), ((2000, 2), [1003, 1003, 1002, 1001]),
               ((2005, 1), [1003, 1003, 1002, 1002, 1003, 1004, 1003, 1001, 1004]))   # back across New Year


def blit_text(plan):
    return " ".join("%d,%d,%d,%d,%d,%d,%d,%x" % (b.x, b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop) for b in plan)


def day_point(variant, y, m, d):
    """A client point inside the cell of day `d` of month (y, m) in that variant."""
    gx, gy, pitch_x, pitch_y = GRID[variant]
    cell = cm.weekday(y, m, 1) + d - 1
    return gx + pitch_x * (cell % 7) + 2, gy + pitch_y * (cell // 7) + 2


def calendar_grids():
    """-> lines.  Grids, button navigation, click mapping and paint plans of the ORIGINAL calendars
    (both variants; the emulator's answer must equal the disassembly transcription month by month),
    plus the law model's grids for every month of 2000..2099."""
    oracles = {v: CalendarOracle(v, today=(2000, 1, 1)) for v in (1, 2)}
    lines = []
    for y in range(2000, 2011):
        for m in range(1, 13):
            grids = []
            for v in (1, 2):
                assert oracles[v].show(y, m), (v, y, m)
                gy, gm, day, type_ = oracles[v].grid()
                assert (gy, gm) == (y, m)
                grids.append((day, list(type_)))
            assert grids[0] == grids[1], ("the two originals disagree", y, m)
            day, type_ = grids[0]
            first, days = day.index(1), max(day)
            assert (first, days, day, type_) == cm.grid_original(y, m), ("transcription disagrees", y, m)
            lines.append("G %d %d %d %d %s" % (y, m, first, days, "".join(map(str, type_))))
    for y in range(2000, 2100):
        for m in range(1, 13):
            first, days, _day, type_ = cm.grid_law(y, m)
            lines.append("L %d %d %d %d %s" % (y, m, first, days, "".join(map(str, type_))))
    for (y, m), cmds in NAVIGATIONS:
        results = []
        for v in (1, 2):
            o = oracles[v]
            assert o.show(y, m)
            out = []
            for cmd in cmds:
                o.message(WM_COMMAND, cmd)
                out.append("%d-%d" % o.shown())
            results.append(out)
        assert results[0] == results[1]
        lines.append("N %d %d %s %s" % (y, m, ",".join(map(str, cmds)), " ".join(results[0])))
    for v in (1, 2):
        o = oracles[v]
        for (y, m), today in PLAN_FRAMES:
            assert o.show(y, m)
            o.set_today(*today)
            plan = [b for b in o.paint() if b.bmp is not None]          # without the final present
            assert not o.gdi.out_of_bounds and not o.gdi.odd, (v, y, m, o.gdi.out_of_bounds, o.gdi.odd)
            lines.append("P %d %d %d %d %d %d %s" % ((v, y, m) + today + (blit_text(plan),)))
        for (y, m), today, sel in SELECT_FRAMES:
            assert o.show(y, m)
            o.set_today(*today)
            if sel[:2] != (y, m):                                        # selected in the month shown before
                assert o.show(sel[0], sel[1])
            assert o.click(*day_point(v, sel[0], sel[1], sel[2])) == sel
            assert o.show(y, m)
            assert o.selected() == sel, (v, sel, o.selected())
            plan = [b for b in o.paint() if b.bmp is not None]
            assert not o.gdi.out_of_bounds and not o.gdi.odd, (v, y, m, o.gdi.out_of_bounds, o.gdi.odd)
            lines.append("S %d %d %d %d %d %d %d %d %d %s" % ((v, y, m) + today + sel + (blit_text(plan),)))
        memo_plans = []
        o.memo_create()                                                   # loads its bitmaps and creates its controls
        for sel in ((2001, 12, 29), (2000, 1, 1), (2010, 9, 3), (2005, 10, 20)):
            o.e.set_u32(o.G_SEL_Y, sel[0])
            o.e.set_u32(o.G_SEL_M, sel[1])
            o.e.set_u32(o.G_SEL_D, sel[2])
            plan = o.memo_paint()
            memo_plans.append((sel, blit_text(plan)))
        if v == 1:
            memo_v1 = memo_plans
            lines += ["M 1 %d %d %d %s" % (sel + (blits,)) for sel, blits in memo_plans]
        else:
            assert memo_plans == memo_v1, "the memo windows of the two originals differ"
        file_lines = []
        for y, m in MEMO_FILE_MONTHS:
            o.file_handle = 0x5150                        # a memo file exists, as far as the original knows
            assert o.show(y, m)
            away, back = (2, 1) if m < 12 else (1, 2)   # leave the month and come back: its grid is rebuilt
            o.step(away)
            o.step(back)
            assert o.shown() == (y, m)
            calls = o.file_calls()
            assert [name for name, _ in calls] == ["fopen", "fread", "fclose"], calls
            assert calls[0][1][0] == o.NAME_BUF and o.e.cstr(calls[0][1][1]) == b"r"
            file_lines.append("R %d %d %s %d" % (y, m, o.file_name(), calls[1][1][1] * calls[1][1][2]))
            for d in (1, 15, 31):
                o.select(y, m, d)
                where, limit = o.memo_save()
                calls = o.file_calls()
                assert [name for name, _ in calls] == ["fopen", "fwrite", "fclose"], calls
                assert o.e.cstr(calls[0][1][1]) == b"w"
                buf, size, count = calls[1][1][:3]
                file_lines.append("W %d %d %d %d %d %d %d" % (
                    y, m, d, where - o.G_MEMO, limit, buf == o.G_MEMO, size * count))
        if v == 1:
            file_v1 = file_lines
            lines += file_lines
        else:
            assert file_lines == file_v1, "the memo files of the two originals differ"
        plate = o.paint()[0]
        for (y, m) in CLICK_MONTHS:
            assert o.show(y, m)
            for py in range(plate.h):
                start, current = 0, o.click(0, py)
                for px in range(1, plate.w + 1):
                    sel = o.click(px, py) if px < plate.w else object()
                    if sel != current:
                        if current is not None:
                            lines.append("C %d %d %d %d %d %d %d" % ((v, py, start, px - 1) + current))
                        start, current = px, sel
    return lines


def write_calendar():
    rows = calendar_grids()
    write("calendar_grids.txt", [
        "Golden vectors of the original CALENDAR<n>.EXE, recorded through tools/emu.py (its window",
        "procedures interpreted by Unicorn over a handle-level GDI model) and cross-checked against the",
        "disassembly transcription in tools/calendar_model.py month by month.",
        "G y m first days types   original month grid: first weekday (0 = Sunday), days, 42 day types",
        "                         (0 weekday, 1 Saturday, 2 Sunday, 3 holiday) of both variants",
        "L y m first days types   the law (tools/calendar_model.py grid_law) for every month of 2000..2099",
        "N y m ids results        WM_COMMAND button ids from month (y, m), then the month shown after each",
        "                         (1001 / 1002 = previous / next year, 1003 / 1004 = previous / next month)",
        "P v y m ty tm td blits   WM_PAINT plan with that month shown and \"today\" at ty-tm-td (1900-1-1 =",
        "                         none); blit = x,y,w,h,bmp,sx,sy,rop, in the original's order",
        "S v y m ty tm td sy sm sd blits   the same with day sy-sm-sd selected (the original draws it from the",
        "                         digit sheet's rows 3..5: black / light blue / light red on white)",
        "M v y m d blits          the memo window's WM_PAINT plan for the selected date (both variants share it)",
        "R y m name bytes         the memo file the original opens when it builds the grid of (y, m), and how",
        "                         many bytes it then reads into its memo buffer",
        "W y m d offset limit base bytes   SAVE with day d selected: the edit text goes to <offset> bytes into",
        "                         that buffer (at most <limit>), then <bytes> are written from the buffer's base",
        "C v y x0 x1 sy sm sd     a click at client row y, x in [x0, x1], leaves (sy, sm, sd) selected;",
        "                         day 0 = an empty cell; values outside 1..31 are the original reading past",
        "                         its 42-cell array (the strip right of the grid and its last row)",
        "The original accepts the years 2000..2010 only.  Where its holiday rules were wrong for its own",
        "years (it misses the 6 May 2008 and 2009) the law lines differ from the G lines on purpose.",
    ], rows)


# ---------------------------------------------------------------- calculators

from fractions import Fraction
from emu import CalculatorOracle

CALC_TAPE_CHARS = {1: 16, 2: 19}                  # how many glyphs of a tape line fit its panel
CALC_DIGITS = {1: 9, 2: 5}
CALC_TOKENS = {100 + d: str(d) for d in range(10)}
CALC_TOKENS.update({110: "+", 111: "-", 112: "*", 113: "/", 114: "=", 115: "AC", 116: "C", 117: "M+", 118: "M-",
                    119: "MR", 120: "MC", 121: ".", 122: "%"})
CALC_PRECISION = 16                              # significant digits the remake keeps between operations


def calc_fields(b):
    """One recorded blit as the tuple the vectors carry: x, y, w, h, bmp, sx, sy, rop."""
    return tuple(int(getattr(b, f)) for f in ("x", "y", "w", "h", "bmp", "sx", "sy")) + (b.rop,)


def calc_blit_text(plan):
    """A plan of such tuples as the vectors spell it."""
    return " ".join("%d,%d,%d,%d,%d,%d,%d,%x" % b for b in plan)


def calc_plan(o, display="", line_b="", line_c="", flag_m=0, flag_e=0xFF, show=1):
    """The original's WM_PAINT for any state (written straight into its globals, every call from a
    clean slate): the plan without the final present, as [(x, y, w, h, bmp, sx, sy, rop)]."""
    o.put(display=display, line_b=line_b, line_c=line_c, flag_m=flag_m, flag_e=flag_e, show=show)
    plan = [b for b in o.paint() if b.bmp is not None]
    assert not o.gdi.out_of_bounds and not o.gdi.odd, (o.variant, display, o.gdi.out_of_bounds, o.gdi.odd)
    return [calc_fields(b) for b in plan]


def calc_template(o):
    """The constants of a variant's paint, read off plans asked of the emulator on the spot: the display
    cells, the marks and the tape.  Every number is a difference between two plans, and what the plans
    must have in common is asserted on the way."""
    v = o.variant
    base = calc_plan(o, display="1")
    assert base[0][:5] == (0, 0) + o.SIZE[v] + (101,) and base[1][4] == 104 and base[1][7] == 0xCC0020
    cell = base[1]                                                    # the rightmost cell, digit 1
    two = calc_plan(o, display="11")[1:]                              # the plan draws from the right
    assert two[0] == cell and two[1][1:5] == cell[1:5] and two[1][6:] == cell[6:]   # the same cell, one step left
    t = {"digit_x": cell[0], "digit_dx": cell[0] - two[1][0], "digit_y": cell[1], "digit_w": cell[2],
         "digit_h": cell[3], "sheet_x": cell[5], "sheet_dx": cell[5] - two[1][5], "digit_row": cell[6]}
    for name, text in (("point_y", "."), ("minus_y", "-")):
        got = calc_plan(o, display=text)[1]
        assert got[:6] == cell[:6], (text, got)
        t[name] = got[6]
    assert calc_plan(o, display="E")[1] == calc_plan(o, display="-")[1]     # the E reads the minus's cell
    marks = calc_plan(o, display="", flag_m=1, flag_e=1)
    m, e = marks[1], marks[2]
    assert len(marks) == 3 and m[4] == 104 and (e[0], m[2], m[3], e[6], e[7]) == (m[0], e[2], e[3], m[6], m[7])
    assert m[6] == t["point_y"]                                       # both marks sit in the point row
    t.update(mark_x=m[0], mark_m_y=m[1], mark_e_y=e[1], mark_m_sx=m[5], mark_e_sx=e[5], mark_size=m[2])
    tape = calc_plan(o, display="", line_b="1", line_c="1")
    b, c = tape[1:3], tape[3:5]
    assert len(tape) == 5 and all(x[4] == 105 for x in b + c) and [x[7] for x in b] == [0x8800C6, 0xEE0086]
    assert b[0][6] == 0                                               # the mask, then the ink one row lower
    assert c[0][0] == b[0][0] and c[0][2:6] == b[0][2:6] and c[1] == b[1][:1] + (c[0][1],) + b[1][2:]
    pair = calc_plan(o, display="", line_c="12")[1:]         # the base, then the two glyphs
    assert len(pair) == 4 and pair[:2] == c                  # the first glyph, as above
    for k in (0, 1):                                         # the second: one step right, and glyph 2
        assert pair[2 + k][1:5] == c[k][1:5] and pair[2 + k][6:] == c[k][6:] and pair[2 + k][5] == 2 * c[k][5]
    t["tape_dx"] = pair[2][0] - pair[0][0]
    t["glyph_pitch"] = pair[1][5]                                     # glyph '1' is column pitch * 1
    columns = calc_plan(o, display="", line_c="0123456789.+-*/=%")[1:]
    assert len(columns) == 34
    assert [x[5] for x in columns[1::2]] == [t["glyph_pitch"] * k for k in range(17)]
    assert [x[7] for x in columns] == [0x8800C6, 0xEE0086] * 17 and [x[6] for x in columns] == [0, pair[1][6]] * 17
    t.update(tape_x=b[0][0], tape_y=b[0][1], tape_dy=c[0][1] - b[0][1], glyph_w=b[0][2], glyph_h=b[0][3], glyph_dy=b[1][6])
    return t


def calc_states(v):
    """(display, line b, line c, M mark, E mark, digits shown) whose paint plan is recorded."""
    digits, fit = CALC_DIGITS[v], CALC_TAPE_CHARS[v]
    states = []
    for k in range(10):                                               # every digit in every place
        states.append(("".join(str((k + j) % 10) for j in range(digits)), "", "", 0, 0xFF, 1))
    for i in range(digits):
        for c in ".-E":
            text = ["1"] * digits
            text[i] = c
            states.append(("".join(text), "", "", 0, 0xFF, 1))
    states += [(c, "", "", 0, 0xFF, 1) for c in ".-E"]
    for flag_m in (0, 1):
        for flag_e in (0xFF, 0, 1):
            states.append(("123456789"[:digits], "12+34=", "56*78%", flag_m, flag_e, 1))
    glyphs = "0123456789.+-*/=%"
    for n in range(1, len(glyphs) + 1):
        head, tail = glyphs[:n], glyphs[n:]
        if len(head) <= fit:
            states.append(("", head, tail[:fit], 0, 0xFF, 1))         # every glyph, in both lines ...
            states.append(("", tail[:fit], head, 0, 0xFF, 1))         # ... at either end of the panel
    return states


def calc_frame_lines():
    """-> lines: layout, keys, keyboard map and paint plans of the ORIGINAL calculators."""
    lines, keyboard = [], None
    template_order = ("digit_x", "digit_dx", "digit_y", "digit_w", "digit_h", "sheet_x", "sheet_dx", "digit_row",
                      "point_y", "minus_y", "mark_x", "mark_m_y", "mark_e_y", "mark_m_sx", "mark_e_sx", "mark_size",
                      "tape_x", "tape_y", "tape_dx", "tape_dy", "glyph_w", "glyph_h", "glyph_dy", "glyph_pitch")
    for v in (1, 2):
        o = CalculatorOracle(v)
        w, h = o.SIZE[v]
        order, buttons = o.order(), o.buttons()
        assert len(order) == 24 and sorted(order) == sorted(list(CALC_TOKENS) + [130]) and list(buttons) == order
        # the start-up picture: the face as WM_CREATE leaves it, a second before the keys answer
        splash = calc_blit_text(calc_plan(o, display="0", show=0))
        assert splash == "0,0,%d,%d,109,0,0,cc0020" % (w, h), splash
        for ctl in order:                 # while the start-up picture is up no key looks pressed: a key's face ...
            for selected in (False, True):
                face = calc_fields(o.draw_item(ctl, selected)[0])
                want = (0, 0) + buttons[ctl][2:] + ((103, 0, 15 if v == 1 else 10) if ctl == 130 and selected else
                                                    (103, 0, 0) if ctl == 130 else (109,) + buttons[ctl][:2]) + (0xCC0020,)
                assert face == want, (v, ctl, selected, face)
        o.power_on()
        for ctl in order:                 # ... comes from it (EXIT's from the exit sheet, as always); afterwards ...
            rect = buttons[ctl]
            released, pressed = calc_fields(o.draw_item(ctl, False)[0]), calc_fields(o.draw_item(ctl, True)[0])
            assert len(o.draw_item(ctl, False)) == len(o.draw_item(ctl, True)) == 1
            # ... released, and of the pressed sheet when pressed - except EXIT: the exit sheet, released at
            # (0, 0) and pressed at (0, 15 / 10)
            want_released = (0, 0) + rect[2:] + ((103, 0, 0) if ctl == 130 else (101, rect[0], rect[1])) + (0xCC0020,)
            want_pressed = (0, 0) + rect[2:] + ((103, 0, 15 if v == 1 else 10) if ctl == 130 else (102, rect[0], rect[1])) + (0xCC0020,)
            assert released == want_released and pressed == want_pressed, (v, ctl, released, pressed)
            lines.append("K %d %d %d %d %d %d" % ((v, ctl) + rect))
        t = calc_template(o)
        lines.insert(len(lines) - 24, "T %d %d %d %d %d %d %s" % (
            (v, w, h, CALC_DIGITS[v], CALC_TAPE_CHARS[v], 15 if v == 1 else 10) + (" ".join(str(t[k]) for k in template_order),)))
        rows = []                                                     # the keyboard, with and without Shift / Ctrl
        for vk in range(0x08, 0x100):
            for shift, control in ((False, False), (True, False), (False, True)):
                key = o.key(vk, shift, control)
                if key is not None:
                    assert key in CALC_TOKENS, (vk, key)
                    rows.append((vk, int(shift), int(control), key))
        assert keyboard is None or rows == keyboard, "the two originals' keyboards differ"
        keyboard = rows
        inside = [o.hit_test(x, y) for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, h // 2))]
        outside = [o.hit_test(x, y) for x, y in ((-1, 0), (0, -1), (w, 0), (0, h), (w + 50, h + 50))]
        assert inside == [2] * 5 and outside == [-1] * 5, (v, inside, outside)    # dragged by everywhere: the keys were child windows
        lines.append("H %d %d %d" % (v, w, h))
        lines.append("P %d 0 _ _ 0 255 0 %s" % (v, splash))
        for display, b, c, flag_m, flag_e, show in calc_states(v):
            lines.append("P %d %s %s %s %d %d %d %s" % (
                v, display or "_", b or "_", c or "_", flag_m, flag_e, show,
                calc_blit_text(calc_plan(o, display=display, line_b=b, line_c=c, flag_m=flag_m, flag_e=flag_e, show=show))))
    return ["D %d %d %d %d" % row for row in keyboard] + lines


def write_calculator_frames():
    write("calculator_frames.txt", [
        "Golden vectors of the original CALCULATOR<n>.EXE, recorded through tools/emu.py (its window procedure",
        "interpreted by Unicorn over a handle-level GDI model).",
        "T v w h digits tape_chars exit_pressed_y then the paint's constants: digit_x digit_dx digit_y digit_w",
        "    digit_h sheet_x sheet_dx digit_row point_y minus_y mark_x mark_m_y mark_e_y mark_m_sx mark_e_sx",
        "    mark_size tape_x tape_y tape_dx tape_dy glyph_w glyph_h glyph_dy glyph_pitch",
        "        the window is the body bitmap; the display holds `digits` characters, a tape line `tape_chars`;",
        "        character i of the display from the right is drawn at (digit_x - i*digit_dx, digit_y),",
        "        digit_w x digit_h, read at (sheet_x - i*sheet_dx, row): digit d in row d*digit_row, the point",
        "        in point_y, the minus in minus_y (whose last column holds the E); the M and E marks are",
        "        mark_size square at (mark_x, mark_m_y / mark_e_y), read from the point row; a tape line's",
        "        character i is at (tape_x + i*tape_dx, tape_y for b / + tape_dy for c), glyph_w x glyph_h, read",
        "        from the glyph sheet at column glyph_pitch*(digit, or 10 '.' 11 '+' 12 '-' 13 '*' 14 '/' 15 '='",
        "        16 '%'): row 0 with SRCAND, then row glyph_dy with SRCPAINT",
        "K v id x y w h           the 24 keys in the originals' order; every key's face is its own rectangle of",
        "                        the body (101) released and of 102 pressed, except EXIT (130): the exit sheet",
        "                        (103), released at (0, 0) and pressed at (0, exit_pressed_y).  While the",
        "                        start-up picture is up every other key shows its rectangle of that picture (109),",
        "                        pressed or not (the keys do not answer then).",
        "D vk shift ctrl id       the key the original clicks for a virtual key (both originals agree)",
        "H v w h                  hit test: dragged by everywhere inside, nothing outside",
        "P v display line_b line_c flag_m flag_e show blits   WM_PAINT plan for that state (_ = an empty string;",
        "        flag_e 255 = the E mark is off; show 0 = the start-up picture is still up and nothing else is",
        "        drawn); blit = x,y,w,h,bmp,sx,sy,rop in the original's order, without the final present",
        "The states are written straight into the original's globals: what its own keys lead to is a subset.",
        "A tape line no longer than the panel's is recorded - the original drew a longer one off the panel,",
        "the remake shows its end.",
    ], calc_frame_lines())


# The remake's arithmetic, as a specification in exact arithmetic (fractions) that the C++ decimal
# code is checked against.  The originals' own sums are not a reference: they truncated (2 / 3 came
# out as 0.6666666), failed on some negative results (0 - 0.5 showed E), took 5 + 3 % as 5.03 and
# 50 % as 0, and 5 M+ kept 0.

CALC_START, CALC_ENTERING, CALC_AFTER_OPERATOR, CALC_AFTER_RESULT, CALC_AFTER_MEMORY = range(5)


def pow10(n):
    """10^n as an exact fraction (n may be negative)."""
    return Fraction(10) ** n


def leading_power(a):
    """Power of ten of the leading digit of a positive fraction."""
    top = 0
    while a >= 10 ** (top + 1):
        top += 1
    while a < 10 ** top:
        top -= 1
    return top


def floor_half_up(x):
    """x rounded half up to an integer (x >= 0)."""
    whole = x.numerator // x.denominator
    return whole + 1 if (x - whole) * 2 >= 1 else whole


def round_significant(v, digits):
    """v rounded half up to `digits` significant digits."""
    if v == 0:
        return Fraction(0)
    sign, a = (-1, -v) if v < 0 else (1, v)
    places = digits - 1 - leading_power(a)
    return Fraction(sign * floor_half_up(a * pow10(places)), pow10(places))


def calc_text(v, width):
    """The value in at most `width` characters, rounded half up to what fits (the leading "0." of a
    number below one takes two of them); None when it does not fit."""
    if v == 0:
        return "0"
    budget = width - (1 if v < 0 else 0)
    a = -v if v < 0 else v
    top = leading_power(a)
    if top + 1 > budget:
        return None
    places = max(0, budget - 2 - (top if top > 0 else 0))
    scaled = floor_half_up(a * 10 ** places)                 # the value in units of 10^-places
    if scaled == 0:
        return "0"
    digits = str(scaled)
    if len(digits) - places > budget:                        # rounding carried into a digit too many
        return None
    if places:
        if len(digits) <= places:
            digits = "0" * (places - len(digits) + 1) + digits
        text = (digits[:-places] + "." + digits[-places:]).rstrip("0").rstrip(".")
    else:
        text = digits
    return ("-" if v < 0 else "") + text


class RefCalc:
    """The remake's key semantics over exact fractions: the same rules calculator::Calc implements."""

    def __init__(self, width):
        self.width = width
        self.memory = Fraction(0)
        self.mark_m = False
        self.all_clear()

    def all_clear(self):                      # the memory and its mark stay (MC alone empties it)
        self.expr = self.result = self.operand = Fraction(0)
        self.entry, self.display, self.line_b, self.line_c = "0", "0", "", ""
        self.operand_text = ""
        self.op = None
        self.operand_start = 0
        self.pending = self.point = self.error = self.mark_e = False
        self.mode = CALC_START

    def value(self):
        return Fraction(self.entry)

    def fresh_line(self):
        self.line_c, self.expr = "", Fraction(0)
        self.op = None
        self.operand_start = 0
        self.pending = False

    def start_number(self):
        """After a result: a fresh line.  After a memory key with an operator waiting the new number
        takes the old right operand's place on the tape (5 + 3 M+ 4 = is 9); otherwise a fresh line too."""
        if self.mode == CALC_AFTER_MEMORY and self.pending:
            self.line_c = self.line_c[:self.operand_start]
        else:
            self.fresh_line()
        self.entry, self.point = "0", False

    def rotate(self):
        self.line_b, self.line_c = self.line_c, ""

    def fail(self):
        self.error = self.mark_e = True
        self.display, self.entry = "E", "0"
        self.point = False
        self.mode = CALC_AFTER_RESULT

    def apply(self, a, b, op):
        if op == "+":
            r = a + b
        elif op == "-":
            r = a - b
        elif op == "*":
            r = a * b
        elif b == 0:
            return None
        else:
            r = a / b
        return round_significant(r, CALC_PRECISION)

    def show(self, value):
        self.result = value
        text = calc_text(value, self.width)
        if text is None:
            self.fail()
            return False
        self.display = text
        return True

    def press(self, key):
        if key in ("AC", "C"):                 # after an error C clears everything, as AC does
            if key == "AC" or self.error:
                self.all_clear()
            else:
                self.clear()
            return
        if self.error:
            return
        if key.isdigit():
            if self.mode in (CALC_AFTER_RESULT, CALC_AFTER_MEMORY):
                self.start_number()
            if self.entry == "0":
                self.entry = key
            elif len(self.entry) < self.width:
                self.entry += key
            else:
                return
            self.line_c += key
            self.display = self.entry
            self.mode = CALC_ENTERING
        elif key == ".":
            if self.mode in (CALC_AFTER_RESULT, CALC_AFTER_MEMORY):
                self.start_number()
            if self.point or len(self.entry) >= self.width:     # an entry that fills the display has no room for a point
                return
            if self.entry == "0" and (not self.line_c or not self.line_c[-1].isdigit()):
                self.line_c += "0"
            self.entry += "."
            self.line_c += "."
            self.point = True
            self.display = self.entry
            self.mode = CALC_ENTERING
        elif key in "+-*/":
            if self.mode == CALC_AFTER_OPERATOR:
                self.line_c = self.line_c[:-1] + key         # the operator just typed gives way: 5 + * is 5 *
            else:
                if self.mode == CALC_AFTER_RESULT:
                    self.expr = self.result                   # the result is the left operand, and opens the line
                    self.line_c = self.display
                elif self.pending and self.mode in (CALC_ENTERING, CALC_AFTER_MEMORY):
                    r = self.apply(self.expr, self.value(), self.op)     # the operation waiting is carried out first
                    text = calc_text(r, self.width) if r is not None else None
                    if text is None:
                        self.line_c += key
                        self.fail()
                        return
                    self.expr, self.display = r, text        # the display shows the running result: 2 + 3 * -> 5
                elif self.mode in (CALC_ENTERING, CALC_AFTER_MEMORY):
                    self.expr = self.value()
                else:                                        # start: the entry is "0"
                    self.expr = Fraction(0)
                    self.line_c = self.display
                self.line_c += key
            self.op, self.pending, self.point, self.entry = key, True, False, "0"
            self.operand_start = len(self.line_c)
            self.mode = CALC_AFTER_OPERATOR
        elif key == "=":
            if self.mode == CALC_AFTER_RESULT:               # '=' again: the last operation, once more
                if not self.pending:
                    return
                a, b, b_text = self.result, self.operand, self.operand_text
                self.line_c = self.display + self.op + b_text   # the sum that is done: 5 + 3 = 8, = -> 8 + 3 =
            elif self.mode == CALC_AFTER_OPERATOR and self.pending:     # 5 + = -> 5 + 5
                a = b = self.expr
                b_text = self.display
            elif self.mode in (CALC_ENTERING, CALC_AFTER_MEMORY) and self.pending:
                a, b, b_text = self.expr, self.value(), self.display
            else:
                return                                       # nothing to work out
            self.line_c += "="
            self.operand, self.operand_text = b, b_text
            self.rotate()
            r = self.apply(a, b, self.op)
            if r is None:
                self.fail()
                return
            self.show(r)
            self.point = False
            self.mode = CALC_AFTER_RESULT
        elif key == "%":
            if self.mode not in (CALC_ENTERING, CALC_AFTER_MEMORY):
                return
            v = self.value()
            if self.pending and self.op in "+-":             # 200 + 10 % -> 200 + 20
                v = round_significant(self.expr * v, CALC_PRECISION)
            v = round_significant(v / 100, CALC_PRECISION)
            text = calc_text(v, self.width)
            if text is None:                                 # a percentage the display could not show
                self.fail()
                return
            self.line_c += "%"
            self.rotate()
            r = self.apply(self.expr, v, self.op) if self.pending else v
            if r is None:
                self.fail()
                return
            self.operand, self.operand_text = v, text
            self.show(r)
            self.point = False
            self.mode = CALC_AFTER_RESULT
        elif key in ("M+", "M-"):
            # the value shown - with an operator waiting, what the line comes to so far (5 + 3 M+ keeps 8)
            if self.mode in (CALC_ENTERING, CALC_AFTER_MEMORY):
                if self.pending:
                    v = self.apply(self.expr, self.value(), self.op)
                    if v is None:
                        self.fail()
                        return
                else:
                    v = self.value()
            elif self.mode == CALC_AFTER_OPERATOR:
                v = self.expr
            elif self.mode == CALC_AFTER_RESULT:
                v = self.result
            else:
                v = Fraction(0)
            kept = round_significant(self.memory - v if key == "M-" else self.memory + v, CALC_PRECISION)
            if calc_text(kept, self.width) is None:          # more than the display could ever recall: not kept
                self.fail()
                return
            self.memory, self.mark_m = kept, kept != 0
            if self.mode == CALC_ENTERING:                   # the number is finished: a digit starts another
                self.mode = CALC_AFTER_MEMORY
        elif key == "MR":
            text = calc_text(self.memory, self.width)
            if text is None:
                self.fail()
                return
            if self.mode == CALC_AFTER_OPERATOR:
                pass                                         # the memory is the operator's right operand: 7 + MR -> 7 + 5
            elif self.mode in (CALC_ENTERING, CALC_AFTER_MEMORY) and self.pending:
                self.line_c = self.line_c[:self.operand_start]     # it takes the right operand's place: 7 + 3 MR -> 7 + 5
            else:
                self.fresh_line()                            # it opens a line of its own
            self.line_c += text
            self.operand_start = len(self.line_c) - len(text)
            self.entry = self.display = text
            self.point = "." in text
            self.mode = CALC_AFTER_MEMORY
        elif key == "MC":
            self.memory, self.mark_m = Fraction(0), False
            if self.mode == CALC_ENTERING:                   # as M+: the number is finished
                self.mode = CALC_AFTER_MEMORY
        else:
            raise AssertionError("no such key: %r" % key)

    def clear(self):
        """C drops the expression - the line being typed is closed, it moves up as one ended by '='
        does - and leaves the memory alone."""
        if self.line_c:
            self.rotate()
        self.entry = self.display = "0"
        self.point = False
        self.op, self.operand_start, self.pending = None, 0, False
        self.mode = CALC_START

    def state(self):
        return (self.display, self.line_b, self.line_c, int(self.mark_m), int(self.mark_e))


# Sequences that reach every rule, comma separated (the form the vectors use).
CALC_CURATED = [
    # the memory keys, in every mode
    "5,M+", "5,M+,M+", "5,M-,3,M-", "5,+,3,M+", "5,+,M+", "5,=,M+", "5,M+,MR", "5,M+,MC,MR", "5,+,3,M-,MR", "5,MR,=",
    "5,+,MR,=", "MR,5,+,=", "5,M+,*,3,=", "5,M+,3,=", "5,M+,3,M+", "5,MR,M+", "5,M+,M+,MR,=", "5,+,MR,*,2,=", "5,+,3,=,M+,=",
    "5,+,3,M+,=", "123456789,M+,999999999,MR", "5,M+,C,C", "5,M+,AC,MR",
    # '=' again repeats
    "5,+,3,=,=", "5,+,3,=,=,=", "9,*,9,=,=", "7,/,2,=,=", "2,+,3,=,*,4,=,=", "1,/,3,=,=", "5,+,3,=,M+,=", "200,-,10,%,=,=",
    # division, rounded
    "1,/,3,=", "2,/,3,=", "10,/,4,=", "7,/,2,=", "8,/,2,=", "100,/,7,=", "1,/,7,=", "123456789,/,999999999,=", "0.1,/,3,=",
    "22,/,7,=",
    # errors
    "1,/,0,=", "1,/,0,=,5,+,3,=", "1,/,0,=,C,5,+,3,=", "1,/,0,=,AC", "5,/,0,=", "5,/,0,+,C,3,=", "0,/,0,=", "5,/,0,=,M+",
    "1,/,0,=,MR", "5,/,0,M+", "999999999,+,1,=", "999999999,*,2,=", "123456789,*,9,=", "999999999.5,=", "999999999.4,=",
    "9999999999", "5,+,999999999,=", "99999999.95,=", "99999999.9,=", "999999999,M+,M+,M+,MR",
    # negative results
    "0,-,5,=", "3,-,5,=", "1,-,2.5,=", "0.1,-,0.5,=", "5,-,10,=", "1,-,1000,=", "0,-,999999999,=", "0,-,123456789,=",
    "0,-,0.0000001,=", "5,-,5,=", "1,-,2,=,=",
    # percentages
    "50,%", "5,+,3,%", "200,-,10,%", "200,*,10,%", "200,/,10,%", "6,%,=", "5,+,3,%,+,4,=", "5,+,3,%,C,4,=", "=,%", "5,+,%",
    "5,+,3,MC,%", "0.5,%", "12345678,%", "123456789,%", "5,+,3,%,M+",
    # operators and the clear keys
    "5,+,=", "5,+,-,=", "5,+,*,=", "5,/,=", "5,=,=", "=,5", "+,5,=", "AC,5,=", "5,C,+,3,=", "5,+,3,C,4,=", "5,+,3,C,=,4,=",
    "5,+,3,AC,7,=", "5,+,3,=,C,4,+,1,=", "5,+,3,=,+,4,=", "5,+,3,=,*,4,=", "5,+,3,=,/,2,=", "5,+,3,=,M+,MC", "5,C,C",
    "5,C,.,5,=", "5,+,3,C,.,5,=", "5,+,C,=", "5,+,C,5,=", "C", "AC", "=", "%", "M-", "5,MC", "5,C", "MR", "MC", "5,MC,C",
    "5,+,MC,=", "5,+,3,M+,MC", "5,+,3,MC,M+",
    # the point and the entry's length
    ".,5,+,1,=", ".", ".,.,5", "5,.,.", "0,0,0,5", "1,2,3,4,5,6,7,8,9,0,1,2,3,=", "12345678.,9,=",
    "0.,1,2,3,4,5,6,7,8,9,=", "0.,0,0,0,0,0,0,1,2,3,=", "5,.,5,.,5", "1234567.,8,9,=", "0.,0,0,0,0,0,0,0,5,=",
    "99999999.", ".,9,9,9,9,9,9,9,9,9", "0.,9,9,9,9,9,9,9,9,9", "1234.,5,6,7,8,*,1,0,0,0,=",
    # small and long chains
    "1,0,0,0,0,0,0,0,0,/,3,=", "1,/,3,0,0,0,0,0,0,0,0,=", "0.,0,0,0,0,0,0,1,*,0.,0,0,0,0,0,0,1,=", "0.1,+,0.2,=",
    "0.1,+,0.2,=,+,0.3,=", "1,/,3,*,3,=", "2,/,3,*,3,=", "1,/,7,*,7,=", "9999999,+,9999999,-,9999999,=",
    "123456789,-,123456788,=", "0.00000001,+,0.00000001,=",
    # the running result on the display, an operator giving way, the memory keys on the tape, C
    "12,+,34,*,56,/,7,=", "1,/,3,*,3,=", "5,+,*,3,=", "5,+,/,3,=", "5,+,3,M+,4,=", "5,+,3,M+,.,5,=", "7,+,3,MR,=",
    "7,+,MR,=", "5,+,3,MR,4,=", "5,M+,MR,+,3,=", "5,+,3,=,MR,=", "5,+,3,=,MR,+,1,=", "5,+,3,=,M+,=", "5,+,3,=,MC,=",
    "5,+,3,MC,=", "5,+,MC,=", "5,+,3,=,C", "5,+,3,=,C,4,+,1,=", "C,+,5,=", "5,+,3,M+,C,MR", "0.1,+,0.2,M+,M+,MR",
    "999999999,M+,999999999,C,MR", "5,+,3,%,MC,=", "5,+,3,M+,MR,=", "MR,MR", "5,MR,MR", "5,+,MR,MR,=", "5,M+,3,M+,4,=",
]

CALC_NAMED = ("AC", "M+", "M-", "MR", "MC")


def calc_expand(seq):
    """A sequence's comma separated tokens as single keys: '200,-,10,%,M+' -> 2 0 0 - 1 0 % M+."""
    out = []
    for token in seq.split(","):
        out.extend([token] if token in CALC_NAMED else list(token))
    return out


def calc_key_lines():
    """-> lines 'S w keys display line_b line_c m e': the state after every key of every sequence, for
    the curated sequences and a seeded mass of random ones, at both display widths."""
    rng = random.Random(20261209)
    alphabet = [str(d) for d in range(10)] * 5 + ["+", "-", "*", "/"] + ["="] * 2 + ["AC", "C", "M+", "M-", "MR", "MC", ".", "%"]
    sequences = list(CALC_CURATED)
    for _ in range(700):
        sequences.append(",".join(rng.choice(alphabet) for _ in range(rng.randrange(1, 13))))
    lines = []
    for width in (9, 5):
        for seq in sequences:
            keys = calc_expand(seq)
            assert keys and all(len(k) == 1 or k in CALC_NAMED for k in keys), seq
            calc = RefCalc(width)
            for n, key in enumerate(keys):
                calc.press(key)
                display, b, c, m, e = calc.state()
                lines.append("S %d %s %s %s %s %d %d" % (width, ",".join(keys[:n + 1]), display, b or "_", c or "_", m, e))
    return lines


def calc_text_lines():
    """-> lines 'F w mantissa exponent text': random values, ties, and the edges of what fits."""
    rng = random.Random(4096)
    lines = []
    for width in (9, 5):
        cases = []
        for _ in range(900):
            digits = rng.randrange(1, 19)
            mantissa = rng.randrange(10 ** (digits - 1), 10 ** digits) if rng.random() < 0.9 else 0
            cases.append((mantissa, rng.randrange(-30, 16)))
        for m in (1, 5, 9, 10, 49, 50, 51, 95, 99, 100, 499, 500, 501, 950, 999, 1000, 999999, 1000000, 9999994, 9999995,
                  9999996, 49999999, 50000000, 99999999, 100000000, 999999994, 999999995, 999999999, 1000000000):
            for e in range(-20, 13):
                cases.append((m, e))
                cases.append((-m, e))
        for mantissa, exponent in cases:
            text = calc_text(Fraction(mantissa) * pow10(exponent), width)
            lines.append("F %d %d %d %s" % (width, mantissa, exponent, "E" if text is None else text))
    return lines


def write_calculator_keys():
    write("calculator_keys.txt", [
        "Golden vectors of the remake's arithmetic (src/accessories/calculator_model.cpp) against its",
        "specification in exact fractions (RefCalc in tools/golden_vectors.py).  The ORIGINAL calculators",
        "are no reference here: they truncated every quotient (2 / 3 = 0.6666666), showed E for some",
        "negative results (0 - 0.5), took 5 + 3 % as 5.03 and 50 % as 0, and 5 M+ kept 0.",
        "S w keys display line_b line_c m e   after the keys (comma separated) at display width w: what the",
        "    display and the two tape lines show (_ = empty) and whether the M and E marks are lit; the lines",
        "    of one sequence follow each other, each one key longer",
        "F w mantissa exponent text           mantissa * 10^exponent in at most w characters (E = it does not fit)",
        "Between operations sixteen significant digits are kept; results are rounded half up to what fits.",
        "Keys: 0-9 . + - * / = AC C M+ M- MR MC.  An operator carries out the operation waiting before it",
        "and the display shows that running result; a second operator replaces the first; '=' again",
        "repeats the last operation (the tape then shows the sum that is done: 5 + 3 = 8, = -> 8 + 3 =);",
        "M+ / M- keep the value shown (with an operator waiting, what the line comes to) and change",
        "nothing else; MR types the memory as the right operand; C drops the expression, AC the tape too,",
        "both leaving the memory to MC.",
    ], calc_key_lines() + calc_text_lines())


# ---------------------------------------------------------------- photo stands

from emu import PhotoStandOracle, _s32

# (w, h) of the pictures whose paint plan is recorded: from a single pixel to far beyond the frame
PHOTO_PICTURES = ((1, 1), (37, 23), (100, 100), (333, 111), (433, 333), (434, 334), (435, 334), (434, 335), (500, 400),
                  (501, 401), (600, 50), (801, 601), (2000, 1500))
SRCCOPY = 0xCC0020


def photo_fields(b):
    """One recorded blit as the tuple the vectors carry (x, y, sx, sy signed: a picture larger than the
    canvas starts off it)."""
    return (_s32(b.x), _s32(b.y), b.w, b.h, b.bmp, _s32(b.sx), _s32(b.sy), b.rop)


def photo_blit_text(plan):
    return " ".join("%d,%d,%d,%d,%d,%d,%d,%x" % b for b in plan)


def photo_checks():
    """What the originals do about their menu, tray icon, EXIT plate and picture files - asserted, one
    stand after another, as the remake follows it."""
    for v in (1, 2):
        o = PhotoStandOracle(v)
        o.frame(2)
        menu = o.menu()
        assert [name for name, _ in menu] == ["CheckMenuRadioItem", "TrackPopupMenu"]
        assert menu[0][1][1:] == [40002, 40004, 40004, 8]                 # the entry of the style shown is the radio's
        popup = menu[1][1]
        assert popup[1] == 0 and popup[2:4] == [300, 200] and popup[5] == o.hwnd   # no flags, at the cursor, for the window
        assert [name for name, _ in o.tray(0x201)] == ["SetForegroundWindow"]            # a click: the window is raised
        assert [name for name, _ in o.tray(0x204)] == ["SetForegroundWindow", "CheckMenuRadioItem",
                                                        "TrackPopupMenu"]
        assert [name for name, _ in o.plate_click()] == ["DestroyWindow"]               # a click on the plate closes it
        picked = o.pick("P", (300, 200))                                     # a bitmap: kept and shown
        assert (picked["file"], picked["picture"], picked["size"], picked["repaint"]) == ("P", True, (300, 200), True)
        dialog = next(a for name, a in o.events if name == "GetOpenFileNameA")
        assert dialog == {"filter": ["ビットマップ ファイル (*.bmp)", "*.bmp"], "defext": "bmp", "flags": 0x1004,
                          "size": 0x104}
        cancelled = o.pick()                                                 # cancelled: nothing changes
        assert (cancelled["file"], cancelled["picture"], cancelled["repaint"]) == ("P", True, False)
        assert "LoadImageA" not in [name for name, _ in o.events]
        broken = o.pick("B", None)                                           # one it cannot load: kept, and the frame white
        assert (broken["file"], broken["picture"], broken["repaint"]) == ("B", False, True)
        assert [a for name, a in o.events if name == "LoadImageA"] == [["B", None]]
        saved = [a[1:] for name, a in o.destroy() if name == "WritePrivateProfileStringA"]
        assert saved == [["x", "0"], ["y", "0"], ["type", "2"], ["file", "B"], ["desktopx", "1920"], ["desktopy", "1080"]]


def photo_lines():
    """-> lines: layout, EXIT plate, paint plans and hit test of the ORIGINAL photo stands."""
    lines = []
    for v in (1, 2):
        first = len(lines)
        o = PhotoStandOracle(v)
        w, h = o.size()
        assert (w, h) == o.SIZE[v]
        table = o.table()
        plate = o.plate()
        assert plate["id"] == 100 and plate["rect"] == tuple(table[0][:4])     # it opens in the first style
        pitch = o.paint(1)[0].sx                     # the upright strips of the second style: one pitch along
        paints = 2
        for style in range(3):
            x, y, pw, ph, row = table[style]
            other = PhotoStandOracle(v)
            moved = other.frame(style or 1)          # the menu entry of another style moves the plate ...
            assert moved["type"] == (style or 1) and moved["move"] == tuple(table[style or 1][:4]) and moved["repaint"]
            if style == 0:
                moved = other.frame(0)
                assert moved["type"] == 0 and moved["move"] == (x, y, pw, ph) and moved["repaint"]
            again = other.frame(other.e.u32(other.G_TYPE))     # ... the entry of the style shown does nothing
            assert again["move"] is None and not again["repaint"]
            assert len(o.draw_item(style, False)) == len(o.draw_item(style, True)) == 1
            faces = [photo_fields(o.draw_item(style, selected)[0]) for selected in (False, True)]
            assert faces[0] == (0, 0, pw, ph, o.PLATE, 0, row, SRCCOPY), (v, style, faces[0])
            assert faces[1] == (0, 0, pw, ph, o.PLATE, pw + 1, row, SRCCOPY), (v, style, faces[1])   # a column right
            lines.append("R %d %d %d %d %d %d" % (v, style, x, y, pw, ph))
            for selected in (0, 1):
                lines.append("D %d %d %d %s" % (v, style, selected, photo_blit_text([faces[selected]])))
            plans = [(None, o.paint(style))] + [(p, o.paint(style, p)) for p in PHOTO_PICTURES]
            paints += len(plans)
            for picture, plan in plans:
                head = photo_fields(plan[-1])
                assert head == (0, 0, w, h, None, 0, 0, SRCCOPY)             # the back buffer goes to the window
                rest = [photo_fields(b) for b in plan[:-1]]
                picture_blit = None
                if picture is not None:
                    picture_blit, rest = rest[0], rest[1:]
                    dx, dy = w - picture[0], h - picture[1]
                    # centred at its own size; a half that does not split is truncated towards zero, as C divides
                    at = (dx // 2 + (dx < 0 and dx % 2), dy // 2 + (dy < 0 and dy % 2))
                    assert picture_blit == at + picture + (o.PICTURE, 0, 0, SRCCOPY), (v, style, picture, picture_blit)
                left, right, top, bottom = rest
                strip = left[2]
                assert left == (0, 0, strip, h, 102, pitch * style, 0, SRCCOPY), (v, style, left)
                assert right == (w - strip, 0, strip, h, 102, pitch * style + strip, 0, SRCCOPY), (v, style, right)
                assert top == (strip, 0, w, strip, 103, 0, pitch * style, SRCCOPY), (v, style, top)
                assert bottom == (strip, h - strip, w, strip, 103, 0, pitch * style + strip, SRCCOPY), (v, style, bottom)
                head_text = "P %d %d " % (v, style) if picture is None else "Q %d %d %d %d " % ((v, style) + picture)
                lines.append(head_text + photo_blit_text(([picture_blit] if picture_blit else []) + rest))
        # The across strips are blitted the window's full width from a narrower bitmap: GDI copies what the
        # bitmap holds and leaves the rest alone (tests/gdi_oob.py), so the upright strips stay whole under them.
        assert sorted((b.x, b.y, b.w, b.h, b.bmp) for b in o.gdi.out_of_bounds) == sorted(
            [(strip, 0, w, strip, 103), (strip, h - strip, w, strip, 103)] * paints)
        lines.insert(first, "T %d %d %d %d %d" % (v, w, h, strip, pitch))
        inside = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (strip, strip), (w - strip - 1, h - strip - 1), (1, h - 2)]
        outside = [(-1, 0), (0, -1), (w, 0), (0, h), (w + 50, h + 50)]
        assert all(not (table[0][0] <= x < table[0][0] + table[0][2] and table[0][1] <= y < table[0][1] + table[0][3])
                   for x, y in inside)
        assert [o.hit_test(x, y) for x, y in inside] == [2] * len(inside)      # dragged by everywhere: the plate ...
        assert [o.hit_test(x, y) for x, y in outside] == [-1] * len(outside)   # ... was a child window
        lines += ["H %d %d %d %d" % (v, x, y, r) for (x, y), r in zip(inside, [2] * len(inside))]
        lines += ["H %d %d %d %d" % (v, x, y, r) for (x, y), r in zip(outside, [-1] * len(outside))]
    photo_checks()
    return lines


def write_photostand():
    write("photostand_frames.txt", [
        "Golden vectors of the original PHOTOSTAND<n>.EXE, recorded through tools/emu.py (its window procedure",
        "interpreted by Unicorn over a handle-level GDI model).",
        "T v w h strip pitch       the window; its frame is four strips `strip` wide, and style i (0..2) reads its",
        "                          upright strips (102) at x = pitch*i and pitch*i + strip, its across strips (103) at",
        "                          y = pitch*i and pitch*i + strip",
        "R v i x y w h             the EXIT plate (an owner-drawn BUTTON, id 100) in frame style i",
        "D v i s blit              its look, s 0 = shown / 1 = pressed (one column to the right), relative to the",
        "                          plate's own window",
        "P v i blits               WM_PAINT for style i with no picture: left, right, top and bottom strips",
        "Q v i pw ph blits         WM_PAINT for style i with a picture of pw x ph (bmp 1000), centred at its own",
        "                          size - a half that does not split is truncated towards zero, a larger picture",
        "                          is cropped by the frame.  Without the final blit of the back buffer to the window.",
        "H v x y r                 hit test: 2 = dragged by (HTCAPTION; the plate was a child window), -1 = outside",
        "The across strips are blitted the window's full width from a narrower bitmap: GDI copies what the bitmap",
        "holds and leaves the rest alone (tests/gdi_oob.py), so the upright strips stay whole under them.",
        "Recorded and asserted with every recording (the remake follows): a right click - WM_NCRBUTTONDOWN, as the",
        "face answers HTCAPTION - and the tray icon's right click open the menu, CheckMenuRadioItem(40002, 40004,",
        "40002 + style, MF_BYCOMMAND) then TrackPopupMenu(sub-menu 0, at the cursor); a click on the tray icon only",
        "raises the window; a click on the plate closes the window; the entry of the style shown does nothing.",
        "The menu's 'choose a picture' entry asks for *.bmp (default extension bmp, OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST),",
        "keeps the path even when the file cannot be loaded (the frame is then white) and changes nothing when cancelled.",
        "On exit the ini section photostand<n> gets x, y, type, file, desktopx, desktopy; a new stand opens centred on the",
        "screen, first style, no picture (nothing was shipped to show).",
    ], photo_lines())


# ---------------------------------------------------------------- mascot

from emu import MascotOracle
import bmp_colors

# The flight's globals as a tick line of mascot_ticks.txt carries them after "="
MASCOT_GLOBALS = ("x", "y", "dir", "bank", "angle", "state", "count", "patience", "mode", "side", "tx", "ty", "dx", "dy",
                  "case")

def mascot_frame_table(kind):
    """What WM_CREATE loads by slot (direction + 8 * bank): three banks of seven frames, each closed by one
    single frame (124, 126, 123 for the Super Sylph; 151, 152, 148 for Mave)."""
    base, singles = (101, (124, 126, 123)) if kind == 0 else (127, (151, 152, 148))
    return [frame for bank in range(3) for frame in [base + 7 * bank + i for i in range(7)] + [singles[bank]]]


MASCOT_FRAMES = {kind: mascot_frame_table(kind) for kind in (0, 1)}

MASCOT_SECTORS = [(1, 1), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (5, 1), (5, 2), (4, 2), (3, 2), (2, 2), (1, 2)]

MASCOT_TICK_CODE = (0x401000, 0x401E60)        # the timer procedure and its helpers; the region builder follows


def mascot_mascot(kind, action, seed, screen, regions=False, folder=None):
    """A mascot as the original starts one: [mascot] type = kind, action = action, on a screen of `screen`,
    srand(time()) with time() answering `seed`; in the working directory `folder`."""
    ini = {("mascot", "type"): kind, ("mascot", "action"): action}
    return MascotOracle(ini=ini, screen=screen, seed=seed, regions=regions, **({"folder": folder} if folder else {}))


def mascot_tick_text(s, frame):
    """A tick's results: the flight's globals (the heading as the bits of its float), then what the tick
    did to its window and the frame it paints afterwards."""
    fields = ["%08x" % s["angle"] if name == "angle" else str(s[name]) for name in MASCOT_GLOBALS]
    return " ".join(fields + [str(s["moves"]), "-" if s["region"] is None else str(s["region"]), str(frame), "%08x" % s["rand"]])


def mascot_flight(name, kind, action, seed, screen, inputs, commands=None, folder=None):
    """One recorded flight: `inputs(o, rng, screen)` yields what each tick's desktop answers, as
    (text, cursor, foreground, tray) for MascotOracle.tick(); `commands` = {tick: [menu ids]} are the
    tray menu entries chosen before that tick; `folder` = its working directory.  -> (lines, the oracle)."""
    o = mascot_mascot(kind, action, seed, screen, folder=folder)
    if folder is not None:                        # its ini is yukikaze.ini in the working directory: what follows its
        asked = [a[3] for name, a in o.events if name == "GetPrivateProfileIntA"]   # last backslash is cut off first
        assert asked == [folder[:folder.rfind("\\") + 1] + "yukikaze.ini"] * 2, asked
    lines = ["C %s %d %d %d %d %d" % ((name, kind, action, seed) + screen)]
    for tick, (text, cursor, foreground, tray) in enumerate(inputs(o, random.Random(seed * 7919), screen)):
        frames = o.frames()
        for menu_id in (commands or {}).get(tick, ()):
            shape = o.command_shape(menu_id)
            frames = o.frames()                   # an airframe entry reloads every frame
            lines.append("K %d %s" % (menu_id, "-" if shape is None else shape))
        s = o.tick(cursor, foreground, tray)
        frame = o.paint()[0].bmp
        assert frame == frames[s["dir"] + 8 * s["bank"]], (name, tick, s, frame)   # it paints the slot it shows
        assert s["type"] == (o.e.u32(o.G_TYPE)), (name, tick)
        lines.append("%s = %s" % (text, mascot_tick_text(s, frame)))
    return lines, o


# ---- what the desktop answers: input generators (text, cursor, foreground, tray)
def mascot_mouse(point):
    while True:
        yield ("M %d %d" % point, point, False, False)


def mascot_walk(rng, base, step, screen):
    x, y = base
    while True:
        x = min(max(x + rng.randint(-step, step), -30), screen[0] + 30)
        y = min(max(y + rng.randint(-step, step), -30), screen[1] + 30)
        yield ("M %d %d" % (x, y), (x, y), False, False)


def mascot_jumps(rng, screen):
    """A cursor that stays put for 20..60 ticks, then jumps somewhere on the screen."""
    while True:
        point = (rng.randint(-10, screen[0] + 10), rng.randint(-10, screen[1] + 10))
        for _ in range(rng.randint(20, 60)):
            yield ("M %d %d" % point, point, False, False)


def mascot_hover(o, rng, _screen):
    """The cursor glued to the mascot, always within the 31 pixels that hold it still: it sits and jitters
    until it catches the cursor (about every hundred ticks), which then moves off it again."""
    offsets = ((0, 0), (5, 5), (-3, 7), (20, -10), (29, 0), (0, -30), (10, 10), (-20, 15))
    while True:
        s = o.state()
        dx, dy = rng.choice(offsets)
        point = (s["x"] + dx, s["y"] + dy)
        yield ("M %d %d" % point, point, False, False)


def mascot_edges(o, rng, screen):
    """The cursor at the screen's corners and edges, over its edge, where the mascot itself starts."""
    sw, sh = screen
    for point in ((0, 0), (sw - 1, 0), (0, sh - 1), (sw - 1, sh - 1), (sw, 0), (-5, -5), (sw + 5, sh + 5), (sw // 2, 0),
                  (0, sh // 2), (sw - 1, sh // 2), (119, 117), (sw - 119, sh - 117)):
        for _ in range(rng.randint(50, 90)):
            yield ("M %d %d" % point, point, False, False)


def mascot_windows(o, rng, screen):
    """The foreground window: one that moves about, none, the mascot's own, one whose frame hangs over the
    screen's top (a maximized window: top <= 0; one with its top edge exactly on the screen's), or lies
    below its bottom; the task bar: there (at the bottom, narrow, docked right), hidden above the screen
    (as wide as the screen, wider than it, docked right), or not found at all.  Never no window and no task
    bar in the same tick: with no rectangle to be had the original went for whatever its stack held from
    the message before, which is nothing to copy."""
    sw, sh = screen
    fg, taskbar = (100, 100, 900, 700), (0, sh - 40, sw, sh)
    while True:
        if rng.random() < 0.03:
            what = rng.choice(("window", "window", "window", "none", "self", "over", "top0", "under"))
            left, top = rng.randint(-200, sw - 150), rng.randint(1, sh - 120)
            fg = {"window": (left, top, left + rng.randint(200, 900), top + rng.randint(150, 700)), "none": None,
                  "self": "self", "over": (100, -8, 900, 700), "top0": (100, 0, 900, 700),
                  "under": (100, sh + 10, 900, sh + 600)}[what]
        if rng.random() < 0.02:
            taskbar = rng.choice(((0, sh - 40, sw, sh), (0, sh - 30, sw, sh), (0, -40, sw, 0), (sw - 300, -40, sw, 0),
                                  (-500, -40, 100, 0), (-500, -40, sw + 100, 0), None, (sw - 300, sh - 40, sw, sh),
                                  (0, 0, 40, sh)))
        if taskbar is None and not (fg == "self" or (isinstance(fg, tuple) and 0 < fg[1] <= sh)):
            # no rectangle to be had, otherwise: a window it can go for, then
            left, top = rng.randint(0, sw - 150), rng.randint(1, sh - 120)
            fg = (left, top, left + rng.randint(200, 900), top + rng.randint(150, 700))
        fg_text = "-" if fg is None else ("self" if fg == "self" else ",".join(str(v) for v in fg))
        tray_text = "-" if taskbar is None else ",".join(str(v) for v in taskbar)
        yield ("W %s %s" % (fg_text, tray_text), None, fg, taskbar)


def mascot_modes(o, rng, screen):
    """The flight that changes pattern by the menu: windows until the entry "mouse" (before tick 500), then
    a cursor that wanders - the cursor is told every tick, as the real one always could be - and windows
    again from the entry "window" (before tick 1200) on."""
    windows = mascot_windows(o, rng, screen)
    x, y = 900, 500
    for tick in itertools.count():
        if 500 <= tick < 1200:
            x = min(max(x + rng.randint(-8, 8), 0), screen[0] - 1)
            y = min(max(y + rng.randint(-8, 8), 0), screen[1] - 1)
            yield ("M %d %d" % (x, y), (x, y), False, False)
        else:
            yield next(windows)


def mascot_perches(o, rng, screen):
    """The foreground window stays where it is for 150..300 ticks at a time - long enough for the mascot to
    reach its corner and catch it; the task bar is at the bottom throughout."""
    sw, sh = screen
    taskbar = (0, sh - 40, sw, sh)
    tray_text = "%d,%d,%d,%d" % taskbar
    while True:
        left, top = rng.randint(1, sw - 200), rng.randint(1, sh - 150)
        fg = (left, top, left + rng.randint(200, 800), top + rng.randint(150, 600))
        fg_text = ",".join(str(v) for v in fg)
        for _ in range(rng.randint(150, 300)):
            yield ("W %s %s" % (fg_text, tray_text), None, fg, taskbar)


def take(count, items):
    return itertools.islice(items, count)


# name, airframe, action, seed, screen, ticks, inputs, menu entries before a tick, working directory
MASCOT_FLIGHTS = (
    ("still", 0, 0, 1, (1920, 1080), 1500, lambda o, rng, screen: mascot_mouse((300, 700)), None, None),
    ("drift", 0, 0, 2, (1920, 1080), 1500, lambda o, rng, screen: mascot_walk(rng, (600, 400), 3, screen), None, None),
    ("jumps", 0, 0, 3, (1920, 1080), 1800, lambda o, rng, screen: mascot_jumps(rng, screen), None, None),
    ("airframes", 1, 0, 5, (1920, 1080), 1500, lambda o, rng, screen: mascot_mouse((1700, 900)),
     {300: [40007], 600: [40006], 900: [40006], 1200: [40007]}, None),     # Mave; already Mave; Sylph; already Sylph; Mave
    ("windows", 0, 1, 6, (1920, 1080), 2400, lambda o, rng, screen: mascot_windows(o, rng, screen), None, None),
    ("small_screen", 1, 0, 7, (1024, 600), 1200, lambda o, rng, screen: mascot_mouse((500, 300)), None, "C:\\GAME"),
    ("modes", 0, 1, 8, (2560, 1440), 1800, lambda o, rng, screen: mascot_modes(o, rng, screen),
     {500: [40002], 1200: [40003], 1500: [40005]}, None),                      # mouse; window again; no such entry
    ("edges", 1, 0, 9, (1280, 720), 1000, lambda o, rng, screen: mascot_edges(o, rng, screen), None, None),
    ("perches", 1, 1, 10, (1920, 1080), 2200, lambda o, rng, screen: mascot_perches(o, rng, screen), None, None),
    # a screen too small for anywhere to be 251 pixels from anywhere: every one of its ten tries is used up
    ("tiny", 0, 0, 12, (320, 240), 600, lambda o, rng, screen: mascot_mouse((50, 60)), None, None),
)

MASCOT_HOVER_TICKS = 2500
MASCOT_CATCH_EXITS = (0x4012CA, 0x4012FC, 0x401333)   # at a catch: off to the left, off to the right, a random point


def mascot_hover_flight():
    """The "hover" flight - the cursor glued to the mascot, a catch about every hundred ticks - with its
    seed chosen so that all three exits a catch can take occur; -> (name, seed, (lines, the oracle))."""
    for seed in itertools.count(4):
        flight, o = mascot_flight("hover", 0, 0, seed, (1920, 1080),
                                  lambda o, rng, screen: take(MASCOT_HOVER_TICKS, mascot_hover(o, rng, screen)))
        if all(any(begin <= va < begin + size for begin, size in o.executed) for va in MASCOT_CATCH_EXITS):
            return "hover", seed, (flight, o)
        assert seed < 1000, "no seed brings all three exits of a catch about"

MASCOT_LONG_HAUL = (7680, 4320)            # the long-haul flight's screen: three times 2560 wide
MASCOT_LONG_HAUL_TICKS = 900


def mascot_corner(_o, _rng, screen):
    """No foreground window, and a task bar hidden above the screen and wider than it: the prey is the
    screen's bottom-left corner, for good."""
    sw, _sh = screen
    while True:
        yield ("W - %d,%d,%d,%d" % (-500, -40, sw + 100, 0), None, None, (-500, -40, sw + 100, 0))


def mascot_long_haul_flight():
    """The "long_haul" flight, over a screen three times 2560 pixels wide (a row of three monitors), where
    the original runs out of patience - 150 ticks - on its way to the far end of it - with its seed chosen
    so that this happens; -> (name, seed, (lines, the oracle))."""
    for seed in itertools.count(11):
        flight, o = mascot_flight("long_haul", 0, 1, seed, MASCOT_LONG_HAUL,
                                  lambda o, rng, screen: take(MASCOT_LONG_HAUL_TICKS, mascot_corner(o, rng, screen)))
        if any(int(line.split(" = ")[1].split()[7]) == 150 for line in flight if " = " in line):
            return "long_haul", seed, (flight, o)
        assert seed < 1000, "no seed makes the mascot run out of patience"


MASCOT_WITHIN, MASCOT_BESIDE, MASCOT_STEP = 0x401E20, 0x401CC0, 0x401900


def mascot_step_lines():
    """-> lines: the original's three helpers called directly, around their boundaries - its "within"
    test (N), its test of a turn (B) and its step towards a target (T) - where no recorded flight arrives
    by chance."""

    def f32(value):
        return struct.unpack("<f", struct.pack("<f", value))[0]

    e = mascot_mascot(0, 0, 1, (1920, 1080)).e
    lines = []

    def within(x0, y0, x1, y1, r):                  # (x0, y0, r, x1, y1, 1): the 1 is its "1 + r"
        return e.call(MASCOT_WITHIN, [x0, y0, r, x1, y1, 1]) & 0xFF

    cases = {(0, 0, dx, dy, r) for r in (0, 1, 2) for dx in range(-(r + 3), r + 4) for dy in range(-(r + 3), r + 4)}
    cases |= {(0, 0, dx, dy, 30) for dx in range(-33, 34) for dy in range(-33, 34)}
    for r in (150, 250):                            # rings of points at and just around the radius itself
        for tenth_degree in range(0, 3600, 5):
            for radius in (r - 1, r, r + 1, r + 2):
                angle = tenth_degree * math.pi / 1800
                cases.add((0, 0, int(round(radius * math.cos(angle))), int(round(radius * math.sin(angle))), r))
    cases |= {(-269, 500, 100, 500, 150), (-269, 500, -119, 500, 150), (-5, -5, 25, 24, 30), (-5, -5, 26, 25, 30),
              (65536, 0, 0, 0, 150), (65535, 0, 0, 0, 150), (65537, 0, 0, 0, 150), (65536, 1, 0, 0, 150),
              (2000000000, 2000000000, -2000000000, 0, 150), (-2000000000, 0, 2000000000, 0, 250)}
    for x0, y0, x1, y1, r in sorted(cases):
        lines.append("N %d %d %d %d %d = %d" % ((x0, y0, x1, y1, r) + (within(x0, y0, x1, y1, r),)))

    def beside(x, y):
        return e.call(MASCOT_BESIDE, [x, y]) & 0xFF

    points = {(x, y) for x in range(-130, 131) for y in (-1, 0, 1)}                 # about the axis its two halves meet on
    points |= {(x, y) for x in range(-125, 126, 5) for y in range(-125, 246, 5)}   # and all over both of them
    for y in range(-241, 245):                                                      # at and just around both circles
        offset = y - 120 if y >= 0 else y + 120
        for x in range(-122, 123):
            if abs(math.hypot(x, offset) - 120.0) <= 1.5:
                points.add((x, y))
    for x, y in sorted(points):
        lines.append("B %d %d = %d" % (x, y, beside(x, y)))

    pos, heading = e.malloc(8), e.malloc(8)

    def step(x, y, angle, kase, tx, ty):           # (POINT *, double * holding the float heading, kase, tx, ty)
        e.set_u32(pos, x)
        e.set_u32(pos + 4, y)
        e.wr(heading, struct.pack("<d", angle))
        k = e.call(MASCOT_STEP, [pos, heading, kase, tx, ty])
        bits = struct.unpack("<I", struct.pack("<f", struct.unpack("<d", e.rd(heading, 8))[0]))[0]
        return (_s32(e.u32(pos)), _s32(e.u32(pos + 4)), bits, k)

    angles = [f32(2 * math.pi * i / 12) for i in range(12)]
    turns = (0, 5, -5, 19, -19, 20, -20, 21, -21, 45, 90, 135, 180, -90)          # degrees off its nose
    ranges = (0, 19, 20, 21, 50, 119, 149, 150, 151, 400)                           # how far the target is
    plans = [(place, angle, kase, turn, reach) for place in ((1000, 500), (-100, 300)) for angle in angles
             for kase in (0, 1) for turn in turns for reach in ranges]
    plans += [(place, angle, kase, turn, reach) for place in ((1000, 500), (-100, 300)) for angle in angles[::3]
              for kase in (2, 3) for turn in (0, 20, 90, 180, -90) for reach in (20, 21, 150, 151, 400)]
    for (x, y), angle, kase, turn, reach in plans:     # with case 2 or 3 what it did last decides the turn alone
        bearing = angle + turn * math.pi / 180 + math.pi
        tx, ty = x + int(round(reach * math.cos(bearing))), y + int(round(reach * math.sin(bearing)))
        bits = struct.unpack("<I", struct.pack("<f", angle))[0]
        out = step(x, y, angle, kase, tx, ty)
        lines.append("T %d %d %08x %d %d %d = %d %d %08x %d" % ((x, y, bits, kase, tx, ty) + out))
    return lines


def mascot_listing():
    """The listing of MASCOT.EXE if one is at hand, else None: where the assets repository keeps it
    (disasm/MASCOT.asm - that repository is found as the build finds it), or under tools/disasm."""
    folders = [ROOT / "tools"] + ([export_assets.repository_folder()] if export_assets.repository_folder() else [])
    for folder in folders:
        listing = folder / "disasm" / "MASCOT.asm"
        if listing.is_file():
            return listing
    return None


def mascot_unreached(coverage, listing):
    """(unreached, total): the listing's instructions in the timer procedure and its helpers that no
    recorded flight ran, by address, and how many there are.  The listing is only read."""
    unreached, total = [], 0
    for line in listing.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^0x([0-9a-f]{8}): (\S+)", line)
        if not m or m.group(2) == "nop":              # alignment padding is no code
            continue
        va = int(m.group(1), 16)
        if not MASCOT_TICK_CODE[0] <= va < MASCOT_TICK_CODE[1]:
            continue
        total += 1
        if not any(begin <= va < begin + size for begin, size in coverage):
            unreached.append(va)
    return unreached, total


def mascot_checks():
    """What the original does about its start, its tray menu, the menu's entries and its exit - asserted,
    as the remake follows it."""
    o = mascot_mascot(0, 0, 1, (1920, 1080))
    created = o.creation()
    assert created[0] == ("CreateMutexA", [0, 1, "戦闘妖精雪風マスコット"]), created[0]
    assert o.classes == [{"name": "mascot", "wndproc": o.WNDPROC, "style": 3}]            # CS_HREDRAW | CS_VREDRAW
    window = next(a for name, a in created if name == "CreateWindowExA")
    assert window == ["mascot", 0x80, -0x60000000, 1920, 0, 119, 117], window     # TOOLWINDOW, POPUP | VISIBLE, at the right edge
    assert [name for name, _ in created[created.index(("CreateWindowExA", window)) + 1:]] == [
        "ShowWindow", "UpdateWindow", "Shell_NotifyIconA"]
    assert created[-1] == ("Shell_NotifyIconA", [0, o.windows[0]["hwnd"], 0, 7, o.WM_TRAY, "戦闘妖精雪風マスコット"])
    assert o.frames() == MASCOT_FRAMES[0] and o.sectors() == MASCOT_SECTORS
    assert (o.constant(0x40B200), o.constant(0x40B210), o.constant(0x40B228), o.constant(0x40B238)) == (3.0, 6.283185307179586,
                                                                                                     120.0, 150.0)
    assert (o.constant(0x40B240), o.constant(0x40B248), o.constant(0x40B250), o.constant(0x40B258)) == (
        0.3490658503988659, 20.0, 256.0, 3.141592653589793)
    for action in (0, 1):
        o.e.set_u32(o.G_ACTION, action)
        menu = o.tray_menu(at=(300, 200))
        assert [name for name, _ in menu] == ["SetForegroundWindow", "LoadMenuA", "CheckMenuRadioItem",
                                              "CheckMenuRadioItem", "GetSubMenu", "TrackPopupMenu"]
        assert menu[1][1][1] == 122                                             # the menu resource
        assert menu[2][1][1:] == [40002, 40003, 40002 + action, 8]              # MF_BYCOMMAND
        assert menu[3][1][1:] == [40006, 40007, 40006, 8]
        assert menu[5][1][2:4] == [300, 200] and menu[5][1][5] == o.hwnd        # at the cursor, for the window
        assert o.tray_menu(at=(300, 200), mouse_message=0x0205) == []            # any other mouse message: nothing
    # (40004 answers "nothing moves" - action 2 - but its menu has no such entry: with action 2 the tick goes
    # for whatever its stack still held; the remake has no such state)
    for menu_id, action in ((40003, 1), (40004, 2), (40002, 0)):
        assert o.command(menu_id) == [] and o.e.u32(o.G_ACTION) == action
    assert o.command(40001) == [("SendMessageA", [o.hwnd, 2, 0, 0])]            # EXIT: it destroys its own window
    before = o.state()
    o.command(40005)
    assert o.state() == before and o.frames() == MASCOT_FRAMES[0]               # 40005 (no such entry): nothing
    assert [o.rand() for _ in range(3)] == [41, 18467, 6334]                    # MSVC's rand(), seeded 1
    o.command(40006)
    assert o.frames() == MASCOT_FRAMES[0] and o.e.log == []                   # the airframe shown: nothing at all
    o.command(40007)
    assert o.frames() == MASCOT_FRAMES[1] and o.e.u32(o.G_TYPE) == 1
    loads = [1 for name, _ in o.e.log if name == "LoadBitmapA"]
    frees = [1 for name, _ in o.e.log if name == "DeleteObject"]
    assert len(loads) == 24 and len(frees) == 24      # to Mave: 24 new frames, and all 24 old ones deleted
    assert o.paint()[0].bmp == MASCOT_FRAMES[1][0]
    o.command(40007)
    assert o.e.log == []                                                   # the airframe shown: nothing at all
    o.command(40006)
    assert o.frames() == MASCOT_FRAMES[0]
    loads = [1 for name, _ in o.e.log if name == "LoadBitmapA"]
    frees = [1 for name, _ in o.e.log if name == "DeleteObject"]
    # to the Super Sylph: the three single frames are loaded, deleted at once and loaded again (27 loads),
    # and the three it had been showing are never deleted - the original leaked them; the remake does not
    assert len(loads) == 27 and len(frees) == 24, (len(loads), len(frees))
    assert o.paint()[0].bmp == MASCOT_FRAMES[0][0]
    o.tick(cursor=(300, 700))
    topmost = ("SetWindowPos", [o.hwnd, -1, 0, 0, 0, 0, 0x43])
    assert topmost in o.events                                        # the first tick: top-most and shown, then the step
    o.tick(cursor=(300, 700))
    assert topmost not in o.events                                    # ... once only
    gone = o.destroy()
    assert gone[:3] == [("WritePrivateProfileStringA", ["mascot", "type", "0"]),            # what it last showed
                        ("WritePrivateProfileStringA", ["mascot", "action", "0"]), ("KillTimer", [o.hwnd, 1])]
    assert [name for name, _ in gone[3:]] == ["Shell_NotifyIconA", "ReleaseMutex", "CloseHandle", "PostQuitMessage"]
    assert gone[3][1][0] == 2                                         # NIM_DELETE


def mascot_frame_lines():
    """-> lines: frame table, heading sectors, the frame painted per slot and the region cut per slot,
    both airframes - and what the regions cover, asserted against the exported bitmaps."""
    lines = []
    for kind in (0, 1):
        o = mascot_mascot(kind, 0, 1, (1920, 1080), regions=True)
        frames = o.frames()
        assert frames == MASCOT_FRAMES[kind], (kind, frames)
        assert o.sectors() == MASCOT_SECTORS
        for sector, (direction, bank) in enumerate(o.sectors()):
            lines.append("S %d %d %d" % (sector, direction, bank))
        for slot in range(24):
            assert o.paint_slot(slot) == frames[slot], (kind, slot)
            rects = o.region_rectangles(slot)
            w, h, _bpp, _x, rows = bmp_colors.read_bmp(ROOT / "src" / "res" / "assets" / "mascot" / ("bmp%d.bmp" % frames[slot]))[:5]
            assert (w, h) == o.SIZE
            key = rows[0][0]
            assert key == (255, 0, 255), (kind, slot, key)
            covered = set()
            for x0, y0, x1, y1 in rects:
                # one row each; the first is the builder's quirk of starting with a zero-width rectangle at the origin
                assert 0 <= x0 <= x1 <= w and 0 <= y0 < h and y1 == y0 + 1, (kind, slot, x0, y0, x1, y1)
                covered.update((x, y0) for x in range(x0, x1))
            assert rects[0] == (0, 0, 0, 1), (kind, slot, rects[0])
            shown = {(x, y) for y in range(h) for x in range(w) if rows[y][x] != key}
            assert covered == shown, (kind, slot, len(covered), len(shown))     # the region is every non-key pixel
            lines.append("F %d %d %d" % (kind, slot, frames[slot]))
            lines.append("R %d %d %d %s" % (kind, slot, len(rects), " ".join("%d,%d,%d,%d" % r for r in rects)))
    return lines


def mascot_tick_lines():
    """-> lines: the recorded flights, and what of the timer procedure they ran."""
    flights = [(name, seed, mascot_flight(name, kind, action, seed, screen,
                                          lambda o, rng, screen: take(count, inputs(o, rng, screen)), commands, folder))
               for name, kind, action, seed, screen, count, inputs, commands, folder in MASCOT_FLIGHTS]
    flights.append(mascot_hover_flight())
    flights.append(mascot_long_haul_flight())
    lines, coverage = [], set()
    for name, seed, (flight, o) in flights:
        s = o.state()
        gone = o.destroy()
        assert gone[:2] == [("WritePrivateProfileStringA", ["mascot", "type", str(s["type"])]),
                            ("WritePrivateProfileStringA", ["mascot", "action", str(s["action"])])]   # what it last showed
        coverage |= o.executed
        lines += flight
        print("  flight %-13s seed %d, %4d ticks" % (name, seed, len(flight)))
    listing = mascot_listing()
    if listing is None:
        lines.insert(0, "# coverage: not measured - no listing of MASCOT.EXE at hand (the assets repository keeps one: "
                        "disasm/MASCOT.asm)")
    else:
        unreached, total = mascot_unreached(coverage, listing)
        lines.insert(0, "# coverage: of the timer procedure's %d instructions (0x401000..0x401e5f) these flights ran %d; "
                        "never run: %s" % (total, total - len(unreached), " ".join("0x%x" % va for va in unreached) or "none"))
    return lines


def write_mascot():
    write("mascot_frames.txt", [
        "Golden vectors of the original MASCOT.EXE, recorded through tools/emu.py (its window procedure",
        "interpreted by Unicorn over a handle-level GDI model).",
        "S sector dir bank          the frame shown (direction + 8 * bank = slot) for a heading in that 30-degree sector",
        "F kind slot id             the bitmap WM_CREATE loads for slot `slot`: kind 0 = the Super Sylph, 1 = Mave",
        "R kind slot n x0,y0,x1,y1  the region cut for that slot: one rectangle a pixel row high per run of",
        "                           pixels that are not the key colour (255,0,255); exactly the non-key pixels",
        "                           (asserted against the exported bitmap with every recording)",
        "Asserted with every recording: WM_PAINT blits bitmap F[kind][dir + 8*bank] at (0,0), 119x117, SRCCOPY.",
    ], mascot_frame_lines())
    write("mascot_ticks.txt", [
        "Golden vectors of the original MASCOT.EXE's flight, recorded through tools/emu.py (its WM_TIMER code",
        "interpreted by Unicorn over a handle-level GDI model, MSVC control word 0x27F; its own rand()).",
        "C name kind action seed sw sh   a flight starts: a new mascot with [mascot] type = kind (0 Super Sylph,",
        "                                1 Mave), action = action (0 goes for the mouse, 1 for the foreground",
        "                                window), srand(time()) with time() answering `seed`, on a sw x sh screen:",
        "                                at (sw, 0), heading 0, every other global 0",
        "M x y = ...                     a tick with the mouse at x, y",
        "W fg tray = ...                 a tick with the foreground window fg - a RECT l,t,r,b, \"self\" (the",
        "                                mascot's own window) or \"-\" (none) - and the task bar tray - a RECT or",
        "                                \"-\" (none); the mouse stays where it was.  Never both none at once: with",
        "                                no rectangle to be had the original went for a leftover of its stack",
        "K id region                     a tray menu entry before the tick: 40001 exit, 40002 mouse, 40003 window,",
        "                                40006 Super Sylph, 40007 Mave, or one it does not know (nothing happens);",
        "                                region = the slot whose region the entry cut the window to at once (- = it",
        "                                did not; an entry that switches the airframe redraws the window)",
        "After \"=\": x y dir bank angle state count patience mode side tx ty dx dy case moves region frame rand",
        "   (x, y) the window's place; dir + 8*bank the slot of the frame shown; angle the bits of the heading's",
        "   float; state 0 = hunting, 1 = at its prey; count the ticks its prey kept still (5 a tick); patience",
        "   the ticks it has been flying at its exit point; mode / side the pattern it is in; (tx, ty) the prey",
        "   it caught; (dx, dy) where it is flying; case what the step towards it came to; moves how many",
        "   SetWindowPos calls placed the window; region the slot whose region it was cut to (- = none);",
        "   frame the bitmap it paints afterwards; rand the seed its rand() is left with (hex): so every",
        "   random number it drew is checked too.",
    ], mascot_tick_lines())
    write("mascot_steps.txt", [
        "Golden vectors of the original MASCOT.EXE's arithmetic, recorded through tools/emu.py: its three",
        "helpers called directly - as its timer procedure calls them (cdecl, MSVC control word 0x27F) -",
        "around their boundaries, where no recorded flight arrives by chance.",
        "N x0 y0 x1 y1 r = 0|1       its \"is (x0, y0) within r of (x1, y1)\": the distance test, its radius off by one",
        "B x y = 0|1                 its test of whether a target (x ahead of the plane, y to its right) makes",
        "                            it turn one way (1) or the other (0)",
        "T x y angle kase tx ty = x' y' angle' k",
        "                            one step from (x, y) with the heading `angle` (the bits of its float,",
        "                            radians) towards (tx, ty), `kase` being what the step before came to:",
        "                            where it is afterwards, its heading, and what the step came to",
        "                            (0 = too close, 1 = onwards, 2 / 3 = a banking turn).  The targets lie",
        "                            at set distances and angles off its nose.",
    ], mascot_step_lines())
    mascot_checks()


# ---- MAILCHECK
from emu import MailCheckOracle  # noqa: E402

MAIL_SETTINGS = dict(server="pop.example.jp", account="yukikaze", password="sylph", interval=10, sound=1, airframe=0)
MAIL_KEY = (0, 153, 255)              # the frames' (0,0) pixel, COLORREF 0x00FF9900: what the window region leaves out
MAIL_TRAY, WM_CLOSE, WM_NOTIFY = 0x8064, 0x10, 0x4E
EN_CHANGE, UDM_DELTAPOS = 0x300, -722
MAIL_BOXES = {"接続エラー".encode("cp932"): 1, "環境設定エラー".encode("cp932"): 2, "システムエラー".encode("cp932"): 3}
# the flights' screens: the common ones, the tallest, the widest, the smallest (its limits below zero) -
# and widths at which the plane lands exactly on the boundaries a made-up screen never hits: a dive
# step starting exactly at its limit (190, 254) or one pixel past it (192, 256: the limit is (CX - 82) / 2),
# and its last recorded tick at x = -82 (172; the window is 82 wide) or x = -81 (173, 218)
MAIL_SCREENS = ((1920, 1080), (1280, 720), (1024, 768), (800, 600), (640, 480), (2560, 1440), (1366, 768),
                (3840, 2160), (200, 200), (300, 100), (1080, 1920), (7680, 4320),
                (192, 1080), (256, 1080), (190, 1080), (254, 1080), (172, 1080), (173, 1080), (218, 1080))
MAIL_ANGLES = tuple(range(180, 541, 10))     # the only headings the thread flies: 180, and 190 .. 540 by tens
MAIL_SPEEDS = 256                           # speeds 0 .. 255: the fastest the last state can reach is about 150


def escape(data):
    """Bytes as ASCII, never an empty token: "-" when there are none; else every printable character but
    the backslash as itself, and every other byte as \\\\xNN."""
    if not data:
        return "-"
    return "".join(chr(b) if 0x21 <= b < 0x7F and b != 0x5C else "\\x%02x" % b for b in data)


def mail_frame_path(res_id):
    return ROOT / "src" / "res" / "assets" / "mailcheck" / ("bmp%d.bmp" % res_id)


def mail_arrival(o, events):
    """What the timer procedure did about mail being found, from its [event]: the frame whose region the
    window was cut to at once (- = it was not cut), where the window was put (- = nowhere), the thread
    (new = started, run = the one flying was left to it, - = none), the sound played (- = none)."""
    region = [a[1] for name, a in events if name == "SetWindowRgn"]
    placed = [a[2:4] for name, a in events if name == "SetWindowPos"]
    thread = "new" if any(name == "CreateThread" for name, _a in events) else ("run" if placed else "-")
    played = [a[0] for name, a in events if name == "PlaySoundA"]
    return "%s %s %s %s" % ("-" if not region else o._frame_of(region[0]), "-" if not placed else "%d,%d" % tuple(placed[0]),
                            thread, "-" if not played else re.search(r"mail(-?\d+)\.wav", played[0]).group(1))


def mail_tick_text(t):
    """A tick of the animation thread: where the step got to, and what it did to the window."""
    return "T = %d %d %d %d %d %d %d %d %s" % (t["x"], t["y"], t["count"], t["state"], t["frame"], t["speed"], t["angle"],
                                               "-" if t["shape"] is None else t["shape"],
                                               "-" if t["win"] is None else "%d,%d" % t["win"])


def mail_flight(name, screen, airframe, plan=(None,)):
    """One recorded flight: mail is found on a `screen` whose mailsave.dat says airframe `airframe`, then
    `plan` runs in order - a number: that many ticks of the animation thread (None = to the end of the
    flight); "R": mail found once more while the plane is still flying; ("K", id): a tray menu entry.
    -> (lines, the oracle)."""
    o = MailCheckOracle(settings=dict(MAIL_SETTINGS, airframe=airframe), screen=screen, result=1)
    o.create()
    frames = o.frames()
    assert frames == [None] * 17                                    # WM_CREATE loads nothing: mail does
    lines = ["C %s %d %d %d" % ((name,) + screen + (airframe,))]
    shown = []

    def loaded():
        """An F line when the bitmaps changed since the last one."""
        nonlocal shown
        if o.frames() != shown:
            shown = o.frames()
            lines.append("F %s" % " ".join(str(f) for f in shown))

    events = o.timer()
    loaded()
    lines.append("A %s" % mail_arrival(o, events))
    for step in plan:
        if isinstance(step, tuple):
            assert step[0] == "K" and step[1] in (40003, 40004), step
            o.message(WM_COMMAND, step[1])
            lines.append("K %d" % step[1])
        elif step == "R":
            o.thread_running = True                 # the plane has not left: its thread is still going round
            lines.append("R")
            events = o.timer()
            loaded()
            lines.append("A %s" % mail_arrival(o, events))
        else:
            ticks = o.flight(step)
            lines += [mail_tick_text(t) for t in ticks]
            if step is None:
                assert o.ended == "left" and o.parked, (name, o.ended, o.parked)
                lines.append("E left")
            else:
                assert o.ended == "cut" and len(ticks) == step, (name, o.ended, len(ticks))
    assert lines[-1] == "E left", name
    return lines, o


# name, screen, airframe, plan: full flights over many screens (both airframes, and the tallest, the widest,
# the smallest: its limits below zero), and mail found again while the plane is flying - in every state it
# passes through, and after the tray menu switched the airframe under it
MAIL_FLIGHTS = (
    ("sylph_1080p", (1920, 1080), 0, (None,)),
    ("mave_1080p", (1920, 1080), 1, (None,)),
    ("mave_720p", (1280, 720), 1, (None,)),
) + tuple(("sylph_%dx%d" % screen, screen, 0, (None,)) for screen in MAIL_SCREENS[2:]) + (
    ("again_early", (1920, 1080), 0, (3, "R", None)),
    ("again_glide", (1920, 1080), 0, (40, "R", None)),
    ("again_dive", (1920, 1080), 0, (62, "R", None)),
    ("again_loop", (1920, 1080), 0, (100, "R", None)),
    ("again_twice", (1920, 1080), 0, (20, "R", 30, "R", None)),
    ("switched_under_it", (1920, 1080), 0, (100, ("K", 40004), "R", None)),
    ("switched_back_under_it", (1920, 1080), 1, (100, ("K", 40003), "R", None)),
)


def mail_flight_lines():
    lines, states = [], set()
    for name, screen, airframe, plan in MAIL_FLIGHTS:
        flight, o = mail_flight(name, screen, airframe, plan)
        lines += flight
        states |= {t["state"] for t in o.ticks}
        print("  flight %-24s %4dx%-4d airframe %d" % ((name,) + screen + (airframe,)))
    # every state but 4, which no step ever selects (state 3 goes to 5), is flown through
    assert states == {0, 1, 2, 3, 5, 6, 7, 8}, sorted(states)
    return lines


def mail_trig_lines():
    """-> lines: the step the thread takes for every speed and heading it can ever fly with."""
    o = MailCheckOracle()
    return ["G %d %d = %d %d" % ((speed, angle) + o.step_math(speed, angle))
            for angle in MAIL_ANGLES for speed in range(MAIL_SPEEDS)]


def mail_frame_lines():
    """-> lines: the bitmap of every frame, both airframes, and the region cut for it - asserted against the
    exported bitmap: exactly the pixels that are not the key colour."""
    lines = []
    for airframe in (0, 1):
        o = MailCheckOracle(settings=dict(MAIL_SETTINGS, airframe=airframe), regions=True, result=1)
        o.create()
        o.timer()
        frames = o.frames()
        assert frames == MailCheckOracle.FRAMES[airframe], (airframe, frames)
        for slot in range(17):
            rects = o.region_rectangles(slot)
            w, h, _bpp, _top, rows = bmp_colors.read_bmp(mail_frame_path(frames[slot]))[:5]
            assert (w, h) == o.SIZE and rows[0][0] == MAIL_KEY, (airframe, slot)
            # one row each; the first is the builder's quirk of starting with a zero-width rectangle at the origin
            assert rects[0] == (0, 0, 0, 1), (airframe, slot, rects[0])
            covered = set()
            for x0, y0, x1, y1 in rects[1:]:
                assert 0 <= x0 < x1 <= w and 0 <= y0 < h and y1 == y0 + 1, (airframe, slot, x0, y0, x1, y1)
                covered.update((x, y0) for x in range(x0, x1))
            shown = {(x, y) for y in range(h) for x in range(w) if rows[y][x] != MAIL_KEY}
            assert covered == shown, (airframe, slot, len(covered), len(shown))
            lines.append("F %d %d %d" % (airframe, slot, frames[slot]))
            lines.append("R %d %d %s" % (airframe, slot, " ".join("%d,%d,%d,%d" % r for r in rects[1:])))
    return lines


def mail_timer_lines():
    """-> lines: what the timer procedure does with a check's result - which errors stop the timer and
    what they say, what mail found does to the window, the thread and the sound, how the timer is armed again."""
    lines = []

    def record(o, result, running):
        o.result, o.thread_running = result, running
        before, shown = o.frames(), _s32(o.e.u32(o.G_SHOWN))
        events = o.timer()
        reloaded = any(name == "LoadBitmapA" for name, _a in o.e.log)
        if reloaded:
            assert o.frames() != before                                   # a reload always loads the other airframe
        boxes = [a[0] for name, a in events if name == "MessageBoxA"]
        timers = [a[2] for name, a in events if name == "SetTimer"]
        region, placed, thread, sound = mail_arrival(o, events).split(" ")
        lines.append("D %d %d %d %d = %d %d %s %s %s %s %s %s %d" % (
            result, running, o.settings_state()["airframe"], shown,
            1 if any(name == "KillTimer" for name, _a in events) else 0,
            MAIL_BOXES[boxes[0].encode("cp932")] if boxes else 0,
            "-" if not reloaded else " ".join(str(f) for f in o.frames()), region, placed, thread, sound,
            "-" if not timers else timers[0], _s32(o.e.u32(o.G_SHOWN))))

    def window(airframe=0, sound=1, interval=10, result=1):
        lines.append("C %d %d %d" % (airframe, sound, interval))
        return MailCheckOracle(settings=dict(MAIL_SETTINGS, airframe=airframe, sound=sound, interval=interval),
                               result=result)

    for result in range(-8, 1):
        o = window(result=result)
        o.create()
        record(o, result, False)
    for result in (1, 2, 99, 100, 101):
        o = window(result=result)
        o.create()
        record(o, result, False)
    # one window through a sequence: mail, mail again while flying, an error while flying, mail again,
    # and the tray menu switching the airframe: the next mail found loads the other seventeen bitmaps
    o = window()
    o.create()
    record(o, 1, False)
    record(o, 1, True)
    record(o, -2, True)
    record(o, 1, True)
    o.message(WM_COMMAND, 40004)
    lines.append("K 40004")
    record(o, 1, True)
    o.message(WM_COMMAND, 40003)
    lines.append("K 40003")
    record(o, 1, True)
    o.message(WM_COMMAND, 40004)
    lines.append("K 40004")
    record(o, 100, True)
    # the sound off, and the intervals that matter to the timer it arms again
    for interval, sound in ((1, 0), (30, 0), (60, 1), (2, 0)):
        o = window(sound=sound, interval=interval, result=-1)
        o.create()
        record(o, -1, False)
    return lines


# what yukikaze.ini's [mailcheck] holds: x, y (the dialog's place) and desktopx, desktopy (the screen it was
# saved on) - or nothing yet
MAIL_INI = (
    (),
    (("x", 200), ("y", 100), ("desktopx", 1920), ("desktopy", 1080)),
    (("x", 200), ("y", 100), ("desktopx", 1280), ("desktopy", 720)),
    (("x", 200), ("y", 100), ("desktopx", 1920), ("desktopy", 1040)),
    (("x", 200), ("y", 100), ("desktopx", 1919), ("desktopy", 1080)),
    (("x", -5), ("y", 3000), ("desktopx", 1920), ("desktopy", 1080)),
    (("x", 200),),
    (("desktopx", 1920), ("desktopy", 1080)),
)


def mail_position_lines():
    """-> lines: where WM_INITDIALOG puts the settings dialog: x and y from yukikaze.ini as they are when
    desktopx and desktopy are the screen it is shown on, the middle of the screen otherwise."""
    lines = []
    for screen in ((1920, 1080), (1280, 720), (300, 200), (301, 201), (200, 200)):
        for case in MAIL_INI:
            ini = dict(case)
            variants = [ini]
            if (ini.get("desktopx"), ini.get("desktopy")) != screen:        # ... and saved on this very screen
                variants.append(dict(ini, desktopx=screen[0], desktopy=screen[1]))
            for variant in variants:
                o = MailCheckOracle(settings=MAIL_SETTINGS, screen=screen,
                                    ini={("mailcheck", k): v for k, v in variant.items()})
                o.create()
                events = o.dialog_message(0x110, o.hwnd)
                asked = [a[1] for name, a in events if name == "GetPrivateProfileIntA"]
                assert asked == ["x", "y", "desktopx", "desktopy"], asked
                placed = [a[2:4] for name, a in events if name == "SetWindowPos"]
                lines.append("P %d %d %s = %d %d" % (screen + (" ".join("-" if k not in variant else str(variant[k])
                                                                     for k in ("x", "y", "desktopx", "desktopy")),)
                                                     + tuple(placed[0])))
    return lines


MAIL_TYPED = (                    # server, account, password, interval as typed, the sound list's selection
    ("mail.example.ne.jp", "bunny", "supersylph", "45", 0),
    ("", "", "", "60", 1),
    ("ポップ.example.jp", "ユーザー", "パスワード", "1", 1),
    ("s" * 255, "a" * 63, "p" * 63, "7", 0),
    ("s" * 300, "a" * 80, "p" * 80, "7", 0),          # longer than their fields: what fits
    ("x", "y", "z", "99", 0), ("x", "y", "z", "0", 0), ("x", "y", "z", "", 0), ("x", "y", "z", "-3", 0),
    ("x", "y", "z", "abc", 0), ("x", "y", "z", "+8", 0), ("x", "y", "z", "007", 0), ("x", "y", "z", " 5", 0),
    ("x", "y", "z", "5 ", 0), ("x", "y", "z", "6x", 0), ("x", "y", "z", "--1", 0), ("x", "y", "z", "+", 0),
    ("x", "y", "z", " 7", 0), ("x", "y", "z", "9z", 0), ("x", "y", "z", "0x", 0), ("x", "y", "z", "-0", 0),
)


def mail_dialog_lines():
    """-> lines: the settings dialog - what it opens with, its spin button, what it does about an interval
    out of range, what OK saves and arms, where Close leaves the dialog in yukikaze.ini, the sound test."""
    lines = []

    def dialog(settings=MAIL_SETTINGS, screen=(1920, 1080)):
        o = MailCheckOracle(settings=settings, screen=screen)
        o.create()
        o.open_dialog()
        return o

    o = dialog()
    texts = [o.control(i) for i in (1000, 1001, 1002, 1003)]
    assert texts == [MAIL_SETTINGS[k] for k in ("server", "account", "password")] + ["10"] and o.combo == 1
    lines.append("I %s" % " ".join([str(o.combo)] + [escape(t.encode("cp932")) for t in texts]))
    o = dialog(None)                                   # no mailsave.dat: its defaults, and the dialog opens
    assert o.settings_state() == dict(server=b"", account=b"", password=b"", interval=30, sound=0, airframe=0)
    lines.append("I %s" % " ".join([str(o.combo)] + [escape(o.control(i).encode("cp932")) for i in (1000, 1001, 1002, 1003)]))

    o = dialog()
    for text in ("30", "60", "1", "abc", "", "99", "6", " 5", "+3", "-2", "007", "5x", "-"):
        for pos, delta in ((30, 1), (30, -1), (0, 7), (60, -3), (12, 0), (-4, 55), (5, -60)):
            o.set_control(1003, text)
            o.dialog_message(WM_NOTIFY, 1004, 0, spin=(pos, delta))
            lines.append("S %s %d %d = %d" % (escape(text.encode("cp932")), pos, delta, o.e.u32(o.SPIN_VALUE)))
    for value in (30, 1, 60, 7):
        for text in ("5", "0", "61", "60", "1", "abc", "", " 30", "30x", "-5", "+7", "007", " 9", "6 ", "-", "00"):
            o.set_spin_value(value)
            o.set_control(1003, text)
            events = o.dialog_message(WM_COMMAND, EN_CHANGE << 16 | 1003, 0x2000 + 1003)
            boxes = [a[0] for name, a in events if name == "MessageBoxA"]
            restored = [a[1] for name, a in events if name == "SetWindowTextA"]
            assert bool(boxes) == bool(restored), (text, value)               # asked for, and put back: together
            if boxes:
                message = [a for name, a in events if name == "MessageBoxA"][0]
                assert message == ["チェック間隔エラー", "１～６０までの数値を入力してください", 16], message
            lines.append("E %s %d = %d %s" % (escape(text.encode("cp932")), value, 1 if boxes else 0,
                                               escape(restored[0].encode("cp932")) if restored else "-"))
    for combo in (0, 1, 2, -1):
        o.combo = combo
        events = o.dialog_message(WM_COMMAND, 1006, 0)
        played = [a[0] for name, a in events if name == "PlaySoundA"]
        lines.append("B %d = %s" % (combo, re.search(r"mail(-?\d+)\.wav", played[0]).group(1)))

    for screen in ((1920, 1080), (300, 200)):
        o = dialog(screen=screen)
        for rect in ((10, 20, 270, 260), (-8, -3, 252, 237), (100, 200, 360, 440)):
            o.dialog_rect = rect
            events = o.dialog_message(WM_CLOSE, 0)
            writes = [a for name, a in events if name == "WritePrivateProfileStringA"]
            assert writes == [["mailcheck", "x", str(rect[0])], ["mailcheck", "y", str(rect[1])],
                              ["mailcheck", "desktopx", str(screen[0])], ["mailcheck", "desktopy", str(screen[1])]]
            assert ("DestroyWindow", [o.dialog]) in events
            lines.append("C %d %d %d %d %d %d = %s" % (rect + screen + (" ".join(a[2] for a in writes),)))
            o.open_dialog()
        cancel = o.dialog_message(WM_COMMAND, 2, 0)     # Cancel: the place saved too, then the dialog goes
        assert [a for name, a in cancel if name == "WritePrivateProfileStringA"] == writes
        assert ("DestroyWindow", [o.dialog]) in cancel

    for server, account, password, interval, combo in MAIL_TYPED:
        o = dialog()
        for ctl, text in ((1000, server), (1001, account), (1002, password), (1003, interval)):
            o.set_control(ctl, text)
        o.combo = combo
        events = o.dialog_message(WM_COMMAND, 1, 0)
        assert ("DestroyWindow", [o.dialog]) in events                  # OK always closes it, whatever the interval
        timers = [a[2] for name, a in events if name == "SetTimer"]
        assert len(timers) == 1, events
        fits = (server.encode("cp932")[:255], account.encode("cp932")[:63], password.encode("cp932")[:63])
        state = o.settings_state()
        # what it wrote decodes to what it holds - and that is the fields as typed, cut to what fits
        assert MailCheckOracle.decode(o.saved) == dict(server=fits[0].decode("cp932"), account=fits[1].decode("cp932"),
                                                       password=fits[2].decode("cp932"), interval=state["interval"],
                                                       sound=combo, airframe=0), (server, state)
        lines.append("O %s %s %d = %s %d" % (" ".join(escape(s) for s in fits), escape(interval.encode("cp932")), combo,
                                             o.saved.hex(), timers[0]))
    return lines


def mail_load_lines():
    """-> lines: what WM_CREATE makes of the mailsave.dat it finds - its bytes, and the settings the original
    holds afterwards: the strings as the C strings they came to (one with no end runs on into what follows
    it, as far as the zeros behind the block), the timer it arms."""
    def block(server=b"", account=b"", password=b"", ints=(30, 0, 0)):
        out = bytearray()
        for data, size in ((server, 256), (account, 64), (password, 64)):
            out += bytes(c ^ 0xC0 for c in data[:size]).ljust(size, b"\0")
        return bytes(out) + struct.pack("<3i", *ints)

    rng = random.Random(7)
    wide = bytearray(block(b"s" * 256, b"account", b"pw"))      # the server fills its field: no end to it
    assert wide[256] != 0
    blocks = (
        MailCheckOracle.encode(MAIL_SETTINGS), bytes(396), bytes(rng.randrange(256) for _ in range(396)), bytes(wide),
        block(b"pop.example.jp", b"user", b"pw")[:100],          # a short file: the rest of the fields stays zero
        block("ポップ.example.jp".encode("cp932"), "ユーザー".encode("cp932"), "パス".encode("cp932")),
        block(ints=(-1, 5, 300)), block(ints=(0, 0, 0)), block(ints=(60, 1, 1)), block(ints=(61, 2, 2)),
        block(password=b"p" * 64, ints=(0x01010101, 0x02020202, 0x03030303)),     # nothing ends it: the zeros behind
        b"\xC0" * 396,                                            # every byte 0xC0: three empty strings, odd numbers
    )
    lines = []
    for data in blocks:
        o = MailCheckOracle(block=data)
        events = o.create()
        assert ("fopen", "mailsave.dat", "r") in o.files and not any(name == "CreateDialogParamA" for name, _a in events)
        s = o.settings_state()
        timers = [a[2] for name, a in events if name == "SetTimer"]
        lines.append("L %s = %s %s %s %d %d %d %d" % (
            data.hex(), escape(s["server"]), escape(s["account"]), escape(s["password"]), s["interval"], s["sound"],
            s["airframe"], timers[0]))
    return lines


def write_mailcheck():
    write("mailcheck_flights.txt", [
        "Golden vectors of the original MAILCHECK.EXE's fly-by, recorded through tools/emu.py (its timer",
        "procedure and animation thread interpreted by Unicorn over a handle-level GDI model, MSVC control",
        "word 0x27F): every 40 ms of the thread, from mail being found to the plane off the screen's left.",
        "C name sw sh airframe     a window whose mailsave.dat says `airframe` (0 = the Super Sylph, 1 = Mave), on a",
        "                           sw x sh screen, is told that mail was found (a count of 1); its 17 bitmaps are",
        "                           not loaded until then",
        "F id ...                   the 17 bitmaps loaded, by slot (the frame index the thread shows)",
        "A region x,y thread sound  what the timer procedure did about mail being found: the frame whose region the",
        "                           window was cut to at once (- = it was not: the airframe is the one loaded),",
        "                           where the window was put, new = a thread started / run = the plane is still",
        "                           flying and was left to it, the sound played (- = none)",
        "R                          mail found once more while the plane is still flying: the flight starts over",
        "T = x y count state frame speed angle shape x,y   one tick after its step: the thread's globals, the frame",
        "                           whose region the window was cut to, where the window was put",
        "E left                     the thread ended by itself: the plane is off the screen's left (x + 82 < 0), the",
        "                           window back at (9999, 9999)",
        "K id                       a tray menu entry before what follows: 40003 the Super Sylph, 40004 Mave",
    ], mail_flight_lines())
    write("mailcheck_trig.txt", [
        "Golden vectors of the original MAILCHECK.EXE's step arithmetic, recorded through tools/emu.py: its",
        "code from 0x402957 run directly with a speed and a heading (degrees, times the float pi/180, through",
        "fsin / fcos under MSVC's control word 0x27F, each product cut to a whole number towards zero).",
        "Every heading the thread flies (180, and 190 .. 540 by tens) with every speed 0 .. 255.",
        "G speed angle = dx dy",
    ], mail_trig_lines())
    write("mailcheck_frames.txt", [
        "Golden vectors of the original MAILCHECK.EXE, recorded through tools/emu.py (its region builder",
        "interpreted by Unicorn over a handle-level GDI model, one GetPixel per pixel as it wrote it).",
        "F airframe slot id        the bitmap the timer procedure loads for slot `slot`: airframe 0 = the Super",
        "                           Sylph (123 .. 139), 1 = Mave (104 .. 120)",
        "R airframe slot x0,y0,x1,y1 ...  the region cut for that slot: one rectangle a pixel row high per run",
        "                           of pixels that are not the key colour (0, 153, 255); exactly the non-key pixels",
        "                           (asserted against the exported bitmap with every recording)",
    ], mail_frame_lines())
    write("mailcheck_timer.txt", [
        "Golden vectors of the original MAILCHECK.EXE's timer procedure, recorded through tools/emu.py: what it",
        "does with the number of messages a check counted (negative = something went wrong).",
        "C airframe sound interval   a window whose mailsave.dat says so (nothing loaded, no flight, screen 1920x1080)",
        "K id                        a tray menu entry before what follows: 40003 the Super Sylph, 40004 Mave",
        "D result running airframe shown = kill box frames region x,y thread sound timer shown",
        "   running: a thread was flying (1) or not (0); shown: the airframe the bitmaps loaded are of (-1 = none);",
        "   kill: the timer was stopped; box: the message box shown (1 = connection, 2 = settings, 3 = system,",
        "   0 = none); frames: the bitmaps loaded (- = none were); region / x,y / thread / sound: as in the flights",
        "   (A line); timer: the milliseconds the timer was armed with again (- = it was not)",
    ], mail_timer_lines())
    write("mailcheck_dialog.txt", [
        "Golden vectors of the original MAILCHECK.EXE's settings dialog and mailsave.dat, recorded through",
        "tools/emu.py (its dialog procedure interpreted by Unicorn, its stdio hooked).  Strings are bytes as",
        "ASCII, never an empty token: \"-\" when there are none; else every printable character but the",
        "backslash as itself, and every other byte as \\xNN (CP932).",
        "P sw sh x y desktopx desktopy = px py   where WM_INITDIALOG puts the dialog on a sw x sh screen: x, y",
        "                           from yukikaze.ini's [mailcheck] as they are when desktopx, desktopy are that",
        "                           screen, the middle of it otherwise (- = the key is not there)",
        "I combo interval server account password   what it opens with: the sound list's selection, the fields",
        "S text pos delta = value   its spin button's UDN_DELTAPOS while the interval edit shows `text`: value =",
        "                           atoi(text) - delta; under 1 it is 60, over 60 it is 1",
        "E text value = box restored   an EN_CHANGE of the interval edit showing `text`, `value` being what the spin",
        "                           agreed to last: box 0 = the text stands; 1 = \"1 .. 60\" is asked for and the text",
        "                           is put back (\"%2d\" of value)",
        "B combo = n                the sound test plays wave\\mail<n>.wav",
        "C left top right bottom sw sh = x y desktopx desktopy   what Close / Cancel writes to yukikaze.ini from the",
        "                           dialog's rectangle and the screen",
        "O server account password interval combo = mailsave.dat timer   what OK saves (hex, 396 bytes: the three",
        "                           strings each byte XOR 0xC0, then interval, sound, airframe): the strings and the",
        "                           interval as typed (the strings cut to what fits: 255, 63, 63 bytes), the sound",
        "                           list's selection - and the milliseconds the timer is armed with (interval *",
        "                           60000, as a 32-bit number; never looked at, however it came out)",
        "L mailsave.dat = server account password interval sound airframe timer   what WM_CREATE makes of a file with",
        "                           these bytes (hex): the strings as the C strings it holds afterwards, the timer it",
        "                           arms",
    ], mail_position_lines() + mail_dialog_lines() + mail_load_lines())


# ---- LAUNCHER
from emu import LauncherOracle  # noqa: E402

# the screens the drag rule is recorded on: the common ones, two on which the 150 x 58 launcher does not fit
LAUNCH_DRAG_SCREENS = ((1920, 1080), (2560, 1440), (800, 600), (160, 59), (100, 40))

# the buttons that take a menu: (button, menu resource, first and last entry of its radio range)
LAUNCH_MENUS = ((0, 106, 40002, 40005), (1, 106, 40002, 40005), (2, 107, 40006, 40007), (3, 107, 40006, 40007),
                (6, 107, 40006, 40007))
# the ten kinds in the order of their buttons, and the Japanese strings that name them
LAUNCH_LABELS = ("アナログ時計", "デジタル時計", "カレンダー", "電卓", "メールチェッカー", "マスコット", "フォトスタンド",
                 "壁紙設定", "スライディングパズル", "ラウンディングパズル")
LAUNCH_LABEL_KEYS = ("analog", "digital", "calendar", "calculator", "mailcheck", "mascot", "photostand", "wallpaper",
                     "slide", "round")
LAUNCH_TYPES = (-1, 0, 1, 2, 3, 4, 99)      # what the selected variant may be when a button is clicked
LAUNCH_STATES = (0, 0x01, 0x10, 0x11, 0x13, 0x41, 0x80, 0xFF)    # DRAWITEMSTRUCT.itemState
LAUNCH_SCREENS = ((1920, 1080), (2560, 1440), (1024, 768), (800, 600), (1367, 769), (641, 481), (160, 59), (100, 40))
LAUNCH_PLACES = ((None, None), (-7, 300), (1900, 1070), (-500, -500), (0, 0))    # None = no x / y in the ini


def launcher_labels():
    """The ten kinds' names as src/i18n/strings_ja.txt carries them (the originals' own words)."""
    text = (ROOT / "src" / "i18n" / "strings_ja.txt").read_text(encoding="utf-8")
    out = []
    for key in LAUNCH_LABEL_KEYS:
        match = re.search(r"^accessory\.%s = (.*)$" % key, text, re.M)
        assert match, "accessory.%s is not in the Japanese strings" % key
        out.append(match.group(1).rstrip("\r"))
    return out


def launcher_strings(key):
    """One line `key = value` of src/i18n/strings_ja.txt."""
    text = (ROOT / "src" / "i18n" / "strings_ja.txt").read_text(encoding="utf-8")
    match = re.search(r"^%s = (.*)$" % re.escape(key), text, re.M)
    assert match, "%s is not in the Japanese strings" % key
    return match.group(1).rstrip("\r")


def launcher_labels():
    """The ten kinds' names as src/i18n/strings_ja.txt carries them (the originals' own words)."""
    return [launcher_strings("accessory." + key) for key in LAUNCH_LABEL_KEYS]


def launcher_checks():
    """What the original does about its start-up, its tray icon, its menus, its ini and its dragging -
    asserted, as the remake follows it."""
    o = LauncherOracle()
    startup = o.startup
    names = [name for name, _a in startup]
    assert names[:3] == ["CreateMutexA", "PlaySoundA", "LoadIconA"]
    assert startup[0][1] == ["Launcher"]                                  # one launcher at a time
    assert startup[1][1] == ["laun.wav", 0x20001]                          # SND_FILENAME | SND_ASYNC, from the folder
    cls = next(a for name, a in startup if name == "RegisterClassExA")
    assert cls == {"style": 3, "wndproc": o.WNDPROC, "brush": 6, "class": "Launcher"}
    window = next(a for name, a in startup if name == "CreateWindowExA")
    title = launcher_strings("title.launcher")
    assert window == ["Launcher", 0x82000000, 885, 511, 150, 58, 0, title]   # WS_POPUP | WS_MINIMIZEBOX, centred
    reads = [a for name, a in startup if name == "GetPrivateProfileIntA"]
    assert reads == [["launcher", "x", 885], ["launcher", "y", 511], ["launcher", "desktopx", 1920], ["launcher", "desktopy", 1080]] \
        + [["launcher", "type%d" % i, 2 if i < 2 else 0] for i in range(10)]
    tray = next(a for name, a in startup if name == "Shell_NotifyIconA")
    assert tray == [0, {"size": 88, "hwnd": o.windows[0]["hwnd"], "id": 0, "flags": 7, "message": 0x8064, "tip": title}]
    assert names[names.index("UpdateWindow"):] == ["UpdateWindow", "LoadIconA", "Shell_NotifyIconA"]
    assert [name for name, _a in o.created if name == "DefWindowProcA"] == []      # WM_CREATE was handled whole
    # WM_CREATE: the ten buttons, a tooltip for each, the three bitmaps, five procedures subclassed
    buttons = o.buttons()
    assert [(b[0], b[1], b[2], b[3], b[4]) for b in buttons] == [(2000 + i, 25 + 24 * (i % 5), 5 + 24 * (i // 5), 24, 24)
                                                                  for i in range(10)]
    assert [b[5] for b in buttons] == list(LAUNCH_LABELS) == launcher_labels()
    assert all(e[0] == "CreateWindowExA" and e[1][:3] == ["BUTTON", 0x5000000B, 25 + 24 * (i % 5)]          # WS_CHILD | WS_VISIBLE | BS_OWNERDRAW
               for i, e in enumerate(o.created[:10]))
    tools = [a for name, a in o.created if name == "SendMessageA"]
    tips = [e[1] for e in o.created if e[0] == "CreateWindowExA" and e[1][0] == "tooltips_class32"]
    assert len(tools) == len(tips) == 10 and all(t[1] == 1 for t in tips)            # TTS_ALWAYSTIP
    for i, tool in enumerate(tools):
        assert tool == [0x404, 0x11, o.button(i), [0, 0, 24, 24], buttons[i][5]]     # TTM_ADDTOOL: IDISHWND | SUBCLASS
    assert o.bitmaps() == [102, 103, 104]
    # Only the buttons with a menu have their procedure replaced (0, 1, 2, 3, 6): the others are plain BUTTONs
    assert [(a[0], a[1]) for name, a in o.created if name == "SetWindowLongA"] == [(o.button(i), o.BUTTON_PROC[i])
                                                                                   for i, _m, _f, _l in LAUNCH_MENUS]
    # The tray icon: a left press raises the launcher (0x201), a right press - 0x204, WM_RBUTTONDOWN: the
    # original opened its menus on the press - raises it and opens the EXIT menu
    assert [name for name, _a in o.tray_click(0x201)] == ["SetForegroundWindow"]
    o.cursor = (300, 200)
    right = o.tray_click(0x204)
    assert [name for name, _a in right] == ["SetForegroundWindow", "LoadMenuA", "TrackPopupMenu"] and right[1][1] == [105]
    assert right[2][1][1:4] == [0, 300, 200] and right[2][1][5] == o.hwnd
    o.cursor = (300, 200)
    o.message(0x00A4, 2, 0)                                                # a right click on the face (it answers HTCAPTION)
    assert o.events == [("LoadMenuA", [105]), ("TrackPopupMenu", [1, 0, 300, 200, 0, o.hwnd, 0])]
    # The EXIT entry destroys the window; that saves the ini and takes the icon out of the tray
    o.message(0x0111, 40001, 0)
    assert o.events == [("SendMessageA", [o.hwnd, 0x0002, 0, 0])]
    o.rect, o.screen = (37, 88, 187, 146), (1920, 1080)
    o.set_types([1, 1, 0, 0, 0, 0, 1, 0, 0, 0])
    assert o.save() == [("x", "37"), ("y", "88")] + [("type%d" % i, str(v)) for i, v in enumerate([1, 1, 0, 0, 0, 0, 1, 0, 0, 0])] \
        + [("desktopx", "1920"), ("desktopy", "1080")]
    o.message(0x0002)
    # (the fourth DeleteObject is the tray icon's handle, freed with the wrong API)
    assert [name for name, _a in o.events] == ["WritePrivateProfileStringA"] * 14 + ["DeleteObject"] * 4 + [
        "ReleaseMutex", "CloseHandle", "Shell_NotifyIconA", "PostQuitMessage"]
    assert o.events[-2][1][0] == 2                                         # NIM_DELETE
    # WM_MOVING: while it is dragged, its rectangle is kept inside the screen - a side more than 5 pixels
    # past an edge is put flush to it - and that is so wherever the taskbar is on that one screen
    o.screen = (1920, 1080)
    bottoms = (0, 1040, 1920, 1080)
    for rect in ((-20, 2000, 130, 2058), (1900, 5, 2050, 63), (100, 100, 250, 158), (-300, -300, -150, -242)):
        want = o.moving(rect, bottoms)
        for tray in ((0, 0, 1920, 40), (0, 0, 40, 1080), (1880, 0, 1920, 1080), (0, 0, 0, 0)):
            assert o.moving(rect, tray) == want, (rect, tray)
    assert o.moving((-20, 2000, 130, 2058), bottoms) == (0, 1022, 150, 1080)
    assert o.moving((1900, 5, 2050, 63), bottoms) == (1770, 5, 1920, 63)
    assert o.moving((100, 100, 250, 158), bottoms) == (100, 100, 250, 158)
    # With a second screen, its margins follow the taskbar wherever that is: the launcher is then pinned
    # to a strip of the first screen (recorded for the record; the remake keeps the rule, not that)
    assert o.moving((100, 100, 250, 158), (-1920, 0, 0, 1080)) == (1770, 100, 1920, 158)
    assert o.moving((1900, 5, 2050, 63), (0, -40, 1920, 0)) == (1770, 38, 1920, 96)
    assert o.moving((100, 100, 250, 158), (1920, 0, 3840, 1080)) == (-148, 100, 2, 158)


def launcher_drag_rects(size):
    """Where a drag may have got the 150 x 58 launcher on a `size` screen: its top left from far off the
    screen to well inside, and by the right and bottom edges, each side at the rule's boundaries."""
    sw, sh = size
    edges = sorted({-300, -21, -5, -4, 0, 4, 5, 6, 60, sw - 160, sw - 155, sw - 150, sw - 149, sw - 145, sw - 100,
                    sw - 6, sw - 5, sw - 4, sw - 1, sw + 40})
    lines = sorted({-300, -21, -5, -4, 0, 4, 5, 6, 60, sh - 68, sh - 63, sh - 58, sh - 57, sh - 53, sh - 20,
                    sh - 6, sh - 5, sh - 4, sh - 1, sh + 40})
    return [(left, top, left + 150, top + 58) for top in lines for left in edges]


def launcher_lines():
    """-> lines: layout, paint, menus, launch mapping and opening place of the ORIGINAL launcher."""
    o = LauncherOracle()
    window = next(a for name, a in o.startup if name == "CreateWindowExA")
    lines = ["T %d %d" % tuple(window[4:6])]
    buttons = o.buttons()
    lines += ["B %d %d %d %d %d %d" % (i, b[1], b[2], b[3], b[4], b[0]) for i, b in enumerate(buttons)]
    defaults = [a[2] for name, a in o.startup if name == "GetPrivateProfileIntA" and a[1].startswith("type")]
    assert len(defaults) == 10
    lines += ["Y %d %d" % (i, d) for i, d in enumerate(defaults)]     # what [launcher] type<n> says when absent
    paint = o.message(0x000F)
    assert len(paint) == 1
    lines.append("P " + photo_blit_text(paint))
    for button in range(10):
        for state in LAUNCH_STATES:
            face = o.draw_item(button, state)
            assert len(face) == 1
            lines.append("D %d %d %s" % (button, state, photo_blit_text(face)))
    # The hit test as the user meets it: on a button it is the button's (a child window of the original's,
    # a client pixel of the remake's), elsewhere the face's own answer
    inside = [(0, 0), (149, 57), (12, 29), (24, 4), (25, 5), (48, 28), (121, 52), (145, 53), (149, 0)]
    outside = [(-1, 0), (0, -1), (150, 0), (0, 58), (150, 58), (200, 200)]
    assert all(o.hit_test(x, y) == 2 for x, y in inside) and all(o.hit_test(x, y) == -1 for x, y in outside)
    for x, y in inside + outside:
        on_button = any(b[1] <= x < b[1] + b[3] and b[2] <= y < b[2] + b[4] for b in buttons)
        lines.append("H %d %d %d" % (x, y, 1 if on_button else o.hit_test(x, y)))
    # A right press on a button (WM_RBUTTONDOWN, 0x204): the menu it loads and the entry its radio mark is
    # on, for whatever is selected
    for button, menu, first, last in LAUNCH_MENUS:
        o.cursor = (300, 200)
        events = o.button_message(button, 0x0204, o.button(button), 0)
        radio = next(a for name, a in events if name == "CheckMenuRadioItem")
        assert events[0] == ("LoadMenuA", [menu]) and radio[1:3] == [first, last] and radio[4] == 8      # MF_BYCOMMAND
        track = next(a for name, a in events if name == "TrackPopupMenu")
        assert track[1:4] == [0, 300, 200] and track[5] == o.button(button) and track[6] == 0
        for type_ in LAUNCH_TYPES:
            o.e.set_u32(o.G_TYPES + 4 * button, type_ & 0xFFFFFFFF)
            events = o.button_message(button, 0x0204, o.button(button), 0)
            radio = next(a for name, a in events if name == "CheckMenuRadioItem")
            lines.append("R %d %d %d" % (button, type_, radio[3]))
        # What its entries do, and what an entry that is not its does
        for menu_id in range(40001, 40011):
            o.set_types([2] * 10)
            lines.append("C %d %d %d" % (button, menu_id, o.command(button, menu_id)))
    # A click: the program of the selected variant, nothing for a variant the kind has not
    for button in range(10):
        for type_ in LAUNCH_TYPES:
            o.set_types([0] * 10)
            o.e.set_u32(o.G_TYPES + 4 * button, type_ & 0xFFFFFFFF)
            events = o.launch(button)
            run = [a for name, a in events if name == "ShellExecuteA"]
            if run:
                assert len(run) == 1 and run[0][0] == "open" and run[0][2] is None and run[0][4] == 1
                lines.append("L %d %d %s %s" % (button, type_, run[0][1], run[0][3]))
            else:
                # the clocks hand an unknown variant to the default procedure, the other three just return
                assert events in ([], [("DefWindowProcA", [o.hwnd, 0x0111, 2000 + button, 0])])
                lines.append("L %d %d - -" % (button, type_))
    # Where it opens: the saved place while the screen is as large as when it was saved, centred otherwise
    for screen in LAUNCH_SCREENS:
        for x, y in LAUNCH_PLACES:
            for same in (True, False):
                o.screen = screen
                size = screen if same else (screen[0] + 1, screen[1] - 1)
                o.ini = {} if x is None else {("launcher", "x"): x, ("launcher", "y"): y,
                                               ("launcher", "desktopx"): size[0], ("launcher", "desktopy"): size[1]}
                px, py = o.read_settings()
                lines.append("O %s %s %s %s %d %d = %d %d" % (
                    "-" if x is None else x, "-" if y is None else y, "-" if x is None else size[0],
                    "-" if x is None else size[1], screen[0], screen[1], px, py))
    # While it is dragged (WM_MOVING): the rectangle the original leaves wherever the drag has got it to
    for screen in LAUNCH_DRAG_SCREENS:
        o.screen = screen
        tray = (0, screen[1] - 40, screen[0], screen[1])          # the taskbar along the bottom edge
        for rect in launcher_drag_rects(screen):
            lines.append("W %d %d %d %d %d %d = %d %d %d %d" % (rect + screen + o.moving(rect, tray)))
    launcher_checks()
    return lines


def write_launcher():
    write("launcher_frames.txt", [
        "Golden vectors of the original LAUNCHER.EXE, recorded through tools/emu.py (its WinMain, window procedure,",
        "the five procedures it subclassed its buttons with and its ini routines interpreted by Unicorn over a",
        "handle-level GDI model).",
        "T w h                      the window",
        "B i x y w h id             button i (0 .. 9) in the window: an owner-drawn BUTTON with control id `id`.",
        "                           Kinds in the order of their buttons: analog clock, digital clock, calendar,",
        "                           calculator, mail checker, mascot, photo stand, wallpaper, sliding puzzle,",
        "                           rounding puzzle - the last three of which are not in the archive.  The remake",
        "                           shows those three greyed out and takes no press on them; the original drew them",
        "                           like the rest and started nothing",
        "Y i default                 the variant of button i's kind selected while [launcher] type<i> is not there",
        "P blit                     WM_PAINT: the background (102), whole",
        "D i s blit                 WM_DRAWITEM of button i with itemState = s, relative to the button: the pressed",
        "                           sheet (103) where ODS_SELECTED and ODS_FOCUS are both set (0x11), the shown sheet",
        "                           (104) otherwise; every button its own tile of the sheet",
        "H x y r                    the hit test as the user meets it: 1 on a button (a child window of the original's,",
        "                           taking the click itself), 2 = dragged by everywhere else of the face (HTCAPTION),",
        "                           -1 = outside.  The original's own window answered 2 for every point inside, buttons",
        "                           included (asserted with every recording)",
        "R i t check                a right click on button i (0, 1: the four clock sizes; 2, 3, 6: large / small) with",
        "                           variant t selected: CheckMenuRadioItem's checked entry, 40002 + t for the clocks,",
        "                           40006 + t otherwise (t is not looked at: an impossible one is asked for as it is)",
        "C i id type                WM_COMMAND(id) to button i's procedure while variant 2 is selected: the variant it",
        "                           keeps afterwards - the entry's own number for 40002 .. 40005 and 40006 .. 40007,",
        "                           anything else goes to the BUTTON class and changes nothing",
        "L i t file dir             a click on button i with variant t selected: the program the original started with",
        "                           ShellExecute(\"open\", file, no parameters, dir, SW_SHOWNORMAL); \"- -\" = nothing (a",
        "                           variant the kind has not)",
        "O x y dx dy sw sh = px py  where it opens on a sw x sh screen: x, y of [launcher] while desktopx, desktopy are",
        "                           the screen (dx, dy), the middle of the screen otherwise; \"-\" = the key is not there",
        "                           (the default is used)",
        "W l t r b sw sh = l t r b  while it is dragged (WM_MOVING, 0x216) on a sw x sh screen with the taskbar along",
        "                           its bottom edge: the rectangle the original leaves where the drag has got the",
        "                           150 x 58 launcher to",
        "Recorded and asserted with every recording (the remake follows): WinMain takes a mutex \"Launcher\", plays",
        "laun.wav (SND_FILENAME | SND_ASYNC), registers class \"Launcher\" (CS_HREDRAW | CS_VREDRAW, brush 6), reads",
        "[launcher] x (default (sw - 150) / 2), y ((sh - 58) / 2), desktopx (sw), desktopy (sh) and type0 .. type9",
        "(default 2 for the two clocks, 0 for the rest), makes the window WS_POPUP | WS_MINIMIZEBOX, titled with the",
        "launcher's Japanese name (title.launcher of strings_ja.txt), at that place, 150 x 58, shows it and puts an icon",
        "in the tray (NIF_MESSAGE | NIF_ICON | NIF_TIP, message 0x8064, the title as its tip).  WM_CREATE makes the ten",
        "buttons WS_CHILD | WS_VISIBLE | BS_OWNERDRAW with a tooltip each (TTS_ALWAYSTIP; TTM_ADDTOOL with",
        "TTF_IDISHWND | TTF_SUBCLASS, the button's label for its text), loads 102, 103, 104 and replaces the",
        "procedures of buttons 0, 1, 2, 3 and 6 only.",
        "A right press on a button that has a menu (WM_RBUTTONDOWN): LoadMenu, CheckMenuRadioItem(first, last,",
        "first + t, MF_BYCOMMAND), TrackPopupMenu(sub-menu 0, no flags, at the cursor, for the button).  A left",
        "press on the tray icon only raises the launcher; a right press on it raises it and opens menu 105, a right",
        "click on the face (WM_NCRBUTTONUP) opens menu 105 without raising it.  Menu 105 is a bar of one",
        "popup, a dummy, holding one entry, EXIT (40001), and it is that top level the original shows (no",
        "GetSubMenu before its TrackPopupMenu, where the two variant menus get sub-menu 0); EXIT sends the",
        "window WM_DESTROY: the ini gets x, y, type0 .. type9, desktopx,",
        "desktopy (GetWindowRect's left and top, the screen's size), the three bitmaps are deleted, the icon is",
        "taken out of the tray (NIM_DELETE) and WM_QUIT is posted.  The buttons' labels are the Japanese strings",
        "accessory.* of the remake.",
        "WM_MOVING (0x216): while the launcher is dragged, its rectangle - lParam - is kept inside the screen: a",
        "side more than 5 pixels past an edge is put flush to that edge (left under 5 -> 0, top under 5 -> 0,",
        "right over sw - 5 -> sw, bottom over sh - 5 -> sh; left and top first).  The margins it works with come",
        "of the taskbar's rectangle and are 0 wherever the taskbar is on the one screen (asserted for it along",
        "each edge and for none found).  With a second screen they follow the taskbar wherever that is and the",
        "launcher is pinned to a strip of the first (asserted: a taskbar on a screen to the left pins it to",
        "x 1770 .. 1920, one on a screen above at its bottom edge to y 38 .. 96).  The remake keeps the rule",
        "over the rectangle of all the screens, and not that.",
    ], launcher_lines())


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
    if not wanted or "calendar" in wanted:
        write_calendar()
    if not wanted or "calculator" in wanted:
        write_calculator_frames()
        write_calculator_keys()
    if not wanted or "photostand" in wanted:
        write_photostand()
    if not wanted or "mascot" in wanted:
        write_mascot()
    if not wanted or "mailcheck" in wanted:
        write_mailcheck()
    if not wanted or "launcher" in wanted:
        write_launcher()


if __name__ == "__main__":
    main()
