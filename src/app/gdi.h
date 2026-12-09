// GDI helpers of the rebuild: RAII handles, a top-down 32-bpp premultiplied-BGRA surface, sprite
// loading with chroma-key transparency, software resampling, and a 24-bpp GDI scratch canvas.
//
// Why premultiplied BGRA + software: the original painted masked sprites straight to the screen with
// SetWindowRgn + BitBlt(SRCAND/SRCPAINT).  Per-pixel-alpha layered windows give the same look at
// 100 % scale, anti-aliased edges at other scales, no flicker, and hit-testing comes for free
// (fully transparent pixels let clicks through, exactly like the old regions did).
#pragma once
#include "../win_compat.h"

struct Scale;

namespace gdi {

// ---------------------------------------------------------------- RAII handles
template <typename T, BOOL (WINAPI *Closer)(HGDIOBJ)>
class GdiObjT {
public:
    GdiObjT() : h_() {}
    explicit GdiObjT(T h) : h_(h) {}
    ~GdiObjT() { close(); }
    GdiObjT(const GdiObjT&) = delete;
    GdiObjT& operator=(const GdiObjT&) = delete;
    T get() const { return h_; }
    void reset(T h = T()) { close(); h_ = h; }
    T release() { T h = h_; h_ = T(); return h; }
    explicit operator bool() const { return h_ != T(); }
    HGDIOBJ obj() const { return (HGDIOBJ)h_; }
private:
    void close() { if (h_) Closer((HGDIOBJ)h_); }
    T h_;
};
typedef GdiObjT<HPEN, DeleteObject> Pen;
typedef GdiObjT<HBRUSH, DeleteObject> Brush;
typedef GdiObjT<HFONT, DeleteObject> Font;
typedef GdiObjT<HBITMAP, DeleteObject> Bitmap;

class Icon {
public:
    Icon() : h_() {}
    explicit Icon(HICON h) : h_(h) {}
    ~Icon() { reset(); }
    Icon(const Icon&) = delete;
    Icon& operator=(const Icon&) = delete;
    void reset(HICON h = NULL) { if (h_) DestroyIcon(h_); h_ = h; }
    HICON get() const { return h_; }
    explicit operator bool() const { return h_ != NULL; }
private:
    HICON h_;
};

class Menu {
public:
    Menu() : h_() {}
    explicit Menu(HMENU h) : h_(h) {}
    ~Menu() { reset(); }
    Menu(const Menu&) = delete;
    Menu& operator=(const Menu&) = delete;
    void reset(HMENU h = NULL) { if (h_) DestroyMenu(h_); h_ = h; }
    HMENU get() const { return h_; }
    HMENU release() { HMENU h = h_; h_ = NULL; return h; }
private:
    HMENU h_;
};

// Selects a GDI object into a DC for the lifetime of the guard (un-selects and frees on exit).
template <typename T>
class ScopedSelect {
public:
    ScopedSelect(HDC dc, const GdiObjT<T, DeleteObject>& obj) : dc_(dc), old_(SelectObject(dc, obj.obj())) {}
    ~ScopedSelect() { if (old_ && old_ != HGDI_ERROR) SelectObject(dc_, old_); }
private:
    HDC dc_;
    HGDIOBJ old_;
};

// ---------------------------------------------------------------- 32-bpp surface
class Bitmap32 {
public:
    Bitmap32() : bmp_(), dc_(), old_(), bits_(), w_(0), h_(0) {}
    ~Bitmap32() { destroy(); }
    Bitmap32(Bitmap32&& o) noexcept : bmp_(o.bmp_), dc_(o.dc_), old_(o.old_), bits_(o.bits_), w_(o.w_), h_(o.h_) {
        o.bmp_ = NULL; o.dc_ = NULL; o.old_ = NULL; o.bits_ = NULL; o.w_ = o.h_ = 0;
    }
    Bitmap32& operator=(Bitmap32&& o) noexcept {
        if (this != &o) {
            destroy();
            bmp_ = o.bmp_; dc_ = o.dc_; old_ = o.old_; bits_ = o.bits_; w_ = o.w_; h_ = o.h_;
            o.bmp_ = NULL; o.dc_ = NULL; o.old_ = NULL; o.bits_ = NULL; o.w_ = o.h_ = 0;
        }
        return *this;
    }
    Bitmap32(const Bitmap32&) = delete;
    Bitmap32& operator=(const Bitmap32&) = delete;

    bool create(int w, int h);
    void destroy();
    void clear();                                   // all bytes zero (= fully transparent)
    bool copy_from(const Bitmap32& src);            // same dimensions required

    int width() const { return w_; }
    int height() const { return h_; }
    bool empty() const { return w_ <= 0 || h_ <= 0; }
    HDC dc() const { return dc_; }                  // bitmap stays selected until destroy()
    uint32_t* pixels() const { return static_cast<uint32_t*>(bits_); }   // BGRA, 0xAARRGGBB, top-down
    uint8_t* bytes() const { return static_cast<uint8_t*>(bits_); }
    uint32_t pixel(int x, int y) const { return pixels()[y * w_ + x]; }
    bool opaque(int x, int y) const { return (pixel(x, y) >> 24) != 0; }
    void set_pixel(int x, int y, uint32_t p) { pixels()[y * w_ + x] = p; }

private:
    HBITMAP bmp_;
    HDC dc_;
    HGDIOBJ old_;
    void* bits_;
    int w_, h_;
};

// ---------------------------------------------------------------- software drawing (premultiplied)
void fill(Bitmap32& dst, int x, int y, int w, int h, uint32_t premul);
void blit(Bitmap32& dst, int dx, int dy, const Bitmap32& src, int sx, int sy, int w, int h);   // source-over, clipped
void draw_line(Bitmap32& dst, int x0, int y0, int x1, int y1, uint32_t premul, int width = 1);
void draw_polyline(Bitmap32& dst, const POINT* pts, int count, uint32_t premul, int width = 1);
bool fill_polygon(Bitmap32& dst, const POINT* pts, int count, uint32_t premul);

// ---------------------------------------------------------------- resource loading
// key: CLR_INVALID = opaque everywhere, CLR_DEFAULT = take pixel (0,0), otherwise an exact colour to drop.
// keep_specks: keep isolated opaque specks inside the key colour instead of dropping them all as noise;
// a pixel close to the key colour itself is noise either way and goes.
bool load_bitmap(Bitmap32& out, int res_id, COLORREF key, bool keep_specks = false);
// sprite + separate mask resource (the original's SRCAND/SRCPAINT pairs): mask black = opaque.
bool load_masked_bitmap(Bitmap32& out, int sprite_id, int mask_id);
HICON load_icon(int res_id, int size);
// Resample a premultiplied surface (bicubic when enlarging, bilinear when shrinking), edge-clamped.
bool resample(Bitmap32& dst, const Bitmap32& src, const Scale& s);

// ---------------------------------------------------------------- 24-bpp GDI scratch canvas
// GDI resets the alpha byte of 32-bpp DIBs it draws on, so vector art (clock hands, text) is drawn
// with GDI on this opaque surface and then merged back onto the sprite's alpha.
class Canvas {
public:
    Canvas() : bmp_(), dc_(), old_(), bits_(), w_(0), h_(0) {}
    ~Canvas() { destroy(); }
    bool create(int w, int h);
    void destroy();
    void copy_rgb_from(const Bitmap32& src);        // sprite colours (alpha ignored)
    // pixels: RGB from the canvas; alpha from `alpha_src`, or opaque where the canvas differs from it
    void commit(Bitmap32& target, const Bitmap32& alpha_src);
    HDC dc() const { return dc_; }
    int width() const { return w_; }
    int height() const { return h_; }
private:
    HBITMAP bmp_;
    HDC dc_;
    HGDIOBJ old_;
    void* bits_;                                    // top-down BGR, 4-byte aligned rows
    int w_, h_;
};

// Paints a premultiplied surface onto an arbitrary DC (screenshots, thumbnails).
void draw_to_hdc(HDC hdc, const Bitmap32& src, int x, int y);

// A composed frame with its real alpha for the screenshot harness: "YKD1" + u32 width + u32 height +
// width*height premultiplied BGRA pixels, top-down, then a u32 serial that counts the frames written
// in this process.  Written to a temporary file and renamed, so a reader never sees a half-written
// frame; a reader holding the file when it is renamed has the rename retried until it lets go.
// -> false if the file could not be written whole.
bool write_frame_dump(const wchar_t* path, const Bitmap32& frame);

}  // namespace gdi
