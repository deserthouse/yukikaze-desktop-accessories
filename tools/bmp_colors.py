"""Colour statistics of exported sprite bitmaps: key colour, near-key colours, greenish and isolated
pixels - i.e. whether a chroma-keyed sprite is clean enough to be resampled.

    python -I -X utf8 tools/bmp_colors.py analog0/bmp103 [...]
"""
import collections
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_bmp(path):
    """-> (w, h, bpp, compression, pixels[y][x] = (r, g, b)); 1/4/8/24 bpp, uncompressed."""
    d = Path(path).read_bytes()
    off = struct.unpack_from("<I", d, 10)[0]
    w, h, planes, bpp = struct.unpack_from("<iiHH", d, 18)
    hdr_size = struct.unpack_from("<I", d, 14)[0]           # the colour table follows the info header
    comp = struct.unpack_from("<I", d, 30)[0]
    ncol = struct.unpack_from("<I", d, 46)[0]
    topdown = h < 0
    h = abs(h)
    # BGR; the table sits behind the full header (40, 108 or 124 bytes), not behind a fixed 40
    pal = [struct.unpack_from("<BBBB", d, 14 + hdr_size + i * 4)[:3] for i in range(ncol or (1 << bpp))] if bpp <= 8 else []
    stride = ((w * bpp + 31) // 32) * 4
    px = []
    for y in range(h):
        base = off + (0 if topdown else h - 1 - y) * stride
        line = []
        for x in range(w):
            if bpp == 24:
                b, g, r = d[base + 3 * x:base + 3 * x + 3]
            elif bpp == 8:
                b, g, r = pal[d[base + x]]
            elif bpp == 4:
                v = d[base + x // 2]
                b, g, r = pal[v >> 4 if x % 2 == 0 else v & 15]
            else:
                v = (d[base + x // 8] >> (7 - x % 8)) & 1
                b, g, r = pal[v]
            line.append((r, g, b))
        px.append(line)
    return w, h, bpp, comp, px


def main(names):
    for name in names:
        path = ROOT / "src" / "res" / "assets" / (name + ".bmp")
        w, h, bpp, comp, px = read_bmp(path)
        key = px[0][0]
        cnt = collections.Counter(c for row in px for c in row)
        near = {c: n for c, n in cnt.items() if c != key and max(abs(c[0] - key[0]), abs(c[1] - key[1]), abs(c[2] - key[2])) <= 96}
        green = [(x, y, px[y][x]) for y in range(h) for x in range(w)
                 if px[y][x] != key and px[y][x][1] > px[y][x][0] + 40 and px[y][x][1] > px[y][x][2] + 40]
        isolated = 0
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                if px[y][x] != key and all(px[y + dy][x + dx] == key for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy):
                    isolated += 1
        print("%s: %dx%d %dbpp comp=%d key=%s colours=%d key px=%d near-key(<=96)=%d px, greenish=%d px, isolated non-key=%d" % (
            name, w, h, bpp, comp, key, len(cnt), cnt[key], sum(near.values()), len(green), isolated))
        print("    most common:", ", ".join("%s x%d" % (c, n) for c, n in cnt.most_common(10)))
        if green:
            print("    greenish samples:", green[:8])


if __name__ == "__main__":
    main(sys.argv[1:] or ["analog0/bmp103"])
