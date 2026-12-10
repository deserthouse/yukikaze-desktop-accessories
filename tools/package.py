"""Package a release: the program as just built, a short README and the licence, as one zip.

    python -I -X utf8 tools/package.py        -> build/dist/Yukikaze-Desktop-Accessories-v<version>.zip

The version is read from src/res/yukikaze.rc.  The zip comes out the same from the same files every
time (fixed timestamps, / for separators), so a package can be built again and its SHA-256 compared
with the one in the release notes.  The program must be newer than every source and asset it is built
from - a stale build is refused.

This does not build, tag, push or upload: those are steps of their own, each checked before the next.
"""
import hashlib
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "build" / "bin" / "Yukikaze.exe"
NAME = "Yukikaze-Desktop-Accessories-v%s.zip"
FIXED = (1980, 1, 1, 0, 0, 0)                   # zip's own epoch: a file's time in the package is not information

README = r"""YUKIKAZE 桌面配件重制 v{version}
YUKIKAZE Desktop Accessories Remake v{version}
================================================

[中文]
运行 Yukikaze.exe 就是启动器，点按钮启动各个配件；也可以直接启动某一个，例如：
    Yukikaze.exe analog2
界面语言默认跟随系统；要指定：Yukikaze.exe --lang zh      （ja / zh / en）
设置保存在 %APPDATA%\YukikazeDesktop\ ；把 yukikaze.ini 放在 exe 同目录则是便携模式。
启动器右下角三个灰色的按钮（壁纸设置、滑块拼图、旋转拼图）不在发行包里，没有重制。
详情与常见问题：https://github.com/deserthouse/yukikaze-desktop-accessories

[English]
Run Yukikaze.exe: that is the launcher - press a button to start an accessory. Or start one directly:
    Yukikaze.exe analog2
The interface language follows the system by default; to name one: Yukikaze.exe --lang en   (ja / zh / en)
Settings are kept in %APPDATA%\YukikazeDesktop\ ; a yukikaze.ini beside the exe makes it portable.
The three greyed buttons of the launcher (wallpaper, sliding puzzle, rounding puzzle) are not in the
package the remake was made from, and were not remade.
Details and questions: https://github.com/deserthouse/yukikaze-desktop-accessories

版权 / Copyright
- 重制的代码按 MIT 许可（见 LICENSE）。 The remake's code is under the MIT licence (see LICENSE).
- 原版的位图、图标与音效版权归其权利人所有（AQUA SYSTEM / BANDAI ビジュアル，及《戦闘妖精雪風》的版权方），
  不在 MIT 之内。本软件是非商业粉丝项目，仅供已拥有原版的用户个人使用，与版权方无任何关联。
  The original bitmaps, icons and sounds belong to their rights holders (AQUA SYSTEM / BANDAI
  Visual and the owners of Battle Fairy Yukikaze) and are not covered by the MIT licence: a
  non-commercial fan project for the personal use of those who own the original, not affiliated
  with them.
- 本软件按"现状"提供，使用风险自负。 Provided as is; use at your own risk.
"""


def version():
    """The program's version as FILEVERSION tells it: VER_MAJOR, VER_MINOR, 0, 0."""
    rc = (ROOT / "src" / "res" / "yukikaze.rc").read_text(encoding="utf-8")
    major = re.search(r"^#define VER_MAJOR (\d+)", rc, re.M)
    minor = re.search(r"^#define VER_MINOR (\d+)", rc, re.M)
    assert major and minor, "no VER_MAJOR / VER_MINOR in src/res/yukikaze.rc"
    return "%s.%s.0" % (major.group(1), minor.group(1))


def main():
    if not EXE.is_file():
        raise SystemExit("no %s: build first (tools/build.py)" % EXE)
    newest = max(p.stat().st_mtime for pattern in ("src/**/*.cpp", "src/**/*.h", "src/res/*.rc", "src/res/*.manifest",
                                                    "src/i18n/*.txt", "src/res/assets/**/*")
                 for p in ROOT.glob(pattern) if p.is_file())
    if EXE.stat().st_mtime < newest:
        raise SystemExit("%s is older than the sources: build again before packaging" % EXE)
    files = [("Yukikaze.exe", EXE.read_bytes()),
             ("README.txt", README.replace("{version}", version()).encode("utf-8-sig")),   # a BOM: older Notepads
             ("LICENSE", (ROOT / "LICENSE").read_bytes())]                                 # read UTF-8 right
    out = ROOT / "build" / "dist" / (NAME % version())
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(out), "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in files:
            info = zipfile.ZipInfo(name, FIXED)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    # read it back: every member there, whole, and as it went in
    with zipfile.ZipFile(str(out)) as z:
        assert z.testzip() is None, "the package does not read back whole"
        assert z.namelist() == [name for name, _ in files], z.namelist()
        assert all(z.read(name) == data for name, data in files), "a member did not come back as it went in"
    data = out.read_bytes()
    print("%s  %d bytes  sha256=%s  (%s)" % (out.relative_to(ROOT), len(data), hashlib.sha256(data).hexdigest(),
                                             time.strftime("%Y-%m-%d %H:%M")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
