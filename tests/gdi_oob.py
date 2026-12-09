"""Is a reference frame right to assume that a BitBlt whose source rectangle runs past its source
bitmap copies what the bitmap holds and leaves the rest of the destination alone?  (The originals'
photo stands blit a 434-pixel-wide strip 500 pixels wide.)  GDI's contract says nothing about it;
this measures it on this machine, for a DIB section and for a compatible bitmap alike.

Memory DCs only: no window is created, nothing appears on any desktop.
Exit code = number of failed checks.  Run by tools/test.py as gdi.oob.
"""
import ctypes
import sys
from ctypes import wintypes as wt

gdi = ctypes.WinDLL("gdi32", use_last_error=True)
user = ctypes.WinDLL("user32", use_last_error=True)
gdi.CreateCompatibleDC.restype, gdi.CreateCompatibleDC.argtypes = wt.HDC, [wt.HDC]
gdi.CreateCompatibleBitmap.restype = wt.HBITMAP
gdi.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi.CreateDIBSection.restype = wt.HBITMAP
gdi.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE,
                                 wt.DWORD]
gdi.SelectObject.restype = wt.HGDIOBJ
gdi.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC, ctypes.c_int,
                       ctypes.c_int, wt.DWORD]
gdi.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
gdi.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi.DeleteDC.argtypes = [wt.HDC]
user.GetDC.restype, user.GetDC.argtypes = wt.HDC, [wt.HWND]
user.ReleaseDC.argtypes = [wt.HWND, wt.HDC]

W, H, SW, SH = 500, 400, 434, 198      # the first photo stand's canvas and its across strips' sheet


class BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("width", wt.LONG), ("height", wt.LONG), ("planes", wt.WORD), ("bits", wt.WORD),
                ("compression", wt.DWORD), ("image_size", wt.DWORD), ("xppm", wt.LONG), ("yppm", wt.LONG),
                ("used", wt.DWORD), ("important", wt.DWORD), ("colors", wt.DWORD * 3)]


def top_down(w, h):
    info = BitmapInfo()
    info.size, info.width, info.height, info.planes, info.bits = ctypes.sizeof(BitmapInfo), w, -h, 1, 32
    return info


def section(screen, w, h):
    """A top-down 32-bpp DIB section with a DC over it: (handle, dc, its pixels as a byte array)."""
    bits = ctypes.c_void_p()
    handle = gdi.CreateDIBSection(None, ctypes.byref(top_down(w, h)), 0, ctypes.byref(bits), None, 0)
    assert handle
    dc = gdi.CreateCompatibleDC(screen)
    gdi.SelectObject(dc, handle)
    return handle, dc, (ctypes.c_uint8 * (w * h * 4)).from_address(bits.value)


def pixel(data, w, x, y):
    return tuple(data[(y * w + x) * 4:(y * w + x) * 4 + 3])


def main():
    screen = user.GetDC(None)
    failed = 0

    def check(ok, what):
        nonlocal failed
        failed += 0 if ok else 1
        print("%s %s" % ("ok  " if ok else "FAIL", what))

    # the source: every pixel distinct, so that wrapping, repeating and garbage can be told apart
    pattern = bytearray(SW * SH * 4)
    for y in range(SH):
        for x in range(SW):
            o = (y * SW + x) * 4
            pattern[o:o + 4] = bytes(((x * 7) & 255, (y * 5) & 255, 0, 255))
    source_handle, source_dc, source_bits = section(screen, SW, SH)
    source_bits[:] = pattern
    ddb = gdi.CreateCompatibleBitmap(screen, SW, SH)            # what LoadBitmapA makes: compatible with the screen
    ddb_dc = gdi.CreateCompatibleDC(screen)
    gdi.SelectObject(ddb_dc, ddb)
    gdi.BitBlt(ddb_dc, 0, 0, SW, SH, source_dc, 0, 0, 0xCC0020)
    read = (ctypes.c_uint8 * (SW * SH * 4))()
    lines = gdi.GetDIBits(ddb_dc, ddb, 0, SH, ctypes.cast(read, ctypes.c_void_p), ctypes.byref(top_down(SW, SH)), 0)
    check(lines == SH and bytes(read) == bytes(pattern), "compatible bitmap: the pattern survives the round trip")

    for kind, src_dc in (("DIB section", source_dc), ("compatible bitmap", ddb_dc)):
        target_handle, target_dc, target_bits = section(screen, W, H)
        target_bits[:] = bytes((255, 255, 255, 0)) * (W * H)    # white, as the original filled its back buffer
        assert gdi.BitBlt(target_dc, 33, 0, 500, 33, src_dc, 0, 0, 0xCC0020)      # as it blits its top strip
        check(pixel(target_bits, W, 33, 10) == pixel(pattern, SW, 0, 10), "%s: a plain copy of the bitmap" % kind)
        check(pixel(target_bits, W, 33 + SW - 1, 10) == pixel(pattern, SW, SW - 1, 10),
              "%s: its last column reaches the target" % kind)
        check(pixel(target_bits, W, 33 + SW, 10) == (255, 255, 255),
              "%s: the column past the bitmap leaves the target alone" % kind)
        check(pixel(target_bits, W, W - 1, 10) == (255, 255, 255), "%s: ... and so does the strip's far end" % kind)
        gdi.DeleteObject(target_handle)
        gdi.DeleteDC(target_dc)

    gdi.DeleteObject(ddb)
    gdi.DeleteDC(ddb_dc)
    gdi.DeleteObject(source_handle)
    gdi.DeleteDC(source_dc)
    user.ReleaseDC(None, screen)
    print("gdi.oob: %d failure(s)" % failed)
    return failed


if __name__ == "__main__":
    sys.exit(main())
