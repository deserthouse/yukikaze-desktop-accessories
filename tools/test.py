"""Console tests of the rebuild.  No window is opened here (visual checks live in tests/harness/);
what runs is compared against vectors recorded from the ORIGINAL binaries.

    python -I -X utf8 tools/test.py             everything
    python -I -X utf8 tools/test.py golden      one group

Exit code = number of failed tests.  Tests whose inputs are absent are reported as SKIP, not PASS.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build

OUT = ROOT / "build" / "tests"


def toolchain_env():
    bin_dir, inc_dir, _ = build.toolchain()
    env = dict(os.environ)
    env["PATH"] = bin_dir.replace("/", "\\") + ";" + env.get("PATH", "")
    return bin_dir, inc_dir, env


def run(cmd, env=None):
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return proc.returncode, proc.stdout.decode("utf-8", "replace").strip()


def console_exe(bin_dir, env, name, sources, libs=()):
    """Builds a console test executable from the listed project sources; returns its path or (rc, out)."""
    OUT.mkdir(parents=True, exist_ok=True)
    exe = OUT / (name + ".exe")
    newest = max((ROOT / s).stat().st_mtime for s in sources)
    if exe.exists() and exe.stat().st_mtime >= newest:
        return exe
    cmd = [bin_dir + "/g++.exe", "-O2", "-o", str(exe)] + build.CXXFLAGS + ["-I", str(ROOT / "src")] + \
          [str(ROOT / s) for s in sources] + list(libs)
    rc, out = run(cmd, env)
    return exe if rc == 0 else (rc, out)


# ------------------------------------------------------------------ tests
def originals_available():
    return (ROOT / "extracted" / "YUKIKAZE" / "CLOCK" / "ANALOG0.EXE").exists()


def unicorn_available():
    try:
        import unicorn  # noqa: F401
        return True
    except ImportError:
        return False


def test_emu_selftest():
    """Positive control of the emulator oracle: real x86/x87 code, the EXE's own __ftol, the needle
    geometry at a few times.  Proves the recorder is trustworthy before its vectors are used."""
    if not originals_available() or not unicorn_available():
        return "SKIP", "originals or unicorn not available"
    rc, out = run([sys.executable, "-I", "-X", "utf8", str(ROOT / "tests" / "emu_selftest.py")])
    return ("PASS" if rc == 0 else "FAIL"), out


def test_golden_analog():
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "analog_golden_runner",
                        ["tests/analog_golden_runner.cpp", "src/accessories/analog_hands.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), str(ROOT / "tests" / "golden" / "analog_hands.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_golden_digital():
    """Every BitBlt plan of the four original digital clocks, frame by frame, against FlipClock."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "digital_golden_runner",
                        ["tests/digital_golden_runner.cpp", "src/accessories/digital_plan.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), str(ROOT / "tests" / "golden" / "digital_frames.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_i18n_detect():
    """Language detection: tag matching, and the system-list path round a thousand times (it used
    to overrun its heap buffer on every call)."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "i18n_detect_runner", ["tests/i18n_detect_runner.cpp", "src/app/i18n.cpp",
                                                             "src/i18n/strings_gen.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built)], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_golden_calendar():
    """The month model against the vectors recorded from CALENDAR1-2 (grids, button navigation, paint
    plans, click mapping) and against the Cabinet Office's own holiday list."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "calendar_golden_runner",
                        ["tests/calendar_golden_runner.cpp", "src/accessories/calendar_model.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), str(ROOT / "tests" / "golden" / "calendar_grids.txt"),
                   str(ROOT / "tests" / "golden" / "jp_holidays_official.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_memo_store():
    """The calendars' memo files: the format round trip, the files, the import of the original's
    <yyyy><mm>.dat, and what the emulator recorded of the original's own file handling."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "calendar_memo_runner",
                        ["tests/calendar_memo_runner.cpp", "src/accessories/calendar_memo.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), str(ROOT / "tests" / "golden" / "calendar_grids.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_golden_calculator():
    """The calculators against the vectors recorded from CALCULATOR1-2 (layout, keys, keyboard map,
    paint plans) and against the arithmetic specification (tools/golden_vectors.py RefCalc)."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "calculator_golden_runner",
                        ["tests/calculator_golden_runner.cpp", "src/accessories/calculator_model.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), str(ROOT / "tests" / "golden" / "calculator_frames.txt"),
                   str(ROOT / "tests" / "golden" / "calculator_keys.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_golden_photostand():
    """The photo stands against the vectors recorded from PHOTOSTAND1-2 (layout, EXIT plate, paint
    plans, hit test), and the remake's rule for a picture too large for the opening."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "photostand_golden_runner",
                        ["tests/photostand_golden_runner.cpp", "src/accessories/photostand_model.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), str(ROOT / "tests" / "golden" / "photostand_frames.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_golden_mascot():
    """The mascot's flight against the vectors recorded from MASCOT.EXE: the frame of every heading sector
    and slot, twelve flights tick for tick - every global bit for bit, and what each tick did to its
    window - and its three helpers called directly around their boundaries."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "mascot_golden_runner",
                        ["tests/mascot_golden_runner.cpp", "src/accessories/mascot_model.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built)] + [str(ROOT / "tests" / "golden" / name) for name in
                                  ("mascot_frames.txt", "mascot_ticks.txt", "mascot_steps.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_golden_mailcheck():
    """The mail checker's logic against the vectors recorded from MAILCHECK.EXE: every frame's bitmap,
    the step arithmetic for every speed and heading, twenty flights tick for tick (and what each did to
    the window), the timer procedure's decisions, the dialog's interval edit and places, and the
    original's mailsave.dat both ways."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "mailcheck_golden_runner",
                        ["tests/mailcheck_golden_runner.cpp", "src/accessories/mailcheck_model.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built)] + [str(ROOT / "tests" / "golden" / name) for name in
                                  ("mailcheck_frames.txt", "mailcheck_trig.txt", "mailcheck_flights.txt",
                                   "mailcheck_timer.txt", "mailcheck_dialog.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_golden_launcher():
    """The launcher against the vectors recorded from LAUNCHER.EXE (layout, looks, hit test, the menus
    that pick a variant, what a click starts, and the rule for a drag - WM_MOVING - screen by screen)."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "launcher_golden_runner",
                        ["tests/launcher_golden_runner.cpp", "src/accessories/launcher_model.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), str(ROOT / "tests" / "golden" / "launcher_frames.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_mail_protocols():
    """The mail checker's POP3 / IMAP conversations (src/accessories/mailcheck_proto), transcript by
    transcript, against tests/golden/mail_protocols.txt - written by tools/ref_mail.py from the RFCs, an
    implementation that shares no code with the C++: what is sent, line by line, and how each session
    ends.  (Nothing here was recorded from the original: its own reading of POP3 is not one to keep.)"""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "mailcheck_proto_runner",
                        ["tests/mailcheck_proto_runner.cpp", "src/accessories/mailcheck_proto.cpp"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), str(ROOT / "tests" / "golden" / "mail_protocols.txt")], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_mail_wire():
    """The mail checker's way to its server - SChannel's TLS (1.3 and 1.2), STARTTLS, POP3 and IMAP over
    real sockets, the timeouts, a client certificate asked for and demanded, the Credential Manager
    (src/app/tls.*, credstore.*, accessories/mailcheck_wire.*) - against a server of the tests' own on
    127.0.0.1 (tests/mail_server.py), whose certificate the system's store does not know: the system's
    refusal of it is the positive control of everything else in here, and the tests go on through a
    judge of their own, as the program never would.  One credential is written under a name of the
    test's own, and removed again."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "mail_wire_runner",
                        ["tests/mail_wire_runner.cpp", "src/app/tls.cpp", "src/app/credstore.cpp",
                         "src/accessories/mailcheck_wire.cpp", "src/accessories/mailcheck_proto.cpp"],
                        libs=["-lws2_32", "-lsecur32", "-lcrypt32"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    folder = OUT / "mail_server"
    server = subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(ROOT / "tests" / "mail_server.py"), str(folder)],
                              cwd=str(ROOT), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
    try:
        ready = server.stdout.readline().decode("utf-8", "replace").strip()
        if not ready.startswith("READY "):
            rest = server.stdout.read().decode("utf-8", "replace")
            return "FAIL", "the tests' mail server did not come up:\n" + (ready + "\n" + rest).strip()[-1500:]
        rc, out = run([str(built), str(folder)] + ready.split()[1:], env)
    finally:
        server.stdin.close()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
    return ("PASS" if rc == 0 else "FAIL"), out


def test_mail_public():
    """The same client against public mail servers, read only: TLS 1.3 on their real certificates and a
    real STARTTLS - the greeting, never an account.  A server this network cannot reach is skipped; a
    certificate refused, or a greeting not read, is a failure."""
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "mail_wire_runner",
                        ["tests/mail_wire_runner.cpp", "src/app/tls.cpp", "src/app/credstore.cpp",
                         "src/accessories/mailcheck_wire.cpp", "src/accessories/mailcheck_proto.cpp"],
                        libs=["-lws2_32", "-lsecur32", "-lcrypt32"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), "--public"], env)
    summary = out.splitlines()[-1] if out.splitlines() else ""
    if rc == 0 and ", 0 reached," in summary:
        return "SKIP", out
    return ("PASS" if rc == 0 else "FAIL"), out


def test_gdi_out_of_bounds():
    """What the photo stands' reference frames assume of GDI (a blit past its source bitmap leaves the
    destination alone there) is measured, not assumed."""
    rc, out = run([sys.executable, "-I", "-X", "utf8", str(ROOT / "tests" / "gdi_oob.py")])
    return ("PASS" if rc == 0 else "FAIL"), out


def test_image_files():
    """The photo stands' picture reading (src/app/image_file, through the Windows Imaging Component)
    against pictures made from nothing: BMP, PNG and JPEG; a JPEG turned by the EXIF orientation stored
    in it; transparent pixels on white; nothing enlarged, nothing that is no picture accepted.  And
    against pictures as another encoder writes them (tests/real_pictures.ps1: GDI+), with what GDI+
    itself reads back from them."""
    sys.path.insert(0, str(ROOT / "tests"))
    import pictures
    folder = OUT / "pictures"
    lines = []
    for name, tol, rows in pictures.make(folder):
        lines.append("%s %d %d %d %s" % (name, tol, len(rows), len(rows[0]),
                                         " ".join("%d,%d,%d" % c for row in rows for c in row)))
    spec = folder / "spec.txt"
    spec.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    # (the second argument lends the script an EXIF property; turn6.jpg is one pictures.make wrote)
    for stale in folder.glob("gdiplus.*"):                  # an earlier run's files must not stand in for new ones
        stale.unlink()
    ps = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                         str(ROOT / "tests" / "real_pictures.ps1"), str(folder), str(folder / "turn6.jpg")],
                        cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    ps_out = ps.stdout.decode("mbcs", "replace").strip()
    if ps.returncode != 0 or not (folder / "raw.txt").exists():
        return "FAIL", "tests/real_pictures.ps1 failed:\n" + ps_out
    bin_dir, inc_dir, env = toolchain_env()
    built = console_exe(bin_dir, env, "image_file_runner",
                        ["tests/image_file_runner.cpp", "src/app/image_file.cpp", "src/app/gdi.cpp", "src/app/app.cpp",
                         "src/app/dialog.cpp", "src/app/settings.cpp", "src/app/i18n.cpp", "src/i18n/strings_gen.cpp",
                         "src/win_compat.cpp"],
                        libs=["-lcomctl32", "-lcomdlg32", "-lshell32", "-lgdi32", "-luser32", "-lole32", "-lmsimg32",
                              "-luxtheme", "-lshlwapi"])
    if isinstance(built, tuple):
        return "FAIL", built[1]
    rc, out = run([str(built), str(folder), str(spec)], env)
    return ("PASS" if rc == 0 else "FAIL"), out


def test_assets_source():
    """The build's other way to its assets - a checkout of the assets repository, verified file by file
    against its manifest - gives the same manifest, id header and resource script as exporting from the
    originals does; what is not the repository's set is refused."""
    if not originals_available():
        return "SKIP", "originals not available"
    rc, out = run([sys.executable, "-I", "-X", "utf8", str(ROOT / "tests" / "assets_source.py"),
                   str(OUT / "assets_source")])
    return ("PASS" if rc == 0 else "FAIL"), out


TESTS = [("emu.selftest", test_emu_selftest), ("golden.analog_hands", test_golden_analog),
         ("golden.digital_frames", test_golden_digital), ("golden.calendar", test_golden_calendar),
         ("golden.calculator", test_golden_calculator), ("golden.photostand", test_golden_photostand),
         ("golden.mascot", test_golden_mascot), ("golden.mailcheck", test_golden_mailcheck),
         ("golden.launcher", test_golden_launcher),
         ("assets.source", test_assets_source),
         ("mail.protocols", test_mail_protocols), ("mail.wire", test_mail_wire), ("mail.public", test_mail_public),
         ("gdi.oob", test_gdi_out_of_bounds), ("image.formats", test_image_files),
         ("memo.store", test_memo_store),
         ("i18n.detect", test_i18n_detect)]


def main():
    wanted = sys.argv[1:]
    failed = skipped = ran = 0
    for name, fn in TESTS:
        if wanted and not any(name.startswith(w) for w in wanted):
            continue
        ran += 1
        status, out = fn()
        print("%-4s %s" % (status, name))
        for line in out.splitlines()[-6:]:
            print("       " + line)
        failed += status == "FAIL"
        skipped += status == "SKIP"
    if not ran:
        # a filter that selects nothing must not read as success
        print("no test matches %s (tests: %s)" % (" ".join(wanted), ", ".join(name for name, _ in TESTS)))
        return 1
    print("tests: %d failed, %d skipped" % (failed, skipped))
    return failed


if __name__ == "__main__":
    sys.exit(main())
