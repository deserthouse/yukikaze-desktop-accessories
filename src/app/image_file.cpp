#include "image_file.h"
#include "wic.h"
#include <string.h>

namespace {

// One COM pointer, released where it was taken - whatever way the function leaves.
template <typename T>
class ComPtr {
public:
    ComPtr() : p_() {}
    ~ComPtr() { if (p_) p_->Release(); }
    ComPtr(const ComPtr&) = delete;
    ComPtr& operator=(const ComPtr&) = delete;
    T** out() { return &p_; }
    T* get() const { return p_; }
    T* operator->() const { return p_; }
private:
    T* p_;
};

// The COM apartment one reading needs, closed where it was opened.  One this process already has - of
// either kind - is left as it is: the imaging component works in both.
class Apartment {
public:
    Apartment() : mine_(SUCCEEDED(CoInitializeEx(NULL, COINIT_APARTMENTTHREADED))) {}
    ~Apartment() { if (mine_) CoUninitialize(); }
    Apartment(const Apartment&) = delete;
    Apartment& operator=(const Apartment&) = delete;
private:
    bool mine_;
};

bool same_guid(const GUID& a, const GUID& b) {
    return memcmp(&a, &b, sizeof(GUID)) == 0;
}

// The turn that shows a frame upright.  EXIF's orientation (tag 274) says how the camera held it:
// 1 = as stored (and so: 0, no turn), 2 = mirrored left-right, 3 = upside down, 4 = mirrored
// top-bottom, 5 / 7 = on its side and mirrored, 6 / 8 = on its side.
DWORD upright_turn(wic::BitmapFrameDecode* page) {
    ComPtr<wic::MetadataQueryReader> reader;
    if (FAILED(page->GetMetadataQueryReader(reader.out())) || !reader.get())
        return 0;
    // (JPEG keeps the tag under its APP1 segment; TIFF has no such root - and a reader may know the
    // tag under the Exif sub-directory as well as in the main one)
    static const wchar_t* const queries[] = {
        L"/app1/ifd/exif/{ushort=274}", L"/app1/ifd/{ushort=274}", L"/ifd/exif/{ushort=274}", L"/ifd/{ushort=274}"
    };
    for (const wchar_t* query : queries) {
        wic::PropVariant value;
        memset(&value, 0, sizeof(value));
        const HRESULT hr = reader->GetMetadataByName(query, &value);
        if (FAILED(hr))
            continue;
        int orientation = 0;                        // VT_I1 / VT_UI1 / VT_I2 / VT_UI2 / VT_I4 / VT_UI4
        switch (value.vt) {
            case 16: orientation = value.bVal; break;
            case 17: orientation = value.bVal; break;
            case 2:  orientation = value.iVal; break;
            case 18: orientation = value.uiVal; break;
            case 3:  orientation = value.lVal; break;
            case 19: orientation = static_cast<int>(value.ulVal); break;
            default: break;
        }
        PropVariantClear(&value);
        // (established by tests/image_file_runner.cpp: the flip rotator flips first and turns then, so
        // "on its side and mirrored" is a turn with the vertical mirror)
        switch (orientation) {
            case 2: return wic::kFlipHorizontal;
            case 3: return wic::kRotate180;
            case 4: return wic::kFlipVertical;
            case 5: return wic::kRotate90 | wic::kFlipVertical;
            case 6: return wic::kRotate90;
            case 7: return wic::kRotate270 | wic::kFlipVertical;
            case 8: return wic::kRotate270;
            default: return 0;                      // 1, and anything else a file may carry
        }
    }
    return 0;
}

// A picture file opened for reading: its first page, already turned upright, and its size as it will be
// seen.  Everything it holds is released with it.
class Opened {
public:
    Opened() {}
    // -> S_OK, or the failing call's HRESULT
    HRESULT open(const wchar_t* path) {
        HRESULT hr = CoCreateInstance(wic::kImagingFactory, NULL, CLSCTX_INPROC_SERVER, wic::kIidImagingFactory,
                                      reinterpret_cast<void**>(factory_.out()));
        if (FAILED(hr))
            return hr;
        hr = factory_->CreateDecoderFromFilename(path, NULL, GENERIC_READ, wic::kCacheOnLoad, decoder_.out());
        if (FAILED(hr))
            return hr;                              // WINCODEC_ERR_COMPONENTNOTFOUND: no decoder reads this file
        hr = decoder_->GetFrame(0, page_.out());
        if (FAILED(hr))
            return hr;
        GUID container;
        hr = decoder_->GetContainerFormat(&container);
        if (FAILED(hr))
            return hr;
        is_bmp_ = same_guid(container, wic::kContainerFormatBmp);
        hr = page_->GetSize(&width_, &height_);
        if (FAILED(hr))
            return hr;
        const DWORD turn = upright_turn(page_.get());
        if (turn) {
            hr = factory_->CreateBitmapFlipRotator(turned_.out());
            if (FAILED(hr))
                return hr;
            hr = turned_->Initialize(page_.get(), turn);
            if (FAILED(hr))
                return hr;
            // (the turn is a rotation - one of the values 90, 180, 270 - or'ed with a flip)
            const int rotation = static_cast<int>(turn & 3);
            if (rotation == wic::kRotate90 || rotation == wic::kRotate270) {   // on its side: width and height trade
                const UINT t = width_;
                width_ = height_;
                height_ = t;
            }
        }
        return S_OK;
    }

    UINT width() const { return width_; }
    UINT height() const { return height_; }
    bool is_bmp() const { return is_bmp_; }
    wic::ImagingFactory* factory() const { return factory_.get(); }
    wic::BitmapSource* page() const {
        return turned_.get() ? static_cast<wic::BitmapSource*>(turned_.get())
                             : static_cast<wic::BitmapSource*>(page_.get());
    }

private:
    Apartment apartment_;                           // declared first: closed after everything below
    ComPtr<wic::ImagingFactory> factory_;
    ComPtr<wic::BitmapDecoder> decoder_;
    ComPtr<wic::BitmapFrameDecode> page_;
    ComPtr<wic::BitmapFlipRotator> turned_;
    UINT width_ = 0, height_ = 0;
    bool is_bmp_ = false;

    Opened(const Opened&) = delete;
    Opened& operator=(const Opened&) = delete;
};

// A colour as the component hands it out - straight alpha - onto white: premultiplied and opaque.
uint32_t onto_white(uint32_t bgra, bool is_bmp) {
    const uint32_t alpha = is_bmp ? 255 : (bgra >> 24);
    const uint32_t under = 255 - alpha;             // how much of the white shows through
    uint32_t out = 0xFF000000;
    for (int shift = 0; shift <= 16; shift += 8) {
        const uint32_t c = (bgra >> shift) & 0xFF;
        const uint32_t v = (c * alpha + 127) / 255 + under;
        out |= (v > 255 ? 255 : v) << shift;
    }
    return out;
}

}  // namespace

namespace image_file {

HRESULT Probe(const std::wstring& path, int* width, int* height) {
    Opened opened;
    const HRESULT hr = opened.open(path.c_str());
    if (FAILED(hr))
        return hr;
    if (width)
        *width = static_cast<int>(opened.width());
    if (height)
        *height = static_cast<int>(opened.height());
    return S_OK;
}

HRESULT Decode(const std::wstring& path, int width, int height, gdi::Bitmap32& out) {
    if (width < 1 || height < 1)
        return E_INVALIDARG;
    Opened opened;
    HRESULT hr = opened.open(path.c_str());
    if (FAILED(hr))
        return hr;
    if (width > static_cast<int>(opened.width()) || height > static_cast<int>(opened.height()))
        return E_INVALIDARG;                        // never enlarged
    // Every pixel format becomes straight 32-bpp BGRA first (indexed, 16-bit, CMYK ...), so that the
    // scaler scales what it is given and the copy is four bytes per pixel, row by row.
    ComPtr<wic::FormatConverter> converter;
    ComPtr<wic::BitmapScaler> scaler;
    hr = opened.factory()->CreateFormatConverter(converter.out());
    if (FAILED(hr))
        return hr;
    hr = converter->Initialize(opened.page(), &wic::kPixelFormat32bppBGRA, wic::kDitherNone, NULL, 0.0,
                               wic::kPaletteCustom);
    if (FAILED(hr))
        return hr;
    wic::BitmapSource* source = converter.get();
    if (width != static_cast<int>(opened.width()) || height != static_cast<int>(opened.height())) {
        hr = opened.factory()->CreateBitmapScaler(scaler.out());
        if (FAILED(hr))
            return hr;
        hr = scaler->Initialize(source, static_cast<UINT>(width), static_cast<UINT>(height), wic::kInterpolationFant);
        if (FAILED(hr))
            return hr;
        source = scaler.get();
    }
    if (!out.create(width, height))
        return E_OUTOFMEMORY;
    hr = source->CopyPixels(NULL, static_cast<UINT>(width) * 4, static_cast<UINT>(width) * static_cast<UINT>(height) * 4,
                            out.bytes());
    if (FAILED(hr))
        return hr;
    // onto white and opaque: the stand's back is white, and its window has no transparency of its own
    uint32_t* pixels = out.pixels();
    const int count = width * height;
    for (int i = 0; i < count; i++)
        pixels[i] = onto_white(pixels[i], opened.is_bmp());
    return S_OK;
}

}  // namespace image_file
