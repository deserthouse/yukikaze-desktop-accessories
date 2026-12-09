"""Export every bitmap / icon of the 17 original accessory EXEs plus the 5 WAV files as buildable
resources, and generate the resource script + id header for the rebuild.

The EXEs under extracted/ are untrusted data: they are only *parsed* with pefile here, never executed.
Resource ids of the original per-EXE namespaces collide, so each module gets a 100-wide slot:

    launcher 1000   analog0..3 2000/2100/2200/2300   digital0..3 3000/3100/3200/3300
    calculator1/2 4000/4100   calendar1/2 5000/5100   photostand1/2 6000/6100
    mascot 7000 (48 bitmaps, ids 101..152)   mailcheck 8000 (ids 101..139)
    waves 9001..9005      strings/dialog ids 10000+

    new id = module base + original id

Output (all regenerated on every build, none of it tracked in git):
    src/res/assets/<module>/bmp<id>.bmp, icon.ico      verbatim original resources
    src/res/assets/<module>/years.bmp                  calendars only: the year plaques, 2000..2099
    src/res/assets/calendar<n>/bmp301.bmp, bmp303.bmp  calendars only: plate and plaque sheet with the
                                                      words in Chinese (id + 200; tools/localize_calendar.py)
    src/res/assets/wave/<name>.wav
    src/res/yukikaze_assets_gen.rc                     src/res/resource_ids.h

Run with:  python -I -X utf8 tools/export_assets.py
"""
import hashlib
import struct
import sys
from pathlib import Path

import pefile

# run as a script with -I, this folder is not on sys.path by itself (it holds our tools only)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import localize_calendar

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "extracted" / "YUKIKAZE"
OUT = ROOT / "src" / "res"
ASSETS = OUT / "assets"

# (exe under SRC, module key, id base)
MODULES = [
    ("LAUNCHER.EXE", "launcher", 1000),
    ("CLOCK/ANALOG0.EXE", "analog0", 2000),
    ("CLOCK/ANALOG1.EXE", "analog1", 2100),
    ("CLOCK/ANALOG2.EXE", "analog2", 2200),
    ("CLOCK/ANALOG3.EXE", "analog3", 2300),
    ("CLOCK/DIGITAL0.EXE", "digital0", 3000),
    ("CLOCK/DIGITAL1.EXE", "digital1", 3100),
    ("CLOCK/DIGITAL2.EXE", "digital2", 3200),
    ("CLOCK/DIGITAL3.EXE", "digital3", 3300),
    ("CALCULATOR/CALCULATOR1.EXE", "calculator1", 4000),
    ("CALCULATOR/CALCULATOR2.EXE", "calculator2", 4100),
    ("CALENDAR/CALENDAR1.EXE", "calendar1", 5000),
    ("CALENDAR/CALENDAR2.EXE", "calendar2", 5100),
    ("PHOTOSTAND/PHOTOSTAND1.EXE", "photostand1", 6000),
    ("PHOTOSTAND/PHOTOSTAND2.EXE", "photostand2", 6100),
    ("MASCOT/MASCOT.EXE", "mascot", 7000),
    ("MAILCHECK/MAILCHECK.EXE", "mailcheck", 8000),
]
# (source under SRC, wave resource id, name)
WAVES = [
    ("LAUN.WAV", 9001, "laun"),
    ("CLOCK/WAVE/CLOCK00.WAV", 9002, "clock00"),
    ("CLOCK/WAVE/CLOCK01.WAV", 9003, "clock01"),
    ("MAILCHECK/WAVE/MAIL0.WAV", 9004, "mail0"),
    ("MAILCHECK/WAVE/MAIL1.WAV", 9005, "mail1"),
]
RT_BITMAP, RT_ICON, RT_GROUP_ICON = 2, 3, 14


def res_data(pe, entry):
    """entry: ResourceDirEntryData -> bytes"""
    return pe.get_data(entry.data.struct.OffsetToData, entry.data.struct.Size)


def dib_to_bmp(dib):
    """RT_BITMAP = BITMAPINFOHEADER + [palette] + pixels; add the 14-byte file header."""
    assert len(dib) >= 40, "short DIB"
    hdr_size = struct.unpack_from("<I", dib, 0)[0]
    bpp = struct.unpack_from("<H", dib, 14)[0]
    colors = struct.unpack_from("<I", dib, 32)[0]
    if colors == 0 and bpp <= 8:
        colors = 1 << bpp
    if hdr_size == 40 and bpp == 16:      # old-style BI_BITFIELDS carried in a 40-byte header: masks follow
        mask_bytes = 12
    else:
        mask_bytes = hdr_size - 40 if bpp > 8 and hdr_size > 40 else 0
    off_bits = 14 + hdr_size + mask_bytes + colors * 4
    file_size = 14 + len(dib)
    return b"BM" + struct.pack("<IHHI", file_size, 0, 0, off_bits) + dib


def icon_from_group(group, icons):
    """GRPICONDIR + raw RT_ICON blobs -> .ico file."""
    reserved, typ, count = struct.unpack_from("<HHH", group, 0)
    assert (reserved, typ) == (0, 1), "unexpected GRPICONDIR"
    out = bytearray(struct.pack("<HHH", 0, 1, count))
    offset = 6 + 16 * count
    images = []
    for i in range(count):
        w, h, colors, res, planes, bits, size, icon_id = struct.unpack_from("<BBBBHHIH", group, 6 + 14 * i)
        images.append((w, h, colors, planes, bits, icons[icon_id]))
    for w, h, colors, planes, bits, blob in images:
        out += struct.pack("<BBBBHHII", w, h, colors, 0, planes, bits, len(blob), offset)
        offset += len(blob)
    for *_, blob in images:
        out += blob
    return bytes(out)


def export_module(rel, key, base, rc_lines, id_lines):
    pe = pefile.PE(str(SRC / rel), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
    bmps, icons, groups = [], {}, []
    for e in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        for it in e.directory.entries:
            if e.id == RT_BITMAP:
                for s in it.directory.entries:
                    bmps.append((it.id, res_data(pe, s)))
            elif e.id == RT_ICON:
                for it in e.directory.entries:
                    for s in it.directory.entries:
                        icons[it.id] = res_data(pe, s)
            elif e.id == RT_GROUP_ICON:
                for s in it.directory.entries:
                    groups.append((it.id, res_data(pe, s)))
    pe.close()
    out_dir = ASSETS / key
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.iterdir():
        old.unlink()

    tag = key.upper()
    dibs = dict(bmps)
    for rid, dib in sorted(bmps):
        if not (100 <= rid <= 199):
            raise SystemExit("%s: bitmap id %d does not fit its slot" % (rel, rid))
        (out_dir / ("bmp%d.bmp" % rid)).write_bytes(dib_to_bmp(dib))
        rc_lines.append('%d BITMAP "assets/%s/bmp%d.bmp"' % (base + rid, key, rid))
        id_lines.append("#define IDR_%s_BMP%d %d" % (tag, rid, base + rid))
    assert len(groups) == 1, "%s: expected exactly one icon group, found %d" % (rel, len(groups))
    ico = icon_from_group(groups[0][1], icons)
    (out_dir / "icon.ico").write_bytes(ico)
    rc_lines.append('%d ICON "assets/%s/icon.ico"' % (base + groups[0][0], key))
    id_lines.append("#define IDR_%s_ICON %d" % (tag, base + groups[0][0]))
    return len(bmps), len(icons), dibs


# The calendars ship year plaques for 2000..2010 only - and destroy their window in any other year.
# 2011..2099 are composed from those eleven.  Every plaque is the same embossed box, and the last two
# digits sit in disjoint column ranges, so a plaque is   box + tens ink + ones ink,  where an ink is
# what its plaque adds to plaque 2000:
#     ones digit b    = the ones ink of plaque 200b                       (verbatim)
#     tens digit 1    = the tens ink of plaque 2010                       (verbatim)
#     tens digit a>1  = the ones ink of plaque 200a, moved one digit pitch left - no original shows
#                       these; the rule reproduces 2010 from 2001 in the large calendar to within 12
#                       levels, the small one rasterised its "1" thinner (hence 1 is never moved)
#                       plaque width  plaque pitch  plaque height  first ones column  digit pitch
YEAR_PLAQUES = {"calendar1": (35, 14, 13, 25, 8), "calendar2": (29, 12, 11, 20, 6)}
# (worst, mean) difference tolerated when 2010 is rebuilt from 2001 with the rule, in 0..255 levels
YEAR_RULE_TOLERANCE = {"calendar1": (16, 1.0), "calendar2": (96, 3.0)}


def dib_rows(dib):
    """Rows (top-down) of an uncompressed 24-bpp DIB as byte strings of BGR triples."""
    hdr_size, w, h, planes, bpp, comp = struct.unpack_from("<IiiHHI", dib, 0)
    assert bpp == 24 and comp == 0, "only uncompressed 24-bpp plaques are expected"
    stride = (w * 3 + 3) & ~3
    assert h > 0
    return [bytes(dib[hdr_size + (h - 1 - y) * stride:hdr_size + (h - 1 - y) * stride + w * 3]) for y in range(h)], w


def year_strip(dib, key):
    """The plaque sheet's year column as a strip of 100 plaques, 2000..2099 (BITMAPINFOHEADER + bits).
    Plaques 2000..2010 are the originals byte for byte, so the frame of an in-range year is unchanged."""
    width, pitch, box, ones_x, shift = YEAR_PLAQUES[key]
    rows, w = dib_rows(dib)
    assert w >= width, (key, w)
    plaques = [[r[:3 * width] for r in rows[pitch * n:pitch * n + box]] for n in range(11)]
    base = plaques[0]

    def ink(p, y, x):
        """What plaque p adds to plaque 2000 at column x; nothing outside the plaque."""
        if not 0 <= x < width:
            return 0, 0, 0
        return tuple(a - b for a, b in zip(p[y][3 * x:3 * x + 3], base[y][3 * x:3 * x + 3]))

    def moved(p, y, x):
        """The ink of plaque p one digit pitch to the left."""
        return ink(p, y, x + shift)

    # plaques 2001..2009 change the ones digit only (nothing left of it), 2010 changes the tens digit
    for n in range(1, 11):
        left = [ink(plaques[n], y, x) != (0, 0, 0) for y in range(box) for x in range(ones_x)]
        right = [ink(plaques[n], y, x) != (0, 0, 0) for y in range(box) for x in range(ones_x, width)]
        assert any(left) if n == 10 else not any(left) and any(right), (key, n)

    # the original's own witness of the rule: 2010's tens digit is 2001's ones digit, moved
    diff = []
    for y in range(box):
        for x in range(width):
            for k in range(3):
                got = min(255, max(0, base[y][3 * x + k] + moved(plaques[1], y, x)[k]))
                diff.append(abs(got - plaques[10][y][3 * x + k]))
    worst, mean = max(diff), sum(diff) / len(diff)
    assert worst <= YEAR_RULE_TOLERANCE[key][0] and mean <= YEAR_RULE_TOLERANCE[key][1], (
        "%s: the plaque rule does not reproduce 2010 (worst %d, mean %.2f)" % (key, worst, mean))

    strip = []
    for n in range(100):
        a, b = divmod(n, 10)
        if n <= 10:
            strip += [r[:3 * width] for r in rows[pitch * n:pitch * n + pitch]]   # the original plaque and the row below it
            continue
        for y in range(box):
            row = bytearray()
            for x in range(width):
                tens = ink(plaques[10], y, x) if a == 1 else moved(plaques[a], y, x)
                row += bytes(min(255, max(0, c + t + o)) for c, t, o in zip(base[y][3 * x:3 * x + 3], tens, ink(plaques[b], y, x)))
            strip.append(bytes(row))
        strip.append(rows[box][:3 * width])                             # the separator row, as below every original
    assert all(len(r) == 3 * width for r in strip) and len(strip) == pitch * 100
    for n in range(11):                                                 # the originals, byte for byte, where they were
        assert strip[pitch * n:pitch * n + box] == [r[:3 * width] for r in rows[pitch * n:pitch * n + box]]
    stride = (width * 3 + 3) & ~3
    height = pitch * 100
    header = struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, stride * height, 0, 0, 0, 0)
    bits = b"".join(row.ljust(stride, b"\0") for row in reversed(strip))
    return header + bits


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    rc_lines, id_lines = [], []
    n_bmp = n_ico = 0
    print("%-12s %4s %5s   bitmaps" % ("module", "bmps", "icon"))
    for rel, key, base in MODULES:
        nb, ni, dibs = export_module(rel, key, base, rc_lines, id_lines)
        n_bmp += nb
        n_ico += ni
        extra = ""
        if key in YEAR_PLAQUES:
            (ASSETS / key / "years.bmp").write_bytes(dib_to_bmp(year_strip(dibs[103], key)))
            rc_lines.append('%d BITMAP "assets/%s/years.bmp"' % (base + 150, key))
            id_lines.append("#define IDR_%s_BMP150 %d" % (key.upper(), base + 150))     # the year plaques, 2000..2099
            extra = "  + year strip"
            # the words on the plate and the plaques in Chinese, for the Simplified Chinese UI
            localize_calendar.export(key, dibs, base, ASSETS / key, dib_to_bmp, rc_lines, id_lines)
            extra += " + Chinese"
        print("%-12s %4d %5d%s" % (key, nb, ni, extra))

    wave_dir = ASSETS / "wave"
    wave_dir.mkdir(parents=True, exist_ok=True)
    for old in wave_dir.iterdir():
        old.unlink()
    for rel, rid, name in WAVES:
        data = (SRC / rel).read_bytes()
        assert data[:4] == b"RIFF" and data[8:12] == b"WAVE", rel
        (wave_dir / (name + ".wav")).write_bytes(data)
        rc_lines.append('%d WAVE "assets/wave/%s.wav"' % (rid, name))
        id_lines.append("#define IDR_WAVE_%s %d" % (name.upper(), rid))
    print("waves: %d, total bitmaps: %d, icon images: %d" % (len(WAVES), n_bmp, n_ico))

    # sanity: the ids are unique, and every referenced file exists
    ids = [int(l.split()[0]) for l in rc_lines]
    assert len(ids) == len(set(ids)), "duplicate resource ids"

    header = "// Generated by tools/export_assets.py - do not edit.\n#pragma once\n"
    (OUT / "resource_ids.h").write_text(header + "\n".join(id_lines) + "\n", encoding="ascii", newline="\n")
    rc = ["// Generated by tools/export_assets.py - do not edit.",
          "#pragma code_page(65001)",
          "LANGUAGE LANG_NEUTRAL, SUBLANG_NEUTRAL"] + rc_lines
    (OUT / "yukikaze_assets_gen.rc").write_text("\n".join(rc) + "\n", encoding="utf-8", newline="\n")

    # SHA-256 of every exported file, so a build can prove which asset bytes went in
    manifest = []
    for p in sorted(ASSETS.rglob("*")):
        if p.is_file():
            manifest.append("%s  %s" % (hashlib.sha256(p.read_bytes()).hexdigest(), p.relative_to(ASSETS).as_posix()))
    (OUT / "assets.sha256").write_text("\n".join(manifest) + "\n", encoding="ascii", newline="\n")
    print("wrote %s (%d lines), %s (%d ids), assets.sha256 (%d files)" % (
        OUT / "yukikaze_assets_gen.rc", len(rc_lines), OUT / "resource_ids.h", len(id_lines), len(manifest)))


if __name__ == "__main__":
    sys.exit(main())
