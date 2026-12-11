<div align="center">

[简体中文](README.md) · [English](README.en.md)

<img src="docs/img/logo.png" width="150" alt="YUKIKAZE"/>

# YUKIKAZE Desktop Accessories Remake

[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-green.svg)](#-install-and-use)
[![Release](https://img.shields.io/github/v/release/deserthouse/yukikaze-desktop-accessories?include_prereleases&color=yellow)](https://github.com/deserthouse/yukikaze-desktop-accessories/releases)

<sub>Seven kinds, seventeen accessories · the original art and sounds · Japanese / Chinese / English · modern TLS</sub>

</div>

<br/>

> **The YUKIKAZE desktop accessories remake** is an unofficial native remake of the 2003 《戦闘妖精雪風デスクトップアクセサリー》 (Battle Fairy Yukikaze Desktop Accessory): one `Yukikaze.exe` carries all seven kinds and seventeen accessories, reuses the original bitmaps, icons and sounds in full, speaks Japanese, Simplified Chinese and English, and checks mail over modern TLS.
>
> 🧩 The original art, the sounds and the disassembly listings are in the companion repository [yukikaze-desktop-accessories-assets](https://github.com/deserthouse/yukikaze-desktop-accessories-assets). This repository holds the remake's code only - a build takes its assets from there, or from your own copy of the original.

## ✨ Features

| Accessory | How many | In a word |
|---|---|---|
| Launcher | 1 | A 150×58 panel with ten buttons, one press starts the matching accessory; a right click on the clock / calendar / calculator / photo stand buttons chooses the variant |
| Analog clocks | 4 | Extra large / large / medium / small, their needles pixel for pixel where the original had them; an alarm and an always-on-top setting |
| Digital clocks | 4 | Four sizes, their flaps flipping frame for frame as the original's did |
| Calendars | 2 | 2000–2099, Japan's public holidays as the law of each year had them; the Chinese interface has its plate and month plaques in Chinese |
| Memo pad | with each calendar | Click a day to write a memo, kept as UTF-8 text; the original's memo files can be imported from the tray menu |
| Calculators | 2 | Two sizes; the face pixel for pixel the original's, the arithmetic done right |
| Photo stands | 2 | Two sizes, three frames; BMP / JPEG / PNG / GIF / TIFF, big pictures scaled into the opening, EXIF orientation honoured |
| Mascot | 1 | The Super Sylph or the Mave flying over the desktop, tick for tick as the original flew |
| Mail checker | 1 | POP3 / IMAP over implicit TLS or STARTTLS (TLS 1.3 / 1.2); the plane flies by when mail comes; the password is kept in Windows Credential Manager |

- **Three languages**: Japanese / Simplified Chinese / English - the system's preferred one by default, or one you name
- **Modern Windows**: high DPI (scaled per monitor), TLS 1.3, today's picture formats
- **A batch of the original's defects fixed**: the digital clock that could not save its own settings, the memo pad that lost a month's notes, the calculator's wrong sums, the calendar that destroyed its window in any year after 2010, the mascot's leaked bitmaps
- **Looks and behaviour have a benchmark**: the needles, the flaps, the calendar's grid, the calculator's keys, the photo stand's frame, the flights of the mascot and the mail checker are all compared - pixel by pixel, tick by tick - with what was recorded from the original programs (see [for developers](#-for-developers))

## 📸 Preview

The eight clocks (analog: extra large / large / medium / small; digital: four sizes; at 150 %):

<img src="docs/screenshots/clocks.png" width="880" alt="Four analog clocks and four digital clocks"/>

The other nine accessories, Simplified Chinese interface:

<img src="docs/screenshots/desk_zh.png" width="880" alt="Two calendars with the memo pad, two calculators, the launcher, two photo stands, the mascot and the mail checker, in Chinese"/>

<details>
<summary>Japanese and English screenshots</summary>

<img src="docs/screenshots/desk_ja.png" width="880" alt="The nine accessories with the Japanese interface"/>

<img src="docs/screenshots/desk_en.png" width="880" alt="The nine accessories with the English interface"/>

</details>

The calendar and the clock's and the mail checker's settings dialogs in the three languages (top: Japanese, middle: Simplified Chinese, bottom: English):

<img src="docs/screenshots/languages.png" width="440" alt="The calendar and two settings dialogs in three languages"/>

## 🚀 Install and use

**[📥 Download the latest release](https://github.com/deserthouse/yukikaze-desktop-accessories/releases)**

1. Download `Yukikaze-Desktop-Accessories-v2.0.0.zip` and unpack it into any folder
2. Run `Yukikaze.exe` - that is the launcher; press a button to start an accessory. Or start one directly, as in `Yukikaze.exe analog2`
3. There is nothing to install: delete the folder and it is gone. Settings live in `%APPDATA%\YukikazeDesktop\` (put a `yukikaze.ini` beside the exe for a portable install)

> The package is one 32-bit, statically linked `Yukikaze.exe` with no runtime dependencies beyond what Windows ships, the original art embedded in it.
> The program is not digitally signed, so Windows may say "unknown publisher" the first time.

### Using it

- **One accessory, one process.** Starting the same accessory again only brings the one that is open to the front.
- Drag an accessory by its picture to move it; each has its own notification-area icon with a menu (settings, exit, ...).
- **Interface language**: by default the first Japanese, Chinese or English entry in the system's preferred languages; or `--lang ja|zh|en`, or `[general] lang=zh` in the settings file. There is no in-app language menu yet.
- **Accessory names**: `launcher`, `analog0`–`analog3`, `digital0`–`digital3`, `calendar1` / `calendar2`, `calculator1` / `calculator2`, `photostand1` / `photostand2`, `mascot`, `mailcheck`.

| Command line | What it does |
|---|---|
| `--accessory name` (or just the name) | Which accessory to start; `launcher` by default |
| `--lang ja\|zh\|en` | The interface language |
| `--scale N/D` | A fixed scale (as `3/2`); by default each monitor's DPI |
| `--settings-dir folder` | Where the settings file lives |
| `--time 2026-12-09T12:34:56` | Have the clocks and the calendar show that moment (for tests) |
| `--log` | Write `log-<accessory>.txt` in the settings folder |
| `--help` | A short help |

**Settings and data**: the settings file `yukikaze.ini` is taken, in order, from the folder `--settings-dir` names → a `yukikaze.ini` that is already beside the exe → `%APPDATA%\YukikazeDesktop\`. The calendar's memos are in `<settings folder>\memo\YYYYMM.txt` (UTF-8). The mail checker's password is not in any file: it is in Windows Credential Manager.

## ❓ Questions

**Three buttons in the launcher's corner are greyed out?**
Those are the original's wallpaper, sliding puzzle and rounding puzzle accessories. They are not in the release the remake was made from (the installer's manifest lists them, but the files were only on the original CD), so they were not remade: their buttons are grey and do nothing.

**The mail checker cannot get into Gmail or Outlook?**
They no longer take an ordinary password: create an application-specific password in the account's settings and enter that. OAuth2 is not supported, and the checker does not go through a proxy.

**What years does the calendar cover?**
2000–2099. The original ships plaques for 2000–2010 only and closes its window in any later year.

**Can the original's data come along?**
Yes. The original's `<yyyy><mm>.dat` memos and its `mailsave.dat` are read by each tray menu's import; the files themselves are neither changed nor deleted.

**What is different from the original?**
The [changelog](CHANGELOG.md) has all of it: the defects fixed, what was added, and the original's behaviour that was deliberately not copied.

## 🔧 For developers

### Technical details

| Layer | What |
|---|---|
| Program | One `Yukikaze.exe` (Win32 C/C++, `-mwindows`); `--accessory <name>`, one process per accessory |
| Toolchain | MinGW GCC 4.9.2 (32-bit), statically linked; `tools/build.py` builds everything |
| Assets | Exported and embedded as resources at build time; without the original they come from the companion repository, every file checked against its SHA-256 |
| Interface | Layered windows (per-pixel alpha) scaled to each monitor's DPI; dialog templates built in code, every word in the three languages' string tables |
| Mail | SChannel (TLS 1.3 / 1.2), POP3 / IMAP / STARTTLS sessions written here, credentials in Windows Credential Manager |
| Verification | The original programs are interpreted by Unicorn with their API calls stubbed, and what they draw and do is recorded as the benchmark; models and windows are compared with it item by item |

### Building from the source

```
git clone https://github.com/deserthouse/yukikaze-desktop-accessories.git
cd yukikaze-desktop-accessories
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -I -X utf8 tools/build.py        # -> build/bin/Yukikaze.exe
```

You need **MinGW GCC (32-bit)**: this project is built with the GCC 4.9.2 that comes with CodeBlocks, and no other version has been tried; if yours is elsewhere, point the `YUKIKAZE_MINGW` variable at that MinGW's root folder.

The assets come one of two ways, and the build finds them by itself:

1. **The original software**, unpacked into `extracted/YUKIKAZE/` (keep the layout: `LAUNCHER.EXE`, `CLOCK/`, `CALENDAR/`, ...). These files are only ever *parsed*, never executed. The Chinese calendar art is drawn at build time with SimHei, so the build machine needs that font.
2. Or clone the companion repository beside this one: `git clone https://github.com/deserthouse/yukikaze-desktop-accessories-assets.git`. The build checks every file of it against its `assets.sha256`; neither the original nor SimHei is needed then.

Both ways build the same exe, byte for byte.

### Tests

```
.venv/Scripts/python.exe -I -X utf8 tools/test.py                       # console: the recorder's self-check + every model against the recorded vectors
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py list         # the screenshot harness's cases
.venv/Scripts/python.exe -I -X utf8 tests/harness/shoot.py calc_exact   # e.g. a pixel-for-pixel comparison
```

The tests need the original files and `unicorn` (in `requirements.txt`): the benchmark was recorded from the original programs with an emulator; the programs themselves are never run. The harness starts the remake on private desktops, so no window ever appears on the desktop you are working at. The README's pictures are made by `shoot.py readme_shots`.

### Known limits

- Nothing here was accepted item by item: the maintainer tried it (2026-12-12) and found it "basically working"; the notification-area icons and menus, a tooltip really popping up, the sounds, the "Open" click in an import dialog were verified by automation on a private desktop down to the log only
- It has only been run on Windows 11 (10.0.28000); neither Windows 10 nor multiple monitors were tried on real hardware
- There is no in-app language menu

The decisions, their grounds and every accessory's essentials are in [`project_status.md`](project_status.md) (in Chinese).

<a name="-ai-使用声明"></a>

## 🤖 AI statement

This project contains nothing made by a human. Most of the code, the tests and the documentation was done by AI (ZCode / GLM); the maintainer set the requirements, chose the approach and accepted the work. Wherever something is "as the original did it", the grounds are behaviour recorded from the original programs with an emulator - not an impression.

## 📄 Copyright

- The original bitmaps, icons, sounds and glyphs: 《戦闘妖精雪風デスクトップアクセサリー》 belongs to its rights holders (AQUA SYSTEM / BANDAI ビジュアル and the owners of 《戦闘妖精雪風》); the screenshots are quoted for documentation
- The remake's code is under the MIT licence, the full text in [LICENSE](LICENSE); **the original assets are not covered by it**
- A non-commercial fan project, for the personal use of those who own the original
- 《戦闘妖精雪風》 and the related names belong to their respective owners; this repository is not affiliated with them in any way
- If you are a rights holder and find that this repository infringes on your rights, please get in touch and it will be taken down

## ⚠️ Disclaimer

- This software is provided "as is", without warranty of any kind, express or implied
- The mail checker connects to the mail server you configure: use it with your own accounts only
- The maintainer is not liable for any direct or indirect loss arising from the use of this software
- Using this software means you have read and agree to the above
