"""The build's second way to its assets: from a checkout of the assets repository, when the originals
are not at hand (tools/export_assets.py).

With the originals at hand - the only time this can be checked - a set is published to an empty folder
and taken back from there: the manifest, the id header and the resource script come out byte for byte
as they did from the export, which is what makes the two ways the same program.  Then what must be
refused is: a file changed, one that is not in the manifest, one missing, a manifest line pointing out
of the folder, an empty manifest, a folder with no manifest - and after each refusal the build's own
files are as they were.  Last, where the build looks when the originals are absent: the folder
YUKIKAZE_ASSETS names, one beside the project, and a clear stop with neither.

    python -I -X utf8 tests/assets_source.py <a folder to work in>
"""
import contextlib
import hashlib
import io
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import export_assets

fails = 0


def check(name, got, want=True):
    global fails
    ok = got == want
    fails += 0 if ok else 1
    print("%s %s%s" % ("OK  " if ok else "FAIL", name, "" if ok else "  got=%r want=%r" % (got, want)))


def fingerprints():
    """What the build writes beside the assets: the manifest's text, and the hashes of the two index files."""
    return (export_assets.MANIFEST.read_bytes(),
            hashlib.sha256((export_assets.OUT / "resource_ids.h").read_bytes()).hexdigest(),
            hashlib.sha256((export_assets.OUT / "yukikaze_assets_gen.rc").read_bytes()).hexdigest())


def provide(*args, **kwargs):
    """export_assets.provide with its table of modules kept off this output."""
    with contextlib.redirect_stdout(io.StringIO()):
        return export_assets.provide(*args, **kwargs)


def refused(name, folder, word):
    """provide(folder) must stop, saying `word`, and leave the build's files as they were."""
    before = fingerprints()
    try:
        provide(folder)
    except SystemExit as e:
        check("%s is refused" % name, word in str(e), True)
        check("  ... and the build's files are untouched", fingerprints(), before)
        return
    check("%s is refused" % name, False)


def main():
    work = Path(sys.argv[1])
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    with contextlib.redirect_stdout(io.StringIO()):
        export_assets.provide(None)                        # what every build does: from the originals
    from_export = fingerprints()
    repo = work / "repo"
    with contextlib.redirect_stdout(io.StringIO()):
        export_assets.publish(repo)
    check("the published manifest is the export's", (repo / "assets.sha256").read_bytes(), from_export[0])
    published = sorted(p.relative_to(repo / "assets").as_posix() for p in (repo / "assets").rglob("*") if p.is_file())
    check("the published files are the exported ones", published, sorted(p.relative_to(export_assets.ASSETS).as_posix()
          for p in export_assets.ASSETS.rglob("*") if p.is_file()))

    # the way itself
    check("source(): a folder given", export_assets.source(repo), ("repository", repo))
    note = provide(repo)
    check("taken from the repository", "assets repository" in note)
    check("the same manifest, id header and resource script as from the export", fingerprints(), from_export)

    pristine = work / "pristine"
    shutil.copytree(repo, pristine)

    def fresh():
        shutil.rmtree(repo)
        shutil.copytree(pristine, repo)

    fresh()
    with open(repo / "assets" / "wave" / "laun.wav", "r+b") as f:          # one byte turned
        f.seek(40)
        turned = f.read(1)
        f.seek(40)
        f.write(bytes([turned[0] ^ 0xFF]))
    refused("a changed file", repo, "laun.wav")

    fresh()
    (repo / "assets" / "launcher" / "bmp999.bmp").write_bytes(b"BM")
    refused("a file that is not in the manifest", repo, "bmp999.bmp")

    fresh()
    (repo / "assets" / "launcher" / "bmp102.bmp").unlink()
    refused("a file that is missing", repo, "bmp102.bmp")

    fresh()
    lines = (repo / "assets.sha256").read_text(encoding="ascii").splitlines()
    digest = lines[0].partition("  ")[0]
    (repo / "assets.sha256").write_text(digest + "  ../elsewhere.bmp\n" + "\n".join(lines[1:]) + "\n",
                                        encoding="ascii", newline="\n")
    refused("a manifest line that points out of the folder", repo, "inside the repository")

    fresh()
    (repo / "assets.sha256").write_text("", encoding="ascii")
    refused("an empty manifest", repo, "empty")

    fresh()
    (repo / "assets.sha256").unlink()
    try:
        provide(repo)
    except SystemExit as e:
        check("a folder with no manifest is no checkout", "not a checkout" in str(e))
    else:
        check("a folder with no manifest is no checkout", False)

    # where the build looks when the originals are absent.  The project is an empty folder of its own
    # here, so that neither a real checkout beside this one nor this one's originals answer.
    gone = work / "no-originals"
    project = work / "project"
    project.mkdir()
    real_root = export_assets.ROOT
    saved = os.environ.get("YUKIKAZE_ASSETS")
    os.environ.pop("YUKIKAZE_ASSETS", None)
    try:
        export_assets.ROOT = project
        check("with neither at hand there is no source", export_assets.source(None, originals=gone), (None, None))
        try:
            provide(None, originals=gone)
        except SystemExit as e:
            check("and the build stops, naming the repository", export_assets.ASSETS_REPO_URL in str(e))
        else:
            check("and the build stops, naming the repository", False)
        os.environ["YUKIKAZE_ASSETS"] = str(pristine)
        check("the folder YUKIKAZE_ASSETS names", export_assets.source(None, originals=gone), ("repository", pristine))
        del os.environ["YUKIKAZE_ASSETS"]
        beside = work / export_assets.ASSETS_REPO
        shutil.copytree(pristine, beside)
        check("a checkout beside the project", export_assets.source(None, originals=gone), ("repository", beside))
        note = provide(None, originals=gone)
        check("and the build is the same from it", fingerprints(), from_export)
    finally:
        export_assets.ROOT = real_root
        if saved is not None:
            os.environ["YUKIKAZE_ASSETS"] = saved

    provide(None)                                         # the build's files as every build leaves them
    check("the originals export the same set again", fingerprints(), from_export)
    print("assets_source: %d failed" % fails)
    return fails


if __name__ == "__main__":
    sys.exit(main())
