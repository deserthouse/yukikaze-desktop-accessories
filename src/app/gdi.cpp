#include "gdi.h"
#include "app.h"

namespace gdi {

// ---------------------------------------------------------------- 32-bpp surface
bool Bitmap32::create(int w, int h) {
    destroy();
    if (w <= 0 || h <= 0)
        return false;
    BITMAPINFO bi;
    memset(&bi, 0, sizeof(bi));
    bi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bi.bmiHeader.biWidth = w;
    bi.bmiHeader.biHeight = -h;                     // top-down
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    bi.bmiHeader.biCompression = BI_RGB;
    void* bits = NULL;
    HBITMAP bmp = CreateDIBSection(NULL, &bi, DIB_RGB_COLORS, &bits, NULL, 0);
    if (!bmp || !bits) {
        if (bmp)
            DeleteObject((HGDIOBJ)bmp);
        return false;
    }
    HDC dc = CreateCompatibleDC(NULL);
    if (!dc) {
        DeleteObject((HGDIOBJ)bmp);
        return false;
    }
    HGDIOBJ old = SelectObject(dc, (HGDIOBJ)bmp);
    bmp_ = bmp; dc_ = dc; old_ = old; bits_ = bits; w_ = w; h_ = h;
    memset(bits, 0, static_cast<size_t>(w) * h * 4);
    return true;
}

void Bitmap32::destroy() {
    if (dc_) {
        if (old_)
            SelectObject(dc_, old_);
        DeleteDC(dc_);
    }
    if (bmp_)
        DeleteObject((HGDIOBJ)bmp_);
    bmp_ = NULL; dc_ = NULL; old_ = NULL; bits_ = NULL; w_ = h_ = 0;
}

void Bitmap32::clear() {
    if (bits_)
        memset(bits_, 0, static_cast<size_t>(w_) * h_ * 4);
}

bool Bitmap32::copy_from(const Bitmap32& src) {
    if (w_ != src.w_ || h_ != src.h_ || !bits_ || !src.bits_)
        return false;
    memcpy(bits_, src.bits_, static_cast<size_t>(w_) * h_ * 4);
    return true;
}

// ---------------------------------------------------------------- software drawing
namespace {

// Clips a (dx,dy,sx,sy,w,h) blit against both surfaces.  Returns false when nothing is left.
bool clip_blit(int& dx, int& dy, int& sx, int& sy, int& w, int& h, int dw, int dh, int sw, int sh) {
    if (dx < 0) { w += dx; sx -= dx; dx = 0; }
    if (dy < 0) { h += dy; sy -= dy; dy = 0; }
    if (dx + w > dw) w = dw - dx;
    if (dy + h > dh) h = dh - dy;
    if (sx < 0) { w += sx; dx -= sx; sx = 0; }
    if (sy < 0) { h += sy; dy -= sy; sy = 0; }
    if (sx + w > sw) w = sw - sx;
    if (sy + h > sh) h = sh - sy;
    return w > 0 && h > 0;
}

inline uint32_t byte_clamp(uint32_t v) { return v > 255 ? 255 : v; }

}  // namespace

void fill(Bitmap32& dst, int x, int y, int w, int h, uint32_t premul) {
    int sx = 0, sy = 0, dx = x, dy = y;
    if (!clip_blit(dx, dy, sx, sy, w, h, dst.width(), dst.height(), INT_MAX, INT_MAX))
        return;
    uint32_t* row = dst.pixels() + dy * dst.width() + dx;
    for (int j = 0; j < h; j++, row += dst.width())
        for (int i = 0; i < w; i++)
            row[i] = premul;
}

void blit(Bitmap32& dst, int dx, int dy, const Bitmap32& src, int sx, int sy, int w, int h) {
    if (!clip_blit(dx, dy, sx, sy, w, h, dst.width(), dst.height(), src.width(), src.height()))
        return;
    const int dw = dst.width(), sw = src.width();
    const uint32_t* srow = src.pixels() + sy * sw + sx;
    uint32_t* drow = dst.pixels() + dy * dw + dx;
    for (int j = 0; j < h; j++, srow += sw, drow += dw) {
        for (int i = 0; i < w; i++) {
            uint32_t s = srow[i];
            uint32_t a = s >> 24;
            if (a == 255) {
                drow[i] = s;                        // opaque source pixel: straight replace
            } else if (a != 0) {
                uint32_t d = drow[i];
                uint32_t inv = 255 - a;
                uint32_t b = byte_clamp((s & 0xFF) + (((d & 0xFF) * inv + 127) / 255));
                uint32_t g = byte_clamp(((s >> 8) & 0xFF) + ((((d >> 8) & 0xFF) * inv + 127) / 255));
                uint32_t r = byte_clamp(((s >> 16) & 0xFF) + ((((d >> 16) & 0xFF) * inv + 127) / 255));
                uint32_t da = byte_clamp(a + (((d >> 24) * inv + 127) / 255));
                drow[i] = (da << 24) | (r << 16) | (g << 8) | b;
            }
        }
    }
}

void draw_line(Bitmap32& dst, int x0, int y0, int x1, int y1, uint32_t premul, int width) {
    int dx = x1 > x0 ? x1 - x0 : x0 - x1;
    int sx = x0 < x1 ? 1 : -1;
    int dy = -((y1 > y0 ? y1 - y0 : y0 - y1));
    int sy = y0 < y1 ? 1 : -1;
    int err = dx + dy;
    const int half = width / 2;
    for (;;) {
        fill(dst, x0 - half, y0 - half, width, width, premul);
        if (x0 == x1 && y0 == y1)
            break;
        int e2 = 2 * err;
        if (e2 >= dy) { err += dy; x0 += sx; }
        if (e2 <= dx) { err += dx; y0 += sy; }
    }
}

void draw_polyline(Bitmap32& dst, const POINT* pts, int count, uint32_t premul, int width) {
    for (int i = 1; i < count; i++)
        draw_line(dst, pts[i - 1].x, pts[i - 1].y, pts[i].x, pts[i].y, premul, width);
}

bool fill_polygon(Bitmap32& dst, const POINT* pts, int count, uint32_t premul) {
    if (!dst.pixels() || count < 3)
        return false;
    int miny = pts[0].y, maxy = pts[0].y;
    for (int i = 1; i < count; i++) {
        if (pts[i].y < miny) miny = pts[i].y;
        if (pts[i].y > maxy) maxy = pts[i].y;
    }
    if (miny < 0) miny = 0;
    if (maxy > dst.height()) maxy = dst.height();
    std::vector<double> xs;
    xs.reserve(count + 1);
    for (int y = miny; y < maxy; y++) {
        const double yc = y + 0.5;
        xs.clear();
        for (int i = 0; i < count; i++) {
            const POINT& a = pts[i];
            const POINT& b = pts[(i + 1) % count];
            if ((a.y <= yc && b.y > yc) || (b.y <= yc && a.y > yc)) {
                double t = (yc - a.y) / static_cast<double>(b.y - a.y);
                xs.push_back(a.x + t * (b.x - a.x));
            }
        }
        if (xs.size() < 2)
            continue;
        std::sort(xs.begin(), xs.end());
        for (size_t k = 0; k + 1 < xs.size(); k += 2) {
            int x0 = static_cast<int>(ceil(xs[k] - 0.5));
            int x1 = static_cast<int>(ceil(xs[k + 1] - 0.5)) - 1;
            if (x0 < 0) x0 = 0;
            if (x1 >= dst.width()) x1 = dst.width() - 1;
            uint32_t* row = dst.pixels() + y * dst.width();
            for (int x = x0; x <= x1; x++)
                row[x] = premul;
        }
    }
    return true;
}

// ---------------------------------------------------------------- resource loading
namespace {

// Loads an RT_BITMAP resource and converts it into a top-down 32-bpp DIB (B,G,R,A byte order).
HBITMAP load_as_32bpp(int res_id, int& w, int& h, void*& bits) {
    HBITMAP raw = (HBITMAP)LoadImageW(app::inst(), MAKEINTRESOURCEW(res_id), IMAGE_BITMAP, 0, 0, LR_CREATEDIBSECTION);
    if (!raw)
        return NULL;
    BITMAP bm;
    memset(&bm, 0, sizeof(bm));
    GetObjectW(raw, sizeof(bm), &bm);
    w = bm.bmWidth;
    h = bm.bmHeight < 0 ? -bm.bmHeight : bm.bmHeight;
    DeleteObject((HGDIOBJ)raw);
    if (w <= 0 || h <= 0)
        return NULL;

    BITMAPINFO bi;
    memset(&bi, 0, sizeof(bi));
    bi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bi.bmiHeader.biWidth = w;
    bi.bmiHeader.biHeight = -h;
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    bi.bmiHeader.biCompression = BI_RGB;
    bits = NULL;
    HBITMAP out = CreateDIBSection(NULL, &bi, DIB_RGB_COLORS, &bits, NULL, 0);
    if (!out || !bits)
        return NULL;
    // second load: the handle we convert must stay alive during GetDIBits
    raw = (HBITMAP)LoadImageW(app::inst(), MAKEINTRESOURCEW(res_id), IMAGE_BITMAP, 0, 0, LR_CREATEDIBSECTION);
    HDC dc = CreateCompatibleDC(NULL);
    if (!raw || !dc || GetDIBits(dc, raw, 0, h, bits, &bi, DIB_RGB_COLORS) != h) {
        if (dc) DeleteDC(dc);
        if (raw) DeleteObject((HGDIOBJ)raw);
        DeleteObject((HGDIOBJ)out);
        return NULL;
    }
    DeleteDC(dc);
    DeleteObject((HGDIOBJ)raw);
    return out;
}

bool any_alpha(const uint32_t* p, size_t n) {
    for (size_t i = 0; i < n; i++) {
        if (p[i] >> 24)
            return true;
    }
    return false;
}

}  // namespace

bool load_bitmap(Bitmap32& out, int res_id, COLORREF key, bool keep_specks) {
    int w = 0, h = 0;
    void* bits = NULL;
    HBITMAP tmp = load_as_32bpp(res_id, w, h, bits);
    if (!tmp)
        return false;
    if (!out.create(w, h)) {
        DeleteObject((HGDIOBJ)tmp);
        return false;
    }
    const uint32_t* src = static_cast<const uint32_t*>(bits);
    uint32_t* dst = out.pixels();
    const size_t n = static_cast<size_t>(w) * h;
    if (any_alpha(src, n)) {
        // the resource carries its own alpha: keep it and premultiply
        for (size_t i = 0; i < n; i++) {
            uint32_t p = src[i];
            uint32_t a = p >> 24;
            uint32_t b = (((p & 0xFF) * a + 127) / 255);
            uint32_t g = ((((p >> 8) & 0xFF) * a + 127) / 255);
            uint32_t r = ((((p >> 16) & 0xFF) * a + 127) / 255);
            dst[i] = (a << 24) | (r << 16) | (g << 8) | b;
        }
    } else {
        // no alpha in the resource: an exact chroma key decides transparency (0x00RRGGBB pixel order)
        uint32_t key_pixel = 0;
        if (key == CLR_DEFAULT)
            key_pixel = src[0] & 0xFFFFFF;                                // "use pixel (0,0) as the key"
        else if (key != CLR_INVALID)
            key_pixel = ((key & 0xFF) << 16) | (key & 0xFF00) | ((key >> 16) & 0xFF);   // COLORREF is 0x00BBGGRR
        for (size_t i = 0; i < n; i++) {
            uint32_t p = src[i];
            if (key != CLR_INVALID && (p & 0xFFFFFF) == key_pixel)
                dst[i] = 0;
            else
                dst[i] = 0xFF000000 | (p & 0xFFFFFF);
        }
        // Isolated opaque specks inside the key colour (noise in the 2003 art): invisible single pixels
        // at 100 %, but halos once the sprite is enlarged for a higher DPI.  keep_specks: art whose specks
        // are its own - the mascot's planes trail exhaust - keeps them; a pixel close to the key colour
        // itself is the key colour left in the art, whatever it touches, and goes.
        std::vector<uint32_t> copy(dst, dst + n);
        const bool keyed = key != CLR_INVALID;
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                const size_t i = static_cast<size_t>(y) * w + x;
                const uint32_t p = copy[i];
                if (!p)
                    continue;
                bool noise = false;
                if (keyed && keep_specks) {           // within 64 of the key colour in every channel
                    const uint32_t q = key_pixel;
                    const int reach = 64;
                    const int dr = static_cast<int>((p >> 16) & 0xFF) - static_cast<int>((q >> 16) & 0xFF);
                    const int dg = static_cast<int>((p >> 8) & 0xFF) - static_cast<int>((q >> 8) & 0xFF);
                    const int db = static_cast<int>(p & 0xFF) - static_cast<int>(q & 0xFF);
                    noise = dr <= reach && dr >= -reach && dg <= reach && dg >= -reach && db <= reach && db >= -reach;
                }
                if (noise)
                    dst[i] = 0;
                else if (!keep_specks) {
                    int neighbours = 0;
                    for (int dy = -1; dy <= 1; dy++) {
                        for (int dx = -1; dx <= 1; dx++) {
                            const int nx = x + dx, ny = y + dy;
                            if ((dx || dy) && nx >= 0 && ny >= 0 && nx < w && ny < h && copy[static_cast<size_t>(ny) * w + nx])
                                neighbours++;
                        }
                    }
                    if (neighbours <= 1)
                        dst[i] = 0;
                }
            }
        }
    }
    DeleteObject((HGDIOBJ)tmp);
    return true;
}

bool load_masked_bitmap(Bitmap32& out, int sprite_id, int mask_id) {
    Bitmap32 sprite, mask;
    if (!load_bitmap(sprite, sprite_id, CLR_INVALID) || !load_bitmap(mask, mask_id, CLR_INVALID))
        return false;
    if (sprite.width() != mask.width() || sprite.height() != mask.height())
        return false;
    if (!out.create(sprite.width(), sprite.height()))
        return false;
    const uint32_t* s = sprite.pixels();
    const uint32_t* m = mask.pixels();
    uint32_t* d = out.pixels();
    const size_t n = static_cast<size_t>(sprite.width()) * sprite.height();
    for (size_t i = 0; i < n; i++) {
        // mask black = opaque, white = transparent (the original AND-ed the mask, then OR-ed the sprite)
        const uint32_t lum = ((m[i] & 0xFF) + ((m[i] >> 8) & 0xFF) + ((m[i] >> 16) & 0xFF)) / 3;
        d[i] = lum < 128 ? (0xFF000000 | (s[i] & 0xFFFFFF)) : 0;
    }
    return true;
}

HICON load_icon(int res_id, int size) {
    return (HICON)LoadImageW(app::inst(), MAKEINTRESOURCEW(res_id), IMAGE_ICON, size, size, LR_DEFAULTCOLOR);
}

namespace {

inline int64_t floor_div(int64_t a, int64_t b) {
    int64_t q = a / b;
    return (a % b != 0 && ((a < 0) != (b < 0))) ? q - 1 : q;
}

// Filter weights in 16.16 fixed point.  Cubic (Catmull-Rom) when enlarging, linear when shrinking.
void kernel_weights(int frac, bool linear, int w[4]) {
    if (linear) {
        w[0] = 0; w[1] = 65536 - frac; w[2] = frac; w[3] = 0;
        return;
    }
    const int64_t t1 = frac;
    const int64_t t2 = (t1 * t1) >> 16;
    const int64_t t3 = (t2 * t1) >> 16;
    w[0] = static_cast<int>((-t3 + 2 * t2 - t1) / 2);                   // -0.5t^3 +   t^2 - 0.5t
    w[1] = static_cast<int>((3 * t3 - 5 * t2 + (int64_t(2) << 16)) / 2); //  1.5t^3 - 2.5t^2 + 1
    w[2] = static_cast<int>((-3 * t3 + 4 * t2 + t1) / 2);               // -1.5t^3 + 2 t^2 + 0.5t
    w[3] = static_cast<int>((t3 - t2) / 2);                             //  0.5t^3 - 0.5t^2
}

inline int clampi(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }

}  // namespace

bool resample(Bitmap32& dst, const Bitmap32& src, const Scale& s) {
    const int sw = src.width(), sh = src.height();
    if (sw <= 0 || sh <= 0 || s.num <= 0 || s.den <= 0)
        return false;
    if (s.num == s.den) {
        if (&dst == &src)
            return true;
        return dst.create(sw, sh) && dst.copy_from(src);
    }
    const int dw = MulDiv(sw, s.num, s.den), dh = MulDiv(sh, s.num, s.den);
    if (dw <= 0 || dh <= 0 || !dst.create(dw, dh))
        return false;
    const bool linear = s.num < s.den;
    const uint32_t* sp = src.pixels();
    uint32_t* dp = dst.pixels();
    // destination pixel centre (x+0.5, y+0.5) -> source coordinate (x+0.5)*den/num - 0.5, in 16.16
    for (int y = 0; y < dh; y++) {
        const int64_t fy = floor_div(((static_cast<int64_t>(2 * y + 1) * s.den) << 16), static_cast<int64_t>(2) * s.num) - (int64_t(1) << 15);
        const int iy = static_cast<int>(fy >> 16);
        int wy[4];
        kernel_weights(static_cast<int>(fy & 0xFFFF), linear, wy);
        const int ty[4] = { clampi(iy - 1, 0, sh - 1), clampi(iy, 0, sh - 1), clampi(iy + 1, 0, sh - 1), clampi(iy + 2, 0, sh - 1) };
        for (int x = 0; x < dw; x++) {
            const int64_t fx = floor_div(((static_cast<int64_t>(2 * x + 1) * s.den) << 16), static_cast<int64_t>(2) * s.num) - (int64_t(1) << 15);
            const int ix = static_cast<int>(fx >> 16);
            int wx[4];
            kernel_weights(static_cast<int>(fx & 0xFFFF), linear, wx);
            const int tx[4] = { clampi(ix - 1, 0, sw - 1), clampi(ix, 0, sw - 1), clampi(ix + 1, 0, sw - 1), clampi(ix + 2, 0, sw - 1) };
            int64_t acc[4] = { 0, 0, 0, 0 };
            uint32_t lo[4] = { 255, 255, 255, 255 }, hi[4] = { 0, 0, 0, 0 };
            for (int j = 0; j < 4; j++) {
                if (!wy[j])
                    continue;
                const uint32_t* row = sp + static_cast<size_t>(ty[j]) * sw;
                for (int i = 0; i < 4; i++) {
                    if (!wx[i])
                        continue;
                    const int64_t wgt = static_cast<int64_t>(wx[i]) * wy[j];
                    const uint32_t p = row[tx[i]];
                    const uint32_t c[4] = { p & 0xFF, (p >> 8) & 0xFF, (p >> 16) & 0xFF, p >> 24 };
                    for (int k = 0; k < 4; k++) {
                        acc[k] += wgt * c[k];
                        if (c[k] < lo[k]) lo[k] = c[k];
                        if (c[k] > hi[k]) hi[k] = c[k];
                    }
                }
            }
            uint32_t out[4];
            for (int k = 0; k < 4; k++) {
                // Signed, and limited to the range of the neighbouring samples: the cubic kernel
                // overshoots, and an unchecked negative value turned into 255 on every scaled edge
                // (magenta / green fringes).
                int64_t v = acc[k] >> 32;
                if (v < static_cast<int64_t>(lo[k]))
                    v = lo[k];
                else if (v > static_cast<int64_t>(hi[k]))
                    v = hi[k];
                out[k] = static_cast<uint32_t>(v);
            }
            // premultiplied rule: a colour channel may never exceed alpha.  One over (255 with alpha
            // 254) is enough for AlphaBlend / DWM to render a bright green speck.
            for (int k = 0; k < 3; k++) {
                if (out[k] > out[3])
                    out[k] = out[3];
            }
            *dp++ = (out[3] << 24) | (out[2] << 16) | (out[1] << 8) | out[0];
        }
    }
    return true;
}

// ---------------------------------------------------------------- 24-bpp GDI scratch canvas
bool Canvas::create(int w, int h) {
    destroy();
    if (w <= 0 || h <= 0)
        return false;
    BITMAPINFO bi;
    memset(&bi, 0, sizeof(bi));
    bi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bi.bmiHeader.biWidth = w;
    bi.bmiHeader.biHeight = -h;
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 24;
    bi.bmiHeader.biCompression = BI_RGB;
    void* bits = NULL;
    HBITMAP bmp = CreateDIBSection(NULL, &bi, DIB_RGB_COLORS, &bits, NULL, 0);
    if (!bmp || !bits) {
        if (bmp)
            DeleteObject((HGDIOBJ)bmp);
        return false;
    }
    HDC dc = CreateCompatibleDC(NULL);
    if (!dc) {
        DeleteObject((HGDIOBJ)bmp);
        return false;
    }
    old_ = SelectObject(dc, (HGDIOBJ)bmp);
    bmp_ = bmp; dc_ = dc; bits_ = bits; w_ = w; h_ = h;
    memset(bits, 0, static_cast<size_t>((w * 3 + 3) & ~3) * h);
    return true;
}

void Canvas::destroy() {
    if (dc_) {
        if (old_)
            SelectObject(dc_, old_);
        DeleteDC(dc_);
    }
    if (bmp_)
        DeleteObject((HGDIOBJ)bmp_);
    bmp_ = NULL; dc_ = NULL; old_ = NULL; bits_ = NULL; w_ = h_ = 0;
}

namespace {
inline int canvas_stride(int w) { return (w * 3 + 3) & ~3; }
}

void Canvas::copy_rgb_from(const Bitmap32& src) {
    if (w_ != src.width() || h_ != src.height())
        return;
    const int stride = canvas_stride(w_);
    const uint32_t* s = src.pixels();
    uint8_t* base = static_cast<uint8_t*>(bits_);
    for (int y = 0; y < h_; y++) {
        uint8_t* row = base + static_cast<size_t>(y) * stride;
        for (int x = 0; x < w_; x++, s++) {
            row[x * 3] = static_cast<uint8_t>(*s);             // B
            row[x * 3 + 1] = static_cast<uint8_t>((*s) >> 8);  // G
            row[x * 3 + 2] = static_cast<uint8_t>((*s) >> 16); // R
        }
    }
}

void Canvas::commit(Bitmap32& target, const Bitmap32& alpha_src) {
    if (w_ != target.width() || h_ != target.height() || w_ != alpha_src.width() || h_ != alpha_src.height())
        return;
    const int stride = canvas_stride(w_);
    const uint32_t* a = alpha_src.pixels();
    uint32_t* t = target.pixels();
    const uint8_t* base = static_cast<uint8_t*>(bits_);
    for (int y = 0; y < h_; y++) {
        const uint8_t* row = base + static_cast<size_t>(y) * stride;
        for (int x = 0; x < w_; x++, a++, t++) {
            const uint32_t rgb = row[x * 3] | (row[x * 3 + 1] << 8) | (row[x * 3 + 2] << 16);
            const uint32_t alpha = *a >> 24;
            if (rgb == (*a & 0xFFFFFF))
                *t = *a;                                     // untouched: keep the sprite pixel (and its alpha)
            else if (alpha == 255)
                *t = 0xFF000000 | rgb;                       // GDI drew here: opaque
            else
                // the sprite decides how opaque the pixel stays (a needle reaching over a transparent
                // part of a clock face stays invisible, like the original's window region did)
                *t = (alpha << 24) | ((((rgb & 0xFF) * alpha + 127) / 255))
                                   | ((((rgb >> 8) & 0xFF) * alpha + 127) / 255) << 8
                                   | ((((rgb >> 16) & 0xFF) * alpha + 127) / 255) << 16;
        }
    }
}

void draw_to_hdc(HDC hdc, const Bitmap32& src, int x, int y) {
    if (src.empty())
        return;
    BLENDFUNCTION bf = { AC_SRC_OVER, 0, 255, AC_SRC_ALPHA };
    AlphaBlend(hdc, x, y, src.width(), src.height(), src.dc(), 0, 0, src.width(), src.height(), bf);
}

bool write_frame_dump(const wchar_t* path, const Bitmap32& frame) {
    if (frame.empty())
        return false;
    const std::wstring part = std::wstring(path) + L".part";
    FILE* f = _wfopen(part.c_str(), L"wb");
    if (!f)
        return false;
    const uint32_t w = static_cast<uint32_t>(frame.width()), h = static_cast<uint32_t>(frame.height());
    // A serial after the pixels: the harness can then tell a frame written anew from the previous one
    // still on disk - it never sees a half-written file, but two equal frames look alike.
    static uint32_t serial = 0;
    const uint32_t s = ++serial;
    bool ok = fwrite("YKD1", 1, 4, f) == 4 && fwrite(&w, 4, 1, f) == 1 && fwrite(&h, 4, 1, f) == 1
              && fwrite(frame.bytes(), 4, static_cast<size_t>(w) * h, f) == static_cast<size_t>(w) * h
              && fwrite(&s, 4, 1, f) == 1;
    ok = (fclose(f) == 0) && ok;
    if (!ok)
        return false;
    // The screenshot harness reads the file while the app goes on replacing it, and a reader holding
    // it - or opening it at the instant of the rename - has the replacing rename refused (measured with
    // a reader that shares delete: 2681 of 80000 renames).  A frame lost here would leave the harness
    // pairing the frame before with the state written after the new one: try again.  (Measured the
    // same way with the writer retrying a millisecond later: 40000 renames, none lost, at most 4 tries.)
    for (int attempt = 0;; attempt++) {
        if (MoveFileExW(part.c_str(), path, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) != 0)
            return true;
        if (attempt >= 200)
            return false;
        Sleep(5);
    }
}

}  // namespace gdi
