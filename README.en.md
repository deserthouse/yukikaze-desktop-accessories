# Battle Fairy Yukikaze Desktop Accessories - native remake

An **unofficial, non-commercial** remake of 《戦闘妖精雪風デスクトップアクセサリー》 (AQUA SYSTEM / BANDAI ビジュアル,
2003): one `Yukikaze.exe`, a native Win32 program that runs on modern Windows (Windows 10 / 11). It reuses the original's
bitmaps, icons and sounds one hundred per cent, and its interface comes in Japanese, Simplified Chinese and English.

> **The repository contains no original asset.** They are exported at build time from the original software you own and
> embedded in the exe - so a build is for your own use: please do not pass it on. See [Copyright and licence](#copyright-and-licence).

[中文](README.md)

## What is in it

| Accessory | Count | In one line |
|---|---|---|
| Launcher | 1 | A 150 x 58 panel of ten buttons, one press starts its accessory; a right click on the clock / calendar / calculator / photo stand buttons picks the variant |
| Analog clocks | 4 | Extra large, large, medium, small; the needles' angles are pixel-identical to the original's; alarm and "always on top" settings |
| Digital clocks | 4 | Four sizes; the flip animation is frame-identical to the original's |
| Calendars | 2 | 2000-2099, Japan's public holidays by the law of each year; the Chinese interface has a plate and month plaques in Chinese |
| Memo pad | (with the calendars) | Click a day to write a memo, kept as UTF-8 text (the original lost them); memos of the 2003 version import from the tray menu |
| Calculators | 2 | Two sizes; the look is pixel-identical to the original's, the arithmetic is done right (the original truncated division, errored on negatives, did percentages wrong) |
| Photo stands | 2 | Two sizes, three frames; JPEG / PNG / GIF / TIFF besides BMP, big pictures shrink to fit, EXIF orientation honoured |
| Mascot | 1 | The Super Sylph or the Mave chases the mouse over the desktop, tick for tick as the original flew |
| Mail checker | 1 | POP3 / IMAP over implicit TLS or STARTTLS (TLS 1.3 / 1.2); the plane flies by when mail comes; the password lives in Windows' Credential Manager |

The original's "Wallpaper Settings", "Sliding Puzzle" and "Round Puzzle" are **not in the archive** (they were only on the
CD of 2003) and have not been remade; their buttons stay on the launcher and say so when pressed.

## Running it

- **Run `Yukikaze.exe`** and you get the launcher; or start one accessory on its own: `Yukikaze.exe analog2`,
  `Yukikaze.exe --accessory calendar1`.  Names: `launcher`, `analog0`-`analog3`, `digital0`-`digital3`,
  `calendar1` / `calendar2`, `calculator1` / `calculator2`, `photostand1` / `photostand2`, `mascot`, `mailcheck`.
- One process per accessory; starting the same one again only brings the one that is open to the front.
- Drag an accessory by its picture; each has an icon in the notification area, with a menu on a right click (settings, exit...).
- **Language**: by default the first Japanese / Chinese / English entry of the system's preferred-language list; or
  `--lang ja|zh|en`; or `[general] lang=zh` in the settings file. There is no in-app language menu yet.

### Command line

| Option | What it does |
|---|---|
| `--accessory NAME` (or just the name) | which accessory to start; `launcher` by default |
| `--lang ja\|zh\|en` | the interface language |
| `--scale N/D` | a fixed scale (as `3/2`); by default the monitor's DPI |
| `--settings-dir FOLDER` | where the settings file goes |
| `--time 2026-12-09T12:34:56` | what the clocks and calendars show (for tests) |
| `--log` | writes `log-<accessory>.txt` into the settings folder |
| `--help` | a short help |

The other options (`--desktop`, `--dump`, `--show`, `--quit-after`, `--tray`, `--pos`, `--frame`) belong to the test harness.

### Settings and data

The settings file `yukikaze.ini` is the first of these that applies: the folder given with `--settings-dir` → a
`yukikaze.ini` that is already next to the exe (portable) → `%APPDATA%\YukikazeDesktop\`.

- The calendars' memos are `<settings folder>\memo\YYYYMM.txt` (UTF-8). The old `<yyyy><mm>.dat` files are never rewritten;
  they are read only when "Import" is chosen in the tray menu.
- The mail checker's password is not in the settings file but in Windows' Credential Manager.
- After the screen resolution changes, an accessory may open at its default place (the original's rule).

## Where it differs from the original

- **Original defects fixed**: the digital clocks saved their settings into the analog clock's file; the memo pad reloaded the
  file - and lost what was not saved - every time the month changed; the calculator's long list of wrong answers; the
  calendar destroyed its window for any year after 2010 and read past its grid on a click; the mascot leaked three bitmaps
  when switching plane and flew towards stack garbage in one case.
- **Added**: the three languages; high-DPI scaling; the photo stand's picture formats and EXIF; the mail checker's modern
  TLS; the calendar's years 2000-2099.
- **Deliberately not copied**: the calculator's arithmetic; the empty "dummy" level of the launcher's and the mail checker's
  menus; the mascot's undefined cases.
- Every accessory's details, evidence and choices are in [`project_status.md`](project_status.md) (in Chinese).

## Building

### What you need

1. **The original software**: unpack it to `extracted/YUKIKAZE/`, keeping the folder structure (`LAUNCHER.EXE`, `CLOCK/`,
   `CALENDAR/`...).  These files are only ever **parsed, never run**.
2. **Python 3** and the project's own virtual environment: `python -m venv .venv`, then
   `.venv/Scripts/python.exe -m pip install -r requirements.txt`.
3. **MinGW GCC (32-bit)**. This project is built with the GCC 4.9.2 that comes with CodeBlocks; no other version has been
   tried. For another installation, point the environment variable `YUKIKAZE_MINGW` at that MinGW's root folder.
4. The Chinese calendar art is drawn at build time with **SimHei**, so the machine that builds needs that font.

### Steps

```
.venv/Scripts/python.exe -I -X utf8 tools/build.py
```

The result is `build/bin/Yukikaze.exe`: 32-bit, statically linked, no runtime dependency beyond what Windows ships; the
assets are embedded as resources.

### Tests

```
.venv/Scripts/python.exe -I -X utf8 tools/test.py                       # console: the recorder's self-check, each model against recorded vectors
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py list         # the screenshot harness's cases
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py launch_exact # for instance: the pixel-for-pixel gate
```

The tests need the original files and `unicorn` (in `requirements.txt`): the originals are interpreted by Unicorn with
their API calls stubbed and recorded, as the reference to compare with - they are not run. The harness starts the program on
private desktops, so no window appears on the desktop you are working on.

## Layout

```
src/app/          the framework: command line, scaling, i18n, settings, GDI surfaces, layered windows, tray, TLS, credentials
src/accessories/  the seventeen accessories, each as a "model without a window" and a "window"
src/i18n/         strings_{ja,zh,en}.txt -> tools/gen_strings.py -> the generated UTF-16 tables
src/res/          manifest, resource script; the exported assets (not tracked, exported at build time)
tools/            build script, emulator recorder, asset export, golden vectors
tests/            console runners, golden vectors, the screenshot harness (tests/harness/shoot.py)
orig/ extracted/  the original archive and its unpacked tree (not tracked)
```

## Status

All seventeen accessories of the seven kinds are implemented. On 2026-12-10 the whole of it was run again on one build
(`Yukikaze.exe`, SHA-256 starting `30f0dc80`): the 16 console tests and the 30 cases of the screenshot harness all passed.
The gates of the digital clocks, the calendars, the calculators, the photo stands, the mascot, the mail checker and the
launcher have each been tried with a deliberate fault, to see that they report it.

**Not done yet**: acceptance by a person on a real desktop (notification-area icons and menus, real tooltips, sound, pressing
"Open" in an import dialog have only been verified as far as the log on a private desktop); a real Windows 10 machine (the
program has only run on Windows 11 10.0.28000); a real multi-monitor machine.

## Copyright and licence

- **The original assets**: bitmaps, icons, sounds and glyphs come from the 2003 software and belong to their owners.
  《戦闘妖精雪風》 and the related names are trademarks or titles of their respective owners. This project is not affiliated
  with, and not authorised by, the owners of the original.
- **The remake's code**: its licence is for the project owner to decide (there is no `LICENSE` file yet). Until then, all
  rights are reserved.
- This is a non-commercial fan work; the repository contains and distributes no original file; to build and use it, own the
  original software.

### AI-use declaration

The remake's code, tests and documentation were written with deep participation of an AI coding assistant (ZCode): from
recording the original programs' behaviour, through the models and windows, to the comparison tests and their mutation
controls, most of it came from the AI; the project's owner states the requirements, decides the plan, sets the limits and
accepts the result. Wherever something is "as the original", the evidence is behaviour recorded from the original binary
under an emulator - not an impression. Acceptance on a real desktop: see "Status" above.

### Disclaimer

This software is provided "as is", without warranty of any kind. The mail checker connects to the mail server you configure:
use it with your own account only; its credentials are kept in Windows' Credential Manager. Whatever comes of using this
software is the user's own responsibility.
