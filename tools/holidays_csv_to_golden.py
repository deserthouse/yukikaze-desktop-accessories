"""Convert the Cabinet Office holiday CSV (Shift-JIS, "yyyy/m/d,name") into the UTF-8 verification table
tests/golden/jp_holidays_official.txt, one "YYYY-MM-DD<TAB>name" per line, restricted to a year range.

    python -I -X utf8 tools/holidays_csv_to_golden.py <downloaded.csv> 2000 2027

The CSV is untrusted downloaded data: it is only parsed here, line by line, as text.
"""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv"


def main():
    src, first, last = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    raw = src.read_bytes()
    rows = []
    for line in raw.decode("cp932").splitlines():
        date, _, name = line.partition(",")              # a header line ("国民の祝日・休日月日,...") is skipped
        parts = date.strip().split("/")
        if len(parts) != 3 or not all(p.isdigit() for p in parts):
            continue
        y, m, d = (int(v) for v in parts)
        if first <= y <= last:
            rows.append((y, m, d, name.strip()))
    assert rows and rows == sorted(rows), "csv rows are not in ascending date order"
    out = ["# Japanese national holidays (dates in force, substitutes and citizens' holidays included),",
           "# verbatim from the Cabinet Office list:",
           "#   %s" % SOURCE,
           "#   retrieved 2026-12-09, %d bytes, sha256 %s" % (len(raw), hashlib.sha256(raw).hexdigest()),
           "#   rows %d..%d, %d holidays" % (first, last, len(rows)),
           "# YYYY-MM-DD<TAB>name"]
    out += ["%04d-%02d-%02d\t%s" % r for r in rows]
    dst = ROOT / "tests" / "golden" / "jp_holidays_official.txt"
    dst.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print("wrote %s: %d holidays %d..%d" % (dst, len(rows), first, last))
    for y in (2009, 2019, 2020, 2021, 2024, 2025, 2026):
        print("   %d: %s" % (y, " ".join("%d/%d" % (m, d) for yy, m, d, _ in rows if yy == y)))


if __name__ == "__main__":
    main()
