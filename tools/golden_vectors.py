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


if __name__ == "__main__":
    main()
