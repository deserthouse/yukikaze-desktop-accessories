"""Generate the tiny probe.bmp / probe.ico / probe.wav used by tests/toolchain_probe.rc (pure stdlib)."""
import math
import struct
import sys
import wave
from pathlib import Path


def bmp_24(path, w, h, pixel):
    row = w * 3
    pad = (4 - row % 4) % 4
    body = bytearray()
    for y in range(h - 1, -1, -1):
        for x in range(w):
            body += bytes(pixel(x, y))
        body += b"\x00" * pad
    hdr = b"BM" + struct.pack("<IHHI", 54 + len(body), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(body), 2835, 2835, 0, 0)
    Path(path).write_bytes(hdr + info + body)


def ico_32(path, n):
    # one 32bpp BGRA image + 1bpp AND mask, BITMAPINFOHEADER based
    and_row = ((n + 31) // 32) * 4
    img = bytearray()
    for y in range(n - 1, -1, -1):
        for x in range(n):
            img += bytes((255 * x // (n - 1) if n > 1 else 255, 255 * y // (n - 1) if n > 1 else 255, 0, 255))
    img += b"\x00" * (and_row * n)
    hdr = struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, len(img), 0, 0, 0, 0)
    data = hdr + bytes(img)
    off = 6 + 16
    Path(path).write_bytes(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", n, n, 0, 0, 1, 32, len(data), off) + data)


def wav_silent(path):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(22050)
        f.writeframes(b"\x00\x00" * 110)   # 5 ms of silence


def make_assets(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bmp_24(out / "probe.bmp", 16, 16, lambda x, y: bytes(((x * 16) & 255, (y * 16) & 255, 0x80)))
    ico_32(out / "probe.ico", 16)
    wav_silent(out / "probe.wav")


if __name__ == "__main__":
    make_assets(Path(sys.argv[1]))
    for p in sorted(out.iterdir()):
        print(p.name, p.stat().st_size)
