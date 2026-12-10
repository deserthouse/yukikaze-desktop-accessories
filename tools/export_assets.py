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
    src/res/assets.sha256                              every file of the above, with its hash
    src/res/yukikaze_assets_gen.rc                     src/res/resource_ids.h

Where a build gets them (provide - tools/build.py calls it before windres):
    1. the originals under extracted/: exported as above, on every build;
    2. without them, a checkout of the assets repository (deserthouse/yukikaze-desktop-accessories-assets):
       the folder that build.py --assets or YUKIKAZE_ASSETS names, else one beside this project - every
       file verified against the repository's assets.sha256, then copied to src/res/assets/;
    3. without either the build stops and says so.
The resource script and the id header are written from the files that are there, whichever way they
came; when the originals were exported, what the files amount to is checked against what the EXEs'
own resource trees hold.

Run with:  python -I -X utf8 tools/export_assets.py                   what the build does
           python -I -X utf8 tools/export_assets.py --assets DIR     ... from that checkout of the assets repository
           python -I -X utf8 tools/export_assets.py --publish DIR   fill DIR, a checkout of the assets repository, with
                                                                    what the originals export to (they must be at hand)
"""
import argparse
import hashlib
import os
import re
import shutil
import struct
import sys
from pathlib import Path, PurePosixPath

import pefile

# run as a script with -I, this folder is not on sys.path by itself (it holds our tools only)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import localize_calendar

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "extracted" / "YUKIKAZE"
OUT = ROOT / "src" / "res"
ASSETS = OUT / "assets"
MANIFEST = OUT / "assets.sha256"
ASSETS_REPO = "yukikaze-desktop-accessories-assets"
ASSETS_REPO_URL = "https://github.com/deserthouse/" + ASSETS_REPO
YEAR_ID = 150                                     # the calendars' year strip, an id the originals leave free
CHINESE_IDS = (101 + localize_calendar.CHINESE_ID, 103 + localize_calendar.CHINESE_ID)   # the plate, the plaque sheet

# (exe under SRC, module key, id base, the id of its one icon group in the original)
MODULES = [
    ("LAUNCHER.EXE", "launcher", 1000, 108),
    ("CLOCK/ANALOG0.EXE", "analog0", 2000, 110),
    ("CLOCK/ANALOG1.EXE", "analog1", 2100, 110),
    ("CLOCK/ANALOG2.EXE", "analog2", 2200, 110),
    ("CLOCK/ANALOG3.EXE", "analog3", 2300, 110),
    ("CLOCK/DIGITAL0.EXE", "digital0", 3000, 120),
    ("CLOCK/DIGITAL1.EXE", "digital1", 3100, 120),
    ("CLOCK/DIGITAL2.EXE", "digital2", 3200, 119),
    ("CLOCK/DIGITAL3.EXE", "digital3", 3300, 119),
    ("CALCULATOR/CALCULATOR1.EXE", "calculator1", 4000, 108),
    ("CALCULATOR/CALCULATOR2.EXE", "calculator2", 4100, 108),
    ("CALENDAR/CALENDAR1.EXE", "calendar1", 5000, 109),
    ("CALENDAR/CALENDAR2.EXE", "calendar2", 5100, 109),
    ("PHOTOSTAND/PHOTOSTAND1.EXE", "photostand1", 6000, 107),
    ("PHOTOSTAND/PHOTOSTAND2.EXE", "photostand2", 6100, 107),
    ("MASCOT/MASCOT.EXE", "mascot", 7000, 150),
    ("MAILCHECK/MAILCHECK.EXE", "mailcheck", 8000, 140),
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


# ------------------------------------------------------------------ one resource, as the index states it
def add_bitmap(key, base, rid, rc_lines, id_lines):
    rc_lines.append('%d BITMAP "assets/%s/bmp%d.bmp"' % (base + rid, key, rid))
    id_lines.append("#define IDR_%s_BMP%d %d" % (key.upper(), rid, base + rid))


def add_years(key, base, rc_lines, id_lines):
    rc_lines.append('%d BITMAP "assets/%s/years.bmp"' % (base + YEAR_ID, key))
    id_lines.append("#define IDR_%s_BMP%d %d" % (key.upper(), YEAR_ID, base + YEAR_ID))


def add_icon(key, base, icon_id, rc_lines, id_lines):
    rc_lines.append('%d ICON "assets/%s/icon.ico"' % (base + icon_id, key))
    id_lines.append("#define IDR_%s_ICON %d" % (key.upper(), base + icon_id))


def add_wave(rid, name, rc_lines, id_lines):
    rc_lines.append('%d WAVE "assets/wave/%s.wav"' % (rid, name))
    id_lines.append("#define IDR_WAVE_%s %d" % (name.upper(), rid))


# ------------------------------------------------------------------ from the originals
def export_module(rel, key, base, icon_id, rc_lines, id_lines):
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

    dibs = dict(bmps)
    for rid, dib in sorted(bmps):
        if not (100 <= rid <= 199):
            raise SystemExit("%s: bitmap id %d does not fit its slot" % (rel, rid))
        (out_dir / ("bmp%d.bmp" % rid)).write_bytes(dib_to_bmp(dib))
        add_bitmap(key, base, rid, rc_lines, id_lines)
    assert len(groups) == 1, "%s: expected exactly one icon group, found %d" % (rel, len(groups))
    # the index written from the files names this id out of MODULES: the original must agree
    assert groups[0][0] == icon_id, "%s: its icon group is id %d, MODULES says %d" % (rel, groups[0][0], icon_id)
    (out_dir / "icon.ico").write_bytes(icon_from_group(groups[0][1], icons))
    add_icon(key, base, icon_id, rc_lines, id_lines)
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


def export_all():
    """From the originals: every file of ASSETS as the module's docstring lists them.
    -> (resource script lines, id header lines) as the EXEs' own resource trees give them."""
    if not (SRC / MODULES[0][0]).is_file():
        raise SystemExit("the originals are not at hand (%s)" % SRC)
    ASSETS.mkdir(parents=True, exist_ok=True)
    rc_lines, id_lines = [], []
    n_bmp = n_ico = 0
    print("%-12s %4s %5s   bitmaps" % ("module", "bmps", "icon"))
    for rel, key, base, icon_id in MODULES:
        nb, ni, dibs = export_module(rel, key, base, icon_id, rc_lines, id_lines)
        n_bmp += nb
        n_ico += ni
        extra = ""
        if key in YEAR_PLAQUES:
            (ASSETS / key / "years.bmp").write_bytes(dib_to_bmp(year_strip(dibs[103], key)))
            add_years(key, base, rc_lines, id_lines)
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
        add_wave(rid, name, rc_lines, id_lines)
    print("waves: %d, total bitmaps: %d, icon images: %d" % (len(WAVES), n_bmp, n_ico))
    return rc_lines, id_lines


# ------------------------------------------------------------------ from the files
def module_bitmaps(key):
    """-> (own ids, Chinese ids, has icon.ico, has years.bmp) of ASSETS/<key>.  Every file there must be
    accounted for - one of the original's bitmaps (100..199), a calendar's two with the words in Chinese,
    the icon, or a calendar's year strip: a build is not to take a file it cannot name."""
    own, chinese, icon, years = [], [], False, False
    folder = ASSETS / key
    for p in sorted(folder.iterdir()):
        m = re.fullmatch(r"bmp(\d+)\.bmp", p.name)
        if p.is_file() and m:
            rid = int(m.group(1))
            if 100 <= rid < 200:
                own.append(rid)
            elif key in YEAR_PLAQUES and rid in CHINESE_IDS:
                chinese.append(rid)
            else:
                raise SystemExit("%s: bmp%d.bmp is not one of this module's bitmaps" % (folder, rid))
        elif p.is_file() and p.name == "icon.ico":
            icon = True
        elif p.is_file() and p.name == "years.bmp" and key in YEAR_PLAQUES:
            years = True
        else:
            raise SystemExit("%s: %s is not one of a module's asset files" % (folder, p.name))
    return sorted(own), sorted(chinese), icon, years


def index_from_files():
    """(resource script lines, id header lines) that the files in ASSETS amount to - all a build needs
    once they are there, be they exported or taken from the assets repository.  In the export's order:
    a module's own bitmaps, its icon, its year strip, its Chinese calendar art; then the waves."""
    rc_lines, id_lines = [], []
    for rel, key, base, icon_id in MODULES:
        own, chinese, icon, years = module_bitmaps(key)
        calendar = key in YEAR_PLAQUES
        if not icon:
            raise SystemExit("%s: no icon.ico" % (ASSETS / key))
        if years != calendar or (calendar and len(chinese) != len(CHINESE_IDS)):
            raise SystemExit("%s: %s" % (ASSETS / key, "a calendar's files are not all there (years.bmp, bmp301.bmp, bmp303.bmp)"
                                         if calendar else "has a year strip, and it is no calendar"))
        for rid in own:
            add_bitmap(key, base, rid, rc_lines, id_lines)
        add_icon(key, base, icon_id, rc_lines, id_lines)
        if calendar:
            add_years(key, base, rc_lines, id_lines)
        for rid in chinese:
            add_bitmap(key, base, rid, rc_lines, id_lines)
    wave_dir = ASSETS / "wave"
    names = sorted(p.name for p in wave_dir.iterdir()) if wave_dir.is_dir() else []
    if names != sorted(name + ".wav" for _, _, name in WAVES):
        raise SystemExit("%s: not exactly the waves the originals have (%s)" % (wave_dir, ", ".join(names) or "empty"))
    for rel, rid, name in WAVES:
        add_wave(rid, name, rc_lines, id_lines)
    return rc_lines, id_lines


def write_index(rc_lines, id_lines):
    ids = [int(line.split()[0]) for line in rc_lines]
    assert len(ids) == len(set(ids)), "duplicate resource ids"
    header = "// Generated by tools/export_assets.py - do not edit.\n#pragma once\n"
    (OUT / "resource_ids.h").write_text(header + "\n".join(id_lines) + "\n", encoding="ascii", newline="\n")
    rc = ["// Generated by tools/export_assets.py - do not edit.",
          "#pragma code_page(65001)",
          "LANGUAGE LANG_NEUTRAL, SUBLANG_NEUTRAL"] + rc_lines
    (OUT / "yukikaze_assets_gen.rc").write_text("\n".join(rc) + "\n", encoding="utf-8", newline="\n")


def manifest_lines():
    """SHA-256 of every file of ASSETS, by path: the build's proof of which asset bytes went in, and
    what a copy of them in the assets repository is verified against."""
    lines = []
    for p in sorted(ASSETS.rglob("*")):
        if p.is_file():
            lines.append("%s  %s" % (hashlib.sha256(p.read_bytes()).hexdigest(), p.relative_to(ASSETS).as_posix()))
    return lines


def inside(base, rel):
    """The file a manifest line names (a relative path, / for separators), under base and nowhere
    else: a manifest is data from another repository."""
    pure = PurePosixPath(rel)
    if not rel or pure.is_absolute() or any(part in ("", ".", "..") or "\\" in part or ":" in part for part in pure.parts):
        raise SystemExit("%s names no file inside the repository: %r" % (MANIFEST.name, rel))
    return base.joinpath(*pure.parts)


def verify(folder):
    """A checkout of the assets repository against its own manifest: every listed file there with that
    hash, and no file that is not listed.  -> the manifest's lines.  Stops (SystemExit) at the first
    difference; touches nothing."""
    manifest = folder / MANIFEST.name
    assets = folder / "assets"
    lines = []
    for n, line in enumerate(manifest.read_text(encoding="ascii").splitlines(), 1):
        digest, sep, rel = line.partition("  ")
        if not sep or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SystemExit("%s, line %d: not '<sha256>  <path>': %r" % (manifest, n, line))
        path = inside(assets, rel)
        if not path.is_file():
            raise SystemExit("%s: %s is in its manifest and not in its assets folder" % (folder, rel))
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit("%s: %s is not what its manifest says (sha256 %s...)" % (folder, rel, digest[:12]))
        lines.append(line)
    if not lines:
        raise SystemExit("%s: its manifest is empty" % folder)
    listed = set(line.partition("  ")[2] for line in lines)
    if len(listed) != len(lines):
        raise SystemExit("%s: a file is listed twice" % manifest)
    extra = sorted(p.relative_to(assets).as_posix() for p in assets.rglob("*")
                   if p.is_file() and p.relative_to(assets).as_posix() not in listed)
    if extra:
        raise SystemExit("%s: in its assets folder and not in its manifest: %s" % (folder, ", ".join(extra[:5])))
    return lines


def take_from_repo(folder):
    """Copy the assets repository's files into ASSETS, what was there going - only once every one of
    them has been verified against the repository's manifest, and checked again once copied."""
    lines = verify(folder)
    if ASSETS.exists():
        shutil.rmtree(ASSETS)
    shutil.copytree(folder / "assets", ASSETS)
    if manifest_lines() != lines:
        raise SystemExit("%s: its files did not copy faithfully" % folder)
    return len(lines)


def repository_folder():
    """A checkout of the assets repository, if one is where the build looks for it: the folder that
    YUKIKAZE_ASSETS names, else one beside this project with the repository's name."""
    named = os.environ.get("YUKIKAZE_ASSETS")
    for folder in ([Path(named)] if named else []) + [ROOT.parent / ASSETS_REPO]:
        if (folder / MANIFEST.name).is_file():
            return folder
    return None


def source(explicit=None, originals=SRC):
    """(what, folder): where the build takes its assets from - "originals", "repository", or
    (None, None) when neither is at hand."""
    if explicit is not None:
        folder = Path(explicit)
        if not (folder / MANIFEST.name).is_file():
            raise SystemExit("%s: no %s in it, so not a checkout of %s" % (folder, MANIFEST.name, ASSETS_REPO_URL))
        return "repository", folder
    if (originals / MODULES[0][0]).is_file():
        return "originals", originals
    folder = repository_folder()
    return ("repository", folder) if folder else (None, None)


NO_ASSETS = ("no assets to build from: neither the originals (extracted/YUKIKAZE) nor a checkout of the assets "
             "repository is at hand.\n  Clone %s beside this folder, or name its folder with YUKIKAZE_ASSETS "
             "or build.py --assets DIR." % ASSETS_REPO_URL)


def provide(explicit=None, originals=SRC):
    """Makes what the build needs of the assets - the files of ASSETS, the manifest beside them and
    the resource script + id header - from wherever they can come (the module's docstring).
    -> one line saying where they came from."""
    kind, where = source(explicit, originals)
    if kind == "originals":
        discovered = export_all()
        from_files = index_from_files()
        if from_files != discovered:
            first = next((i for i, (a, b) in enumerate(zip(from_files[0] + from_files[1], discovered[0] + discovered[1]))
                          if a != b), min(len(from_files[0]) + len(from_files[1]), len(discovered[0]) + len(discovered[1])))
            raise SystemExit("the index read from the exported files is not the one read from the originals' "
                             "resources; first difference at line %d" % first)
        note = "exported from the originals"
    elif kind == "repository":
        count = take_from_repo(where)
        discovered = index_from_files()
        note = "%d files taken from the assets repository (%s), each verified against its manifest" % (count, where)
    else:
        raise SystemExit(NO_ASSETS)
    write_index(*discovered)
    lines = manifest_lines()
    MANIFEST.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    print("wrote %s (%d lines), %s (%d ids), %s (%d files)" % (
        OUT / "yukikaze_assets_gen.rc", len(discovered[0]), OUT / "resource_ids.h", len(discovered[1]),
        MANIFEST, len(lines)))
    return "assets: " + note


def publish(folder):
    """Fill a checkout of the assets repository with what the originals export to - the files of ASSETS
    and the manifest - for committing and pushing.  Only from the originals: a copy of a copy is not
    what that repository is for."""
    if source(None)[0] != "originals":
        raise SystemExit("the originals are not at hand (%s): the assets repository is filled from them, "
                         "not from a copy of itself" % SRC)
    provide(None)
    dest = Path(folder)
    dest.mkdir(parents=True, exist_ok=True)
    if (dest / "assets").exists():
        shutil.rmtree(dest / "assets")
    shutil.copytree(ASSETS, dest / "assets")
    shutil.copyfile(MANIFEST, dest / MANIFEST.name)
    print("published to %s: assets/ and %s" % (dest, MANIFEST.name))


def main(argv=None):
    ap = argparse.ArgumentParser(description="the build's assets: from the originals or from the assets repository")
    ap.add_argument("--assets", metavar="DIR", help="take them from DIR, a checkout of the assets repository")
    ap.add_argument("--publish", metavar="DIR", help="export from the originals and fill DIR, a checkout of the "
                                                    "assets repository, with the result")
    args = ap.parse_args(argv)
    if args.publish:
        publish(args.publish)
    else:
        print(provide(args.assets))
    return 0


if __name__ == "__main__":
    sys.exit(main())
