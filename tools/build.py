"""Build the Yukikaze desktop accessories (Plan-B native Win32 rebuild).

    python -I -X utf8 tools/build.py            release build -> build/bin/Yukikaze.exe
    python -I -X utf8 tools/build.py -O0        debug build
    python -I -X utf8 tools/build.py --tests    also build + run the console tests
    python -I -X utf8 tools/build.py --probe    run the toolchain probe (tests/toolchain_probe.cpp)

Toolchain: the only native compiler on this machine, CodeBlocks MinGW GCC 4.9.2 (32-bit, tdm-1).
It is addressed through its 8.3 short path on purpose: windres spawns its C preprocessor from its
own, unquoted path, so a directory with a space in its name ("Program Files (x86)") breaks it.
Override with the YUKIKAZE_MINGW environment variable.

The art and the sounds are not in the repository.  Every build exports them from the originals under
extracted/ (never tracked) or, without those, takes them from a checkout of the assets repository,
deserthouse/yukikaze-desktop-accessories-assets - beside this folder, or where --assets or the
YUKIKAZE_ASSETS variable says - after verifying every file against the repository's manifest
(tools/export_assets.py).  From either the same program results.
"""
import argparse
import contextlib
import ctypes
import io
import hashlib
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
DEFAULT_MINGW = r"C:\Program Files (x86)\CodeBlocks\MinGW"

COMMON_DEFINES = ["-DUNICODE", "-D_UNICODE", "-DWINVER=0x0A00", "-D_WIN32_WINNT=0x0A00", "-D_WIN32_IE=0x0700"]
# -msse2 -mfpmath=sse: every x86_64 CPU has SSE2, and it gives IEEE double arithmetic regardless of
# the x87 control word.  The clock needle geometry is truncated per product and must be bit-exact.
# -mstackrealign: 32-bit Windows promises no more than 4-byte stack alignment when it calls a window
# procedure (measured on this machine: esp % 16 is 12 on some paths and 4 on others), while GCC lays
# out 16-byte-aligned SSE spill slots on the assumption of 12 - a store to one of those on the other
# path is an access violation.  Every function now realigns the stack it is given.
# -Werror=format: an argument that does not match its conversion is a warning GCC can see and a crash
# the tests only meet later (an int handed to "%s" took the mail check's runner down twice in an hour).
CXXFLAGS = ["-std=gnu++11", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Wno-unknown-pragmas",
            "-Wno-write-strings", "-Wno-missing-field-initializers", "-Werror=format", "-fno-exceptions", "-fno-rtti",
            "-msse2", "-mfpmath=sse", "-mstackrealign"] + COMMON_DEFINES
LIBS = ["-lcomctl32", "-lcomdlg32", "-lshell32", "-lgdi32", "-lwinmm", "-lmsimg32", "-luxtheme", "-lws2_32",
        "-lsecur32", "-lcrypt32", "-ladvapi32", "-lole32", "-lshlwapi", "-static-libgcc", "-static-libstdc++"]


_QUIET = False


def short_path(path):
    buf = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024):
        raise SystemExit("toolchain not found: %s" % path)
    return buf.value


def toolchain():
    mingw = os.environ.get("YUKIKAZE_MINGW") or DEFAULT_MINGW
    if not Path(mingw, "bin", "g++.exe").exists():
        raise SystemExit("g++ not found under %s (set YUKIKAZE_MINGW)" % mingw)
    short = short_path(mingw)
    return short.replace("\\", "/") + "/bin", short.replace("\\", "/") + "/include", mingw


def run(cmd, cwd=None, env=None):
    proc = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = proc.stdout.decode("utf-8", "replace").strip()
    if out:
        print(out)
    return proc.returncode


def build_res(bin_dir, inc_dir, obj_dir, verbose, assets=None):
    sys.path.insert(0, str(ROOT / "tools"))
    import export_assets
    import gen_strings
    if _QUIET:
        with contextlib.redirect_stdout(io.StringIO()):
            export_assets.provide(assets)
            gen_strings.main()
    else:
        print(export_assets.provide(assets))
        gen_strings.main()
    res_rc = ROOT / "src" / "res" / "yukikaze.rc"
    out = obj_dir / "yukikaze.res"
    cmd = [bin_dir + "/windres.exe", "-I", inc_dir, "-I", str(ROOT / "src" / "res"), "-O", "coff", "-o", str(out), str(res_rc)]
    if run(cmd) != 0 or not out.exists():
        raise SystemExit("windres failed")
    if verbose:
        print("windres ok:", out.stat().st_size, "bytes")
    return out


# set by main(): the compiler finds its assembler / linker only through PATH
COMPILE_ENV = None


def compile_one(src, obj, bin_dir, opt, verbose):
    cmd = [bin_dir + "/g++.exe", "-c", opt] + CXXFLAGS + ["-I", str(ROOT / "src"), "-o", str(obj), str(src)]
    proc = subprocess.run(cmd, env=COMPILE_ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = proc.stdout.decode("utf-8", "replace").strip()
    return src.name, obj, proc.returncode, out


def link(bin_dir, objs, out, gui, extra=(), env=None):
    cmd = [bin_dir + "/g++.exe", "-o", str(out)] + [str(o) for o in objs] + list(LIBS) + list(extra)
    if gui:
        cmd += ["-mwindows"]
    return run(cmd, env=env)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-O", default="-O2", help="-O0 for a debug build")
    ap.add_argument("--tests", action="store_true", help="build and run the console tests")
    ap.add_argument("--probe", action="store_true", help="run the toolchain probe instead of building")
    ap.add_argument("--no-link", action="store_true", help="compile only (syntax check)")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("-q", "--quiet", action="store_true", help="only the result line / errors")
    ap.add_argument("--assets", metavar="DIR",
                    help="take the art and the sounds from DIR, a checkout of the assets repository "
                         "(the default: the originals under extracted/ if they are at hand, else a checkout "
                         "beside this folder)")
    args = ap.parse_args()
    global _QUIET
    _QUIET = args.quiet

    bin_dir, inc_dir, mingw_long = toolchain()
    # windres resolves "assets/..." relative to its include path; g++ needs nothing else on PATH
    env = dict(os.environ)
    env["PATH"] = bin_dir.replace("/", "\\") + ";" + env.get("PATH", "")
    global COMPILE_ENV
    COMPILE_ENV = env
    os.makedirs(BUILD, exist_ok=True)

    if args.probe:
        sys.path.insert(0, str(ROOT / "tests"))
        import make_probe_assets
        probe_dir = BUILD / "probe"
        make_probe_assets.make_assets(probe_dir)
        import shutil
        for name in ("toolchain_probe.rc", "toolchain_probe.manifest"):
            shutil.copy(ROOT / "tests" / name, probe_dir / name)
        rc = run([bin_dir + "/windres.exe", "-I", inc_dir, "-I", str(probe_dir), "-O", "coff", "-o",
                  str(probe_dir / "probe.res"), str(probe_dir / "toolchain_probe.rc")])
        exe = probe_dir / "toolchain_probe.exe"
        rc |= link(bin_dir, [ROOT / "tests" / "toolchain_probe.cpp", probe_dir / "probe.res"], exe, gui=False,
                   extra=["-O1", "-Wno-unused-function"])
        if rc == 0:
            rc = run([str(exe)])
        print("probe exit code:", rc)
        return rc

    t0 = time.time()
    obj_dir = BUILD / "obj"
    if obj_dir.exists():
        for old in obj_dir.iterdir():
            if old.is_file():
                old.unlink()
    obj_dir.mkdir(parents=True, exist_ok=True)
    res = build_res(bin_dir, inc_dir, obj_dir, args.verbose, args.assets)

    sources = sorted((ROOT / "src").rglob("*.cpp"))
    objs, failed = [], False
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = []
        for src in sources:
            rel = src.relative_to(ROOT / "src").with_suffix(".o")
            obj = obj_dir / rel
            obj.parent.mkdir(parents=True, exist_ok=True)
            futures.append(pool.submit(compile_one, src, obj, bin_dir, args.O, args.verbose))
        for name, obj, rc, out in (f.result() for f in futures):
            if rc != 0:
                failed = True
                print("FAILED %s\n%s" % (name, out))
            elif out and args.verbose:
                print("%s: %s" % (name, out))
            else:
                objs.append(obj)
    if failed:
        raise SystemExit("compile failed")
    if args.no_link:
        print("compiled %d objects in %.1fs" % (len(objs), time.time() - t0))
        return 0

    out_dir = BUILD / "bin"
    out_dir.mkdir(parents=True, exist_ok=True)
    exe = out_dir / "Yukikaze.exe"
    if link(bin_dir, objs + [res], exe, gui=True, env=env) != 0 or not exe.exists():
        raise SystemExit("link failed")
    data = exe.read_bytes()
    print("built %s  %.1f KiB  sha256=%s  (%d sources, %.1fs)" % (
        exe.relative_to(ROOT), len(data) / 1024.0, hashlib.sha256(data).hexdigest(), len(objs), time.time() - t0))

    if args.tests:
        return subprocess.call([sys.executable, "-I", "-X", "utf8", str(ROOT / "tools" / "test.py")])
    return 0


if __name__ == "__main__":
    sys.exit(main())
