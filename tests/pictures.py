"""Test pictures for the photo stands' picture reading, made from nothing - no encoder library: a BMP
writer, a PNG writer and a small baseline JPEG writer, each writing what the checks need and no more.
Used by tools/test.py (tests/image_file_runner.cpp) and tests/harness/shoot.py.

The JPEG writer: baseline, 4:4:4, one quantisation table of 1s, and Huffman tables made for one purpose
only - a DC term per 8 x 8 block and nothing else.  So its pictures are grids of solid 8 x 8 blocks,
each one colour, and that is all the checks need: colours that can be told apart once a picture has been
turned, shrunk or copied.
"""
import struct
import zlib

BLOCK = 8
# 2 rows of 3 blocks, no two alike.  Stored - how it looks is for the EXIF orientation to say.
QUADRANTS = [[(230, 40, 40), (40, 190, 60), (40, 60, 220)],
             [(240, 210, 40), (210, 50, 200), (40, 210, 210)]]

# EXIF orientation (tag 274): where the STORED picture's first row and first column are seen.
FIRST = {1: ("top", "left"), 2: ("top", "right"), 3: ("bottom", "right"), 4: ("bottom", "left"),
         5: ("left", "top"), 6: ("right", "top"), 7: ("right", "bottom"), 8: ("left", "bottom")}


def shown(grid, orientation):
    """A block grid as it is seen with EXIF orientation `orientation`: rows of colours, top to bottom.
    (This is the tag's definition itself, so that what a reader must show is fixed independently of how
    any reader goes about it.)"""
    row0, col0 = FIRST[orientation]
    rows, cols = len(grid), len(grid[0])
    out = [[None] * cols for _ in range(rows)] if row0 in ("top", "bottom") else [[None] * rows for _ in range(cols)]
    for y in range(rows):
        for x in range(cols):
            if row0 in ("top", "bottom"):
                vx = x if col0 == "left" else cols - 1 - x
                vy = y if row0 == "top" else rows - 1 - y
            else:                                   # the stored rows run across the screen
                vx = y if row0 == "left" else rows - 1 - y
                vy = x if col0 == "top" else cols - 1 - x
            out[vy][vx] = grid[y][x]
    return out


def of_blocks(grid):
    """pixel(x, y) -> (r, g, b): a picture of solid BLOCK x BLOCK blocks."""
    return lambda x, y: grid[y // BLOCK][x // BLOCK]


def ramp(x, y, w, h):
    """A colour no two pixels of a w x h picture share - a misplaced copy cannot look right."""
    return (x * 255 // max(w - 1, 1), y * 255 // max(h - 1, 1), (x * 7 + y * 3) % 256)


def bmp_bytes(w, h, pixel, alpha=None):
    """An uncompressed BMP, bottom-up: 24 bits; or 32 bits with `alpha` = "byte" (a BI_RGB file, whose
    fourth byte nobody ever read) or "masked" (a BITMAPV4HEADER whose alpha mask makes it mean
    something - which one reader after another began to honour, GDI's LoadImage never having done).
    pixel(x, y) -> (r, g, b) or (r, g, b, a)."""
    bits = 32 if alpha else 24
    row_bytes = (w * bits + 31) // 32 * 4
    data = bytearray()
    for y in range(h - 1, -1, -1):
        line = bytearray()
        for x in range(w):
            p = pixel(x, y)
            line += bytes((p[2], p[1], p[0]) + ((p[3],) if alpha else ()))
        line += bytes(row_bytes - len(line))
        data += line
    header_size, compression = (108, 3) if alpha == "masked" else (40, 0)
    header = struct.pack("<IiiHHIIiiII", header_size, w, h, 1, bits, compression, len(data), 2835, 2835, 0, 0)
    if alpha == "masked":
        header += (struct.pack("<IIIII", 0xFF0000, 0x00FF00, 0x0000FF, 0xFF000000, 0x57696E20)   # masks, sRGB space
                   + bytes(36 + 12))                                                           # no endpoints, no gammas
    return (b"BM" + struct.pack("<I4xI", 14 + len(header) + len(data), 14 + len(header)) + header + data)


def png_bytes(w, h, pixel):
    """A PNG of 8-bit RGB, or RGBA when pixel(x, y) gives four values."""
    rgba = len(pixel(0, 0)) == 4
    raw = bytearray()
    for y in range(h):
        raw.append(0)                                           # filter: none
        for x in range(w):
            raw += bytes(pixel(x, y))                         # RGB, or RGBA when the picture gives four

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if rgba else 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def _ycbcr(rgb):
    r, g, b = rgb
    return (round(0.299 * r + 0.587 * g + 0.114 * b),
            round(-0.168736 * r - 0.331264 * g + 0.5 * b + 128),
            round(0.5 * r - 0.418688 * g - 0.081312 * b + 128))


def jpeg_bytes(grid, orientation=0):
    """A baseline JPEG of a grid of solid 8 x 8 blocks (see the module's doc string).
    `orientation`: an EXIF orientation of 2..8 to store with it (0 / 1 = none stored)."""
    rows, cols = len(grid), len(grid[0])
    out = bytearray()
    acc, n = 0, 0

    def put(value, length):                                     # MSB first, padded with 1 bits at the end
        nonlocal acc, n
        acc, n = (acc << length) | value, n + length
        while n >= 8:
            byte = (acc >> (n - 8)) & 0xFF
            out.append(byte)
            if byte == 0xFF:
                out.append(0)                                   # stuffed: no 0xFF here reads as a marker
            n -= 8
        acc &= (1 << n) - 1

    # DC: one term per solid block.  Its difference to the previous block's is sent as a category - the
    # number of bits it takes - and that many bits.  The categories 0..11 have the codes 0, 10, 110 ...
    # (category + 1 bits): a table need not use the whole code space, it only must leave the code that
    # is all 1 bits unassigned.
    previous = [0, 0, 0]
    for row in grid:
        for colour in row:
            for c, value in enumerate(_ycbcr(colour)):
                diff = (value - 128) * 8 - previous[c]          # (x 8: a solid block's DC term; / 1: its quantisation)
                previous[c] += diff
                assert -2048 < diff < 2048, "more bits than a DC term of 8-bit samples has"
                size = diff.bit_length()
                put((1 << (size + 1)) - 2, size + 1)
                if size:
                    put(diff if diff > 0 else diff + (1 << size) - 1, size)
                put(0, 1)                                       # end of block: no other term
    while n:                                                   # the last byte, padded with 1 bits
        put(1, 1)

    def segment(marker, body):
        return bytes((0xFF, marker)) + struct.pack(">H", len(body) + 2) + body

    width, height = cols * BLOCK, rows * BLOCK
    return (b"\xFF\xD8"
            + segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
            + (segment(0xE1, b"Exif\x00\x00II\x2A\x00\x08\x00\x00\x00\x01\x00"      # one IFD entry, little-endian
                       + struct.pack("<HHIHH", 0x0112, 3, 1, orientation, 0) + b"\x00\x00\x00\x00") if orientation else b"")
            + segment(0xDB, b"\x00" + bytes([1]) * 64)             # quantisation table 0: all 1s
            + segment(0xC0, b"\x08" + struct.pack(">HH", height, width) + b"\x03"
                      + bytes((1, 0x11, 0, 2, 0x11, 0, 3, 0x11, 0)))  # 8 bits, 4:4:4, one quantisation table
            + segment(0xC4, b"\x00" + bytes([1] * 12 + [0] * 4) + bytes(range(12)))  # DC table: category `i` in i + 1 bits
            + segment(0xC4, b"\x10" + bytes([1, 1]) + bytes(14) + bytes((0x00, 0xF0)))  # AC table: 0 = end of block, 10 = zeros
            + segment(0xDA, b"\x03" + bytes((1, 0x00, 2, 0x00, 3, 0x00)) + b"\x00\x3F\x00")
            + bytes(out) + b"\xFF\xD9")


def alpha_picture(x, y):
    """32 x 32 RGBA: the left half transparent (its colour red, which must not show), the right half
    opaque blue - and one opaque green pixel inside the transparent half."""
    if x == 8 and y == 16:
        return (0, 255, 0, 255)
    return (255, 0, 0, 0) if x < 16 else (0, 0, 255, 255)


def make(folder):
    """Writes the pictures the console runner (tests/image_file_runner.cpp) reads into `folder` and
    returns what it must see in each: [(file name, tolerance per channel, rows of block colours)]."""
    folder.mkdir(parents=True, exist_ok=True)
    spec = []
    w, h = len(QUADRANTS[0]) * BLOCK, len(QUADRANTS) * BLOCK
    for name, data in (("quadrants.bmp", bmp_bytes(w, h, of_blocks(QUADRANTS))),
                       ("quadrants.png", png_bytes(w, h, of_blocks(QUADRANTS)))):
        (folder / name).write_bytes(data)
        spec.append((name, 0, QUADRANTS))
    for orientation in range(1, 9):
        name = "turn%d.jpg" % orientation
        (folder / name).write_bytes(jpeg_bytes(QUADRANTS, orientation))
        spec.append((name, 6, shown(QUADRANTS, orientation)))  # (lossy: within a few levels of a colour)
    # the ones the runner judges by its own rules (image_file.h: transparent pixels come out on white,
    # a BMP never transparent - whichever way its alpha is written), and one that is no picture at all
    (folder / "alpha.png").write_bytes(png_bytes(32, 32, alpha_picture))
    (folder / "alpha.bmp").write_bytes(bmp_bytes(32, 32, lambda x, y: (255, 0, 0, 0), alpha="byte"))
    (folder / "alpha_v4.bmp").write_bytes(bmp_bytes(32, 32, lambda x, y: (255, 0, 0, 0), alpha="masked"))
    (folder / "notpicture.txt").write_bytes(b"this is not a picture\n")
    return spec
