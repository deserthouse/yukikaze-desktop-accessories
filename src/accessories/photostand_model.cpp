#include "photostand_model.h"

namespace photostand {

namespace {

const Layout kLayouts[2] = {
    { 500, 400, 33, 66, { { 407, 374, 69, 21 }, { 412, 376, 56, 14 }, { 411, 375, 57, 16 } }, { 0, 22, 37 } },
    { 300, 240, 20, 40, { { 244, 224, 42, 14 }, { 247, 225, 34, 9 }, { 247, 225, 34, 10 } }, { 0, 15, 25 } }
};

bool inside(const Rect& r, int x, int y) {
    return x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;
}

}  // namespace

const Layout& LayoutOf(int variant) {
    return kLayouts[variant == 1 ? 0 : 1];
}

Rect Opening(const Layout& L) {
    const Rect r = { L.strip, L.strip, L.width - 2 * L.strip, L.height - 2 * L.strip };
    return r;
}

int BuildPlan(const Layout& L, int style, int picture_w, int picture_h, Blit* plan, int max_blits) {
    if (max_blits < 5)
        return 0;
    int n = 0;
    if (picture_w > 0 && picture_h > 0) {
        Blit& b = plan[n++];
        b.x = (L.width - picture_w) / 2;                 // a half that does not split is truncated towards zero
        b.y = (L.height - picture_h) / 2;
        b.w = picture_w;
        b.h = picture_h;
        b.bmp = kPicture;
        b.sx = b.sy = 0;
        b.rop = kRopSrcCopy;
    }
    plan[n++] = { 0, 0, L.strip, L.height, kStripsUpright, L.pitch * style, 0, kRopSrcCopy };
    plan[n++] = { L.width - L.strip, 0, L.strip, L.height, kStripsUpright, L.pitch * style + L.strip, 0, kRopSrcCopy };
    plan[n++] = { L.strip, 0, L.width, L.strip, kStripsAcross, 0, L.pitch * style, kRopSrcCopy };
    plan[n++] = { L.strip, L.height - L.strip, L.width, L.strip, kStripsAcross, 0, L.pitch * style + L.strip,
                  kRopSrcCopy };
    return n;
}

Rect PlacePicture(const Layout& L, int w, int h) {
    Rect r = { 0, 0, 0, 0 };
    if (w <= 0 || h <= 0)
        return r;
    const int ow = L.width - 2 * L.strip, oh = L.height - 2 * L.strip;
    int tw = w, th = h;
    if (w > ow || h > oh) {
        // shrunk until it fits: the dimension that overhangs most decides, the other follows
        if (static_cast<long long>(w) * oh > static_cast<long long>(h) * ow) {
            tw = ow;
            th = static_cast<int>((static_cast<long long>(h) * ow + w / 2) / w);
        } else {
            th = oh;
            tw = static_cast<int>((static_cast<long long>(w) * oh + h / 2) / h);
        }
        if (tw < 1)
            tw = 1;
        if (th < 1)
            th = 1;
    }
    r.w = tw;
    r.h = th;
    r.x = (L.width - tw) / 2;
    r.y = (L.height - th) / 2;
    return r;
}

Blit PlateFace(const Layout& L, int style, bool pressed) {
    const Rect& p = L.plate[style];
    const Blit b = { p.x, p.y, p.w, p.h, kPlate, pressed ? p.w + 1 : 0, L.plate_row[style], kRopSrcCopy };
    return b;
}

int HitTest(const Layout& L, int style, int x, int y) {
    if (x < 0 || y < 0 || x >= L.width || y >= L.height)
        return -1;
    return inside(L.plate[style], x, y) ? 1 : 2;
}

}  // namespace photostand
