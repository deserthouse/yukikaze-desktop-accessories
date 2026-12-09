"""The calendars' art carries English words: SUN..SAT on the plate and JANUARY..DECEMBER on the month
plaques.  (That is how the 2003 version showed them to its Japanese users too, so the Japanese and
English UIs keep the original bitmaps.)

For the Simplified Chinese UI those two bitmaps are exported a second time with the words in
Chinese where the originals' words stood - 日 一 二 三 四 五 六 over the day columns, 1月..12月 on
the plaques - in the colours the words had, with a shadow like theirs, on the art the words were
taken out of.  Same blit plans, same key colour; outside the plaques, and the words' neighbourhood
on the plate, the bitmap is the original, byte for byte.

The plate is one picture, so its words are simply wiped (their neighbourhood is plain screen).  The
month plaques are twelve copies of one embossed box with a word on each, and the words cover the
middle of the box in all twelve: the box is taken from what the plaques agree on, pixel for pixel,
and where all twelve are covered (the top of the box's highlight) from the two slopes that flank it
- see plaque_box.

    id      bitmap                       the Chinese export
    101 ->  301   the plate (chroma-keyed)      weekday header
    103 ->  303   the plaque sheet              month plaques

The four small buttons (the calendar's EXIT, the memo pad's SAVE / EXIT) keep their letters in every
language: their flat faces are 5..6 pixels tall, too little for a legible Chinese word.

The glyphs are rasterised here, at export time, with GDI from SimHei (黑体) without antialiasing -
a point font with crisp small sizes, like the originals' own letters.  The build machine must have
it (asserted: GDI would quietly substitute another face).
"""
import collections
import ctypes
import struct
from ctypes import wintypes as wt

FACE = "SimHei"
FACE_NAMES = ("simhei", "\u9ed1\u4f53")          # what GetTextFace answers for it, by locale
CHINESE_ID = 200                                  # added to the bitmap's id
WEEKDAYS = "\u65e5\u4e00\u4e8c\u4e09\u56db\u4e94\u516d"             # 日 一 二 三 四 五 六
MONTHS = ["%d\u6708" % m for m in range(1, 13)]  # 1月 .. 12月
AGREE = 4                                         # plaques that must share a pixel for it to be the box
NEAR = 6                                          # luminance levels from the model that a pixel may be off
WIDE = 16                                         # columns: a gap in the anchors wider than this gets the shine
CAP = 8                                           # half the width of the highlight's rounded top, in columns

# The originals' numbers, as their paint plans record them (tests/golden/calendar_grids.txt,
# tools/golden_vectors.py GRID), and the pixel heights of the Chinese glyphs, chosen per calendar
# for legibility:
#   grid    (first column x, grid top y, column pitch) of the day grid on the plate
#   plaque  (x, pitch, width, height) of the month plaques in the plaque sheet
CALENDARS = {
    "calendar1": dict(grid=(20, 58, 24), plaque=(36, 19, 101, 18), week_px=12, plaque_px=12),
    "calendar2": dict(grid=(14, 47, 19), plaque=(30, 14, 77, 13), week_px=11, plaque_px=10),
}


def lum(rgb):
    return (rgb[0] * 299 + rgb[1] * 587 + rgb[2] * 114) // 1000


def reddest(rgb):
    return rgb[0] - max(rgb[1], rgb[2])


def bluest(rgb):
    return rgb[2] - max(rgb[0], rgb[1])


class Dib:
    """An uncompressed 24-bpp DIB (BITMAPINFOHEADER + bits) with read/write pixels, top-down."""

    def __init__(self, data):
        self.data = bytearray(data)
        hdr_size, width, height, planes, bpp, comp = struct.unpack_from("<IiiHHI", self.data, 0)
        assert bpp == 24 and comp == 0 and height > 0, "only uncompressed bottom-up 24-bpp bitmaps are expected"
        self.w, self.h, self.stride = width, height, (width * 3 + 3) & ~3
        self.bits = hdr_size + (hdr_size - 40 if bpp > 8 and hdr_size > 40 else 0)

    def rgb(self, x, y):
        i = self.bits + (self.h - 1 - y) * self.stride + 3 * x
        return self.data[i + 2], self.data[i + 1], self.data[i]

    def put(self, x, y, rgb):
        i = self.bits + (self.h - 1 - y) * self.stride + 3 * x
        self.data[i + 2], self.data[i + 1], self.data[i] = rgb[0], rgb[1], rgb[2]

    def bytes(self):
        return bytes(self.data)


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class Rasteriser:
    """GDI drawing into memory bitmaps: no window is made, nothing can reach a desktop."""

    def __init__(self):
        g = self.gdi32 = ctypes.WinDLL("gdi32")
        g.CreateCompatibleDC.restype = wt.HDC
        g.CreateDIBSection.argtypes = [wt.HDC, ctypes.POINTER(_BitmapInfoHeader), wt.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       wt.HANDLE, wt.DWORD]
        g.CreateDIBSection.restype = wt.HBITMAP
        g.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
        g.SelectObject.restype = wt.HGDIOBJ
        g.CreateFontW.argtypes = [ctypes.c_int] * 5 + [wt.DWORD] * 8 + [wt.LPCWSTR]
        g.CreateFontW.restype = wt.HFONT
        g.GetTextFaceW.argtypes = [wt.HDC, ctypes.c_int, wt.LPWSTR]
        g.SetBkMode.argtypes = [wt.HDC, ctypes.c_int]
        g.SetTextColor.argtypes = [wt.HDC, wt.COLORREF]
        g.ExtTextOutW.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, wt.UINT, ctypes.c_void_p, wt.LPCWSTR, wt.UINT,
                                  ctypes.c_void_p]
        g.DeleteObject.argtypes = [wt.HGDIOBJ]
        self.dc = g.CreateCompatibleDC(None)
        assert self.dc, "GDI gave no memory DC"
        self.face_seen = None

    def mask(self, text, height):
        """The text at a pixel height: rows of 0/1, trimmed to its ink."""
        g = self.gdi32
        w, h = height * (len(text) + 2), height * 2 + 4
        bi = _BitmapInfoHeader()
        bi.biSize, bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = ctypes.sizeof(bi), w, -h, 1, 32
        bits = ctypes.c_void_p()
        bmp = g.CreateDIBSection(self.dc, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
        assert bmp, "CreateDIBSection failed"
        old_bmp = g.SelectObject(self.dc, bmp)
        ctypes.memset(bits, 0, w * h * 4)
        font = g.CreateFontW(-height, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 3, 0, FACE)   # DEFAULT_CHARSET, NONANTIALIASED
        assert font, "CreateFontW failed"
        g.SelectObject(self.dc, font)
        seen = ctypes.create_unicode_buffer(64)
        g.GetTextFaceW(self.dc, 64, seen)
        self.face_seen = seen.value
        g.SetBkMode(self.dc, 1)                                      # TRANSPARENT
        g.SetTextColor(self.dc, 0xFFFFFF)
        g.ExtTextOutW(self.dc, height // 2 + 1, height // 2 + 1, 0, None, text, len(text), None)
        raw = ctypes.string_at(bits, w * h * 4)
        g.SelectObject(self.dc, old_bmp)
        g.DeleteObject(font)
        g.DeleteObject(bmp)
        rows = [[raw[(y * w + x) * 4] > 127 for x in range(w)] for y in range(h)]
        used_y = [y for y in range(h) if any(rows[y])]
        used_x = [x for x in range(w) if any(rows[y][x] for y in used_y)]
        assert used_y, (text, height, "nothing was drawn")
        return [rows[y][used_x[0]:used_x[-1] + 1] for y in used_y]


def stamp(dib, x0, y0, mask, colour, shadow=None):
    """A glyph mask onto the bitmap at (x0, y0); a `shadow` colour first, one pixel down and right."""
    for dx, dy, rgb in ([(0, 0, colour)] if shadow is None else [(1, 1, shadow), (0, 0, colour)]):
        for y, row in enumerate(mask):
            for x, on in enumerate(row):
                if on:
                    dib.put(x0 + x + dx, y0 + y + dy, rgb)


def ink_pixels(dib, rect, is_ink):
    """[(x, y, rgb)] inside `rect` (x, y, w, h) that `is_ink` accepts (absolute coordinates)."""
    x, y, w, h = rect
    return [(x + i, y + j, dib.rgb(x + i, y + j)) for j in range(h) for i in range(w) if is_ink(x + i, y + j)]


def box(pixels):
    """(x0, y0, x1, y1) around (x, y, rgb) pixels; x1 / y1 exclusive."""
    return (min(p[0] for p in pixels), min(p[1] for p in pixels), max(p[0] for p in pixels) + 1,
            max(p[1] for p in pixels) + 1)


def centre(pixels):
    x0, y0, x1, y1 = box(pixels)
    return (x0 + x1) / 2.0, (y0 + y1) / 2.0


def core_colour(pixels, how):
    """The colour the letters were drawn in: the pixel `how` rates highest."""
    return max(pixels, key=lambda p: how(p[2]))[2]


def plate(dib, cal, ras):
    """The weekday header in Chinese, each word over its day column; -> (x, y, w, h) of the one place
    on the plate that may differ from the original (the words' neighbourhood, made plain screen)."""
    grid_x, grid_y, pitch = cal["grid"]
    screen = collections.Counter(dib.rgb(x, y) for y in range(grid_y) for x in range(dib.w)).most_common(1)[0][0]
    not_screen = lambda x, y: dib.rgb(x, y) != screen
    middle = grid_x + 3 * pitch                                    # the fourth column: clear of the screen's corners
    assert dib.rgb(middle - 1, grid_y - 1) == screen, "no screen left of the day columns"
    top = grid_y - 1                                               # where this strip of screen begins
    while top > 0 and dib.rgb(middle - 1, top - 1) == screen:
        top -= 1
    # the words sit each in their own column; the fourth one tells the rows they all share.  The screen's
    # corners are rounded, so every window stops where the screen stops (in every row of the band)
    rows = box(ink_pixels(dib, (middle, top + 4, pitch, grid_y - top - 4), not_screen))
    band = (rows[1] - 3, rows[3] + 3)
    assert band[0] >= top + 4 and band[1] <= grid_y - 1, "the weekday words are not where the plate has screen"
    screen_columns = [[x for x in range(dib.w) if dib.rgb(x, y) == screen] for y in range(band[0], band[1])]
    left = max(c[0] for c in screen_columns)
    right = min(c[-1] for c in screen_columns)
    words = []
    for c in range(7):
        x0, x1 = max(grid_x + pitch * c, left), min(grid_x + pitch * (c + 1), right + 1)
        pixels = ink_pixels(dib, (x0, band[0], x1 - x0, band[1] - band[0]), not_screen)
        assert pixels, (c, "no weekday word over the column")
        words.append(pixels)
    colours = [core_colour(words[0], reddest)] + [core_colour(w, lum) for w in words[1:6]] + [core_colour(words[6], bluest)]
    mid_y = sum(centre(w)[1] for w in words) / float(len(words))

    # out with the words: their neighbourhood - three pixels around them, as far as it lies on the screen -
    # holds nothing but the words, checked, and is made plainly screen
    x0 = min(box(w)[0] for w in words) - 3
    y0 = min(box(w)[1] for w in words) - 3
    x1 = min(max(box(w)[2] for w in words) + 3, dib.w)
    y1 = min(max(box(w)[3] for w in words) + 3, dib.h)
    ink = set((p[0], p[1]) for w in words for p in w)
    assert {(x, y) for y in range(y0, y1) for x in range(x0, x1) if not_screen(x, y)} == ink, (
        "something but the words in their neighbourhood")
    for y in range(y0, y1):
        for x in range(x0, x1):
            dib.put(x, y, screen)

    shadow = tuple(int(v * 0.5) for v in screen)
    for c, pixels in enumerate(words):
        mask = ras.mask(WEEKDAYS[c], cal["week_px"])
        x = int(round(centre(pixels)[0] - len(mask[0]) / 2.0))
        y = int(round(mid_y - len(mask) / 2.0))
        assert x0 <= x and x + len(mask[0]) + 1 <= x1 and y0 <= y and y + len(mask) + 1 <= y1, (c, "the word does not fit its place")
        stamp(dib, x, y, mask, colours[c], shadow)
    return x0, y0, x1 - x0, y1 - y0


def line_through(points):
    """(slope, value at x = 0) of the straight line through (x, luminance) points - fitted twice: the
    points far off the first line (a letter's edge that passed for the box) are left out of the second."""
    def fit(pts):
        mx = sum(p[0] for p in pts) / float(len(pts))
        my = sum(p[1] for p in pts) / float(len(pts))
        slope = sum((p[0] - mx) * (p[1] - my) for p in pts) / float(sum((p[0] - mx) ** 2 for p in pts))
        return slope, my - slope * mx

    slope, at_zero = fit(points)
    near = [p for p in points if abs(at_zero + slope * p[0] - p[1]) <= 6]
    return fit(near) if 4 <= len(near) < len(points) else (slope, at_zero)


def shine(a, b, left, right):
    """The box's profile across a plaque row between the anchor columns a and b (both exclusive), where
    no plaque shows it: the straight slopes the plaques have left and right of their words (through the
    `left` and `right` anchor points), joined by a rounded top.  -> {x: luminance}; {} if the slopes do
    not meet in between."""
    s1, v1 = line_through(left)
    s2, v2 = line_through(right)
    if abs(s1 - s2) < 0.5:
        return {}
    meet = (v2 - v1) / (s1 - s2)
    if not a < meet < b:
        return {}
    x1, x2 = meet - CAP, meet + CAP
    l0, r0 = v1 + s1 * x1, v2 + s2 * x2
    out = {}
    for x in range(a + 1, b):
        if x <= x1:
            out[x] = v1 + s1 * x
        elif x >= x2:
            out[x] = v2 + s2 * x
        else:
            t = (x - x1) / float(x2 - x1)
            out[x] = ((2 * t ** 3 - 3 * t ** 2 + 1) * l0 + (t ** 3 - 2 * t ** 2 + t) * (x2 - x1) * s1
                      + (-2 * t ** 3 + 3 * t ** 2) * r0 + (t ** 3 - t ** 2) * (x2 - x1) * s2)
    return out


def tinted(rgb, value):
    """The colour at another luminance, keeping its tint."""
    f = value / float(lum(rgb))
    return tuple(min(255, max(0, int(round(c * f)))) for c in rgb)


def plaque_box(dib, sx, pitch, w, h):
    """The month plaques' embossed box without its words: h rows of w colours.
    The twelve plaques are the same box with a word on it, so what at least AGREE of them have at a
    pixel - exactly - is the box (an anchor).  Between the anchors the box is modelled - a straight
    line over a short gap, the shine over a wide one - and where two plaques still agree close to the
    model their value is taken for it; else the model's."""
    rows = []
    for y in range(h):
        values = [[dib.rgb(sx + x, pitch * m + y) for m in range(12)] for x in range(w)]
        anchor, colour = {}, {}
        for x in range(w):
            counted = collections.Counter(v for v in values[x] if lum(v) <= 235)      # not the words' white
            if counted and counted.most_common(1)[0][1] >= AGREE:
                anchor[x], colour[x] = lum(counted.most_common(1)[0][0]), counted.most_common(1)[0][0]
        xs = sorted(anchor)
        assert len(xs) >= 8, (y, "the plaques do not agree on their box")
        model = {x: anchor[x] for x in xs}
        edges = [-1] + xs + [w]
        for a, b in zip(edges, edges[1:]):
            if b - a <= 1:
                continue
            filled = {}
            if b - a - 1 > WIDE:
                filled = shine(a, b, [(x, anchor[x]) for x in xs if a - 30 <= x <= a],
                               [(x, anchor[x]) for x in xs if b <= x <= b + 30])
                if filled and (abs(filled[a + 1] - anchor[a]) > 10 or abs(filled[b - 1] - anchor[b]) > 10):
                    filled = {}
            if not filled:
                lo, hi = anchor[max(a, 0)], anchor[min(b, w - 1)]
                filled = {x: lo + (hi - lo) * (x - a) / float(b - a) for x in range(a + 1, b)}
            model.update(filled)
        row = []
        for x in range(w):
            if x not in colour:
                near = [v for v in values[x] if abs(lum(v) - model[x]) <= NEAR]
                agreeing = collections.Counter(near).most_common(1)
                if agreeing and agreeing[0][1] >= 2:
                    colour[x] = agreeing[0][0]
                else:
                    colour[x] = tinted(colour[min(xs, key=lambda ax: abs(ax - x))], model[x])
            row.append(colour[x])
        rows.append(row)
    return rows


def plaques(dib, cal, ras):
    """The twelve month plaques in Chinese; -> the twelve rectangles (x, y, w, h) in the sheet that
    may differ from the original."""
    sx, pitch, w, h = cal["plaque"]
    box = plaque_box(dib, sx, pitch, w, h)
    # where the words sat - what stands out from the box by 40 levels or more, in the rows that carry
    # a fair share of it - to put the Chinese on the same rows, in their colour (the lightest of them)
    ink = [(x, y, dib.rgb(sx + x, pitch * m + y)) for m in range(12) for y in range(h) for x in range(w)
           if abs(lum(dib.rgb(sx + x, pitch * m + y)) - lum(box[y][x])) >= 40]
    assert ink, "no words on the plaques"
    per_row = collections.Counter(p[1] for p in ink)
    rows = [y for y in sorted(per_row) if per_row[y] * 4 >= max(per_row.values())]
    top, bottom = rows[0], rows[-1]
    assert rows == list(range(top, bottom + 1)), ("the words' rows are not one stretch", rows)
    white = core_colour(ink, lambda rgb: lum(rgb))
    for m in range(12):
        for y in range(h):
            for x in range(w):
                if dib.rgb(sx + x, pitch * m + y) != box[y][x]:
                    dib.put(sx + x, pitch * m + y, box[y][x])
    for m in range(12):
        base = pitch * m
        mask = ras.mask(MONTHS[m], cal["plaque_px"])
        mh, mw = len(mask), len(mask[0])
        x = int(round(sx + w / 2.0 - mw / 2.0))
        # centred on the words' rows; a word taller than they are keeps their bottom row
        if bottom - top + 1 >= mh:
            y = min(max(int(round(base + (top + bottom + 1) / 2.0 - mh / 2.0)), base + top), base + bottom + 1 - mh)
        else:
            y = base + bottom + 1 - mh
        assert sx <= x and x + mw <= sx + w and base <= y and y + mh <= base + bottom + 1, (m, "the word does not fit the plaque")
        # a shadow like the originals': the box a pixel down and right, a little darker - on the rows the
        # words had, so that the box's edge lines stay what they were
        for yy in range(mh):
            for xx in range(mw):
                if mask[yy][xx] and y + yy < base + bottom:
                    below = dib.rgb(x + xx + 1, y + yy + 1)
                    dib.put(x + xx + 1, y + yy + 1, tuple(max(0, c - 45) for c in below))
        stamp(dib, x, y, mask, white)
    return [(sx, pitch * m, w, h) for m in range(12)]


def export(key, dibs, base, out_dir, dib_to_bmp, rc_lines, id_lines):
    """The Chinese exports of one calendar's plate and plaque sheet; -> how many were written."""
    ras = Rasteriser()
    ras.mask(MONTHS[0], 12)
    assert ras.face_seen.lower() in FACE_NAMES, (
        "%s is not installed (GDI answered %r): the Chinese calendar art cannot be drawn" % (FACE, ras.face_seen))
    cal = CALENDARS[key]
    plate_dib, plaque_dib = Dib(dibs[101]), Dib(dibs[103])
    places = [(101, plate_dib, [plate(plate_dib, cal, ras)]), (103, plaque_dib, plaques(plaque_dib, cal, ras))]
    made = 0
    for rid, dib, inside in places:
        original = Dib(dibs[rid])
        changed = [(x, y) for y in range(dib.h) for x in range(dib.w) if dib.rgb(x, y) != original.rgb(x, y)]
        assert changed, (key, rid, "nothing was changed")
        # the words' places apart, the bitmap is the original, byte for byte - so the frame of every
        # other pixel, the window's shape included, is what it always was
        stray = [(x, y) for x, y in changed
                 if not any(px <= x < px + pw and py <= y < py + ph for px, py, pw, ph in inside)]
        assert not stray, (key, rid, "%d changed pixels outside the words' places" % len(stray), stray[:8])
        if rid == 101:                                              # chroma-keyed: its window's shape must not
            key_colour = original.rgb(0, 0)
            assert all((dib.rgb(x, y) == key_colour) == (original.rgb(x, y) == key_colour)
                       for y in range(dib.h) for x in range(dib.w)), (key, "the plate's key colour moved")
        new_id = rid + CHINESE_ID
        (out_dir / ("bmp%d.bmp" % new_id)).write_bytes(dib_to_bmp(dib.bytes()))
        rc_lines.append('%d BITMAP "assets/%s/bmp%d.bmp"' % (base + new_id, key, new_id))
        id_lines.append("#define IDR_%s_BMP%d %d" % (key.upper(), new_id, base + new_id))
        made += 1
    return made
