// The Windows Imaging Component, declared by hand: this toolchain's headers (MinGW GCC 4.9.2) carry no
// wincodec.h.  Only what image_file.cpp calls is here, each method in its true place in the order of
// its vtable - which is what makes these declarations matter: a method one slot off calls another.
// The identifiers are the Platform SDK's, cross-checked against the mingw-w64 headers.
#pragma once
#include <objbase.h>

namespace wic {

// kCacheOnLoad: read the whole file at once; kInterpolationFant: the scaler's way of shrinking.
enum { kCacheOnLoad = 0x1, kInterpolationFant = 0x3, kDitherNone = 0, kPaletteCustom = 0 };
// The flip rotator's options: the rotations are single values, 270 degrees being 90 | 180 as one number.
enum { kRotate90 = 0x1, kRotate180 = 0x2, kRotate270 = 0x3, kFlipHorizontal = 0x8, kFlipVertical = 0x10 };

struct Rect {
    INT X, Y, Width, Height;                                        // WICRect
};

// IUnknown as COM lays it out, independent of how the headers spell it
struct Unknown {
    virtual HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void** object) = 0;
    virtual ULONG STDMETHODCALLTYPE AddRef() = 0;
    virtual ULONG STDMETHODCALLTYPE Release() = 0;
};

struct PropVariant {                                                // PROPVARIANT (16 bytes, in-process)
    WORD vt;
    WORD reserved[3];
    union {
        BYTE bVal;
        SHORT iVal;
        LONG lVal;
        USHORT uiVal;
        ULONG ulVal;
        LARGE_INTEGER hVal;
        FILETIME filetime;
    };
};

struct MetadataQueryReader;
struct BitmapFrameDecode;

struct BitmapSource : Unknown {
    virtual HRESULT STDMETHODCALLTYPE GetSize(UINT* width, UINT* height) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetPixelFormat(GUID* format) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetResolution(double* dpi_x, double* dpi_y) = 0;
    virtual HRESULT STDMETHODCALLTYPE CopyPalette(void* palette) = 0;
    // four arguments: the rectangle, the stride, the buffer's size, the buffer (a stdcall with one
    // argument too few does not fail where it is made - it corrupts the stack or answers nonsense)
    virtual HRESULT STDMETHODCALLTYPE CopyPixels(const Rect* rect, UINT stride, UINT buffer_size, BYTE* buffer) = 0;
};

struct MetadataQueryReader : Unknown {
    virtual HRESULT STDMETHODCALLTYPE GetContainerFormat(GUID* format) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetLocation(UINT length, WCHAR* name, UINT* actual) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetMetadataByName(const WCHAR* name, PropVariant* value) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetEnumerator(void** enumerator) = 0;
};

struct BitmapDecoder : Unknown {
    virtual HRESULT STDMETHODCALLTYPE QueryCapability(void* stream, DWORD* capability) = 0;
    virtual HRESULT STDMETHODCALLTYPE Initialize(void* stream, DWORD cache_option) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetContainerFormat(GUID* format) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetDecoderInfo(void** info) = 0;
    virtual HRESULT STDMETHODCALLTYPE CopyPalette(void* palette) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetMetadataQueryReader(MetadataQueryReader** reader) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetPreview(BitmapSource** preview) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetColorContexts(UINT count, void** contexts, UINT* actual) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetThumbnail(BitmapSource** thumbnail) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetFrameCount(UINT* count) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetFrame(UINT index, BitmapFrameDecode** frame) = 0;
};

struct BitmapFrameDecode : BitmapSource {
    virtual HRESULT STDMETHODCALLTYPE GetMetadataQueryReader(MetadataQueryReader** reader) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetColorContexts(UINT count, void** contexts, UINT* actual) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetThumbnail(BitmapSource** thumbnail) = 0;
};

struct BitmapScaler : BitmapSource {
    virtual HRESULT STDMETHODCALLTYPE Initialize(BitmapSource* source, UINT width, UINT height, int mode) = 0;
};

struct BitmapFlipRotator : BitmapSource {
    virtual HRESULT STDMETHODCALLTYPE Initialize(BitmapSource* source, DWORD options) = 0;
};

struct FormatConverter : BitmapSource {
    virtual HRESULT STDMETHODCALLTYPE Initialize(BitmapSource* source, const GUID* format, int dither, void* palette,
                                                 double alpha_threshold, int palette_type) = 0;
    virtual HRESULT STDMETHODCALLTYPE CanConvert(const GUID* from, const GUID* to) = 0;
};

struct ImagingFactory : Unknown {
    virtual HRESULT STDMETHODCALLTYPE CreateDecoderFromFilename(const WCHAR* name, const GUID* vendor, DWORD access,
                                                                DWORD cache_option, BitmapDecoder** decoder) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateDecoderFromStream(void* stream, const GUID* vendor, DWORD access,
                                                               DWORD cache_option, BitmapDecoder** decoder) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateDecoderFromFileHandle(void* handle, const GUID* vendor, DWORD access,
                                                                   DWORD cache_option, BitmapDecoder** decoder) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateComponentInfo(const GUID* clsid, void** info) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateDecoder(const GUID* clsid, const GUID* vendor, BitmapDecoder** decoder) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateEncoder(const GUID* clsid, const GUID* vendor, void** encoder) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreatePalette(void** palette) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateFormatConverter(FormatConverter** converter) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateBitmapScaler(BitmapScaler** scaler) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateBitmapClipper(void** clipper) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateBitmapFlipRotator(BitmapFlipRotator** rotator) = 0;
};

// CLSID_WICImagingFactory {cacaf262-9370-4615-a13b-9f5539da4c0a}
static const GUID kImagingFactory = { 0xcacaf262, 0x9370, 0x4615, { 0xa1, 0x3b, 0x9f, 0x55, 0x39, 0xda, 0x4c, 0x0a } };
// IID_IWICImagingFactory {ec5ec8a9-c395-4314-9c77-54d7a935ff70}
static const GUID kIidImagingFactory = { 0xec5ec8a9, 0xc395, 0x4314, { 0x9c, 0x77, 0x54, 0xd7, 0xa9, 0x35, 0xff, 0x70 } };
// IID_IWICMetadataQueryReader {30989668-e1c9-4597-b395-458eedb808df}
static const GUID kIidMetadataQueryReader = { 0x30989668, 0xe1c9, 0x4597, { 0xb3, 0x95, 0x45, 0x8e, 0xed, 0xb8, 0x08, 0xdf } };
// IID_IWICBitmapScaler {00000302-a8f2-4877-ba0a-fd2b6645fb94}
static const GUID kIidBitmapScaler = { 0x00000302, 0xa8f2, 0x4877, { 0xba, 0x0a, 0xfd, 0x2b, 0x66, 0x45, 0xfb, 0x94 } };
// IID_IWICBitmapFlipRotator {5009834f-2d6a-41ce-9e1b-17c5aff7a782}
static const GUID kIidBitmapFlipRotator = { 0x5009834f, 0x2d6a, 0x41ce, { 0x9e, 0x1b, 0x17, 0xc5, 0xaf, 0xf7, 0xa7, 0x82 } };
// IID_IWICFormatConverter {00000301-a8f2-4877-ba0a-fd2b6645fb94}
static const GUID kIidFormatConverter = { 0x00000301, 0xa8f2, 0x4877, { 0xba, 0x0a, 0xfd, 0x2b, 0x66, 0x45, 0xfb, 0x94 } };
// GUID_WICPixelFormat32bppBGRA {6fddc324-4e03-4bfe-b185-3d77768dc90f}
static const GUID kPixelFormat32bppBGRA = { 0x6fddc324, 0x4e03, 0x4bfe, { 0xb1, 0x85, 0x3d, 0x77, 0x76, 0x8d, 0xc9, 0x0f } };
// GUID_ContainerFormatBmp {0af1d87e-fcfe-4188-bdeb-a7906471cbe3}
static const GUID kContainerFormatBmp = { 0x0af1d87e, 0xfcfe, 0x4188, { 0xbd, 0xeb, 0xa7, 0x90, 0x64, 0x71, 0xcb, 0xe3 } };

}  // namespace wic

// ole32's; this toolchain has no propidl.h to declare it
extern "C" HRESULT WINAPI PropVariantClear(wic::PropVariant* value);
