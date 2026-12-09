// Picture files for the photo stand, read with the Windows Imaging Component: every format a Windows
// since 7 decodes without an add-on (BMP, JPEG, PNG, GIF, TIFF), turned the way the camera's EXIF says,
// delivered as an opaque premultiplied surface.
//
// The originals loaded a BMP with LoadImage(LR_LOADFROMFILE) - the one format that worked, and GDI
// never looked at a BMP's alpha byte.  Here a BMP is shown just as opaque, as it always was.
#pragma once
#include "gdi.h"
#include <string>

namespace image_file {

// The picture's size as it will be seen (EXIF's turn taken into account).
// -> S_OK, or the failing call's HRESULT (a missing file, a format Windows cannot read).
HRESULT Probe(const std::wstring& path, int* width, int* height);

// The picture as a width x height surface: at its own size, or shrunk to exactly that size (never
// enlarged: that is E_INVALIDARG).  Transparent pixels come out on white.
HRESULT Decode(const std::wstring& path, int width, int height, gdi::Bitmap32& out);

}  // namespace image_file
