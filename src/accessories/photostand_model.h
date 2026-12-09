// The photo stands' geometry, with no window in it: the frame the originals composed, the EXIT plate's
// place and looks, and where a picture goes - all as recorded in tests/golden/photostand_frames.txt.
#pragma once

namespace photostand {

enum { kPlate = 101, kStripsUpright = 102, kStripsAcross = 103, kPicture = 1000, kStyleCount = 3 };
enum { kRopSrcCopy = 0x00CC0020 };
enum { kMaxPlanBlits = 5 };

struct Rect {
    int x, y, w, h;
};

// One blit of a recorded plan, as the originals issued it
struct Blit {
    int x, y, w, h, bmp, sx, sy;
    unsigned rop;
};

struct Layout {
    int width, height;                 // the window
    int strip;                         // how wide the frame's four strips are
    int pitch;                         // style i reads its strips pitch * i into the sheets
    Rect plate[kStyleCount];           // the EXIT plate's rectangle per style ...
    int plate_row[kStyleCount];        // ... and its row in the plate sheet
};

const Layout& LayoutOf(int variant);   // 1 or 2

// What the frame leaves visible of what is behind it.
Rect Opening(const Layout& L);

// The originals' WM_PAINT, blit for blit: the picture (when there is one: at its own size, centred on
// the canvas, the way C divides) and then the four strips of frame style `style` over it.  The across
// strips are blitted the window's full width from a narrower bitmap; GDI leaves what lies beyond the
// bitmap alone.  -> how many blits were written
int BuildPlan(const Layout& L, int style, int picture_w, int picture_h, Blit* plan, int max_blits);

// Where the remake shows a picture of w x h: at its own size when it fits the opening, as the
// originals placed it - otherwise shrunk to fit (they let the frame crop it instead).
Rect PlacePicture(const Layout& L, int w, int h);

// The EXIT plate's look in the window's coordinates: shown, or pressed (one column to the right).
Blit PlateFace(const Layout& L, int style, bool pressed);

// The hit test: -1 outside the window, 1 (HTCLIENT) on the plate of the style shown, 2 (HTCAPTION)
// everywhere else - the originals' face was dragged by everywhere, the plate being a child window.
int HitTest(const Layout& L, int style, int x, int y);

}  // namespace photostand
