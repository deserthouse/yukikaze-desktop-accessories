// Drawing logic of the digital clocks (original CLOCK/DIGITAL0..3.EXE), kept free of windows and
// GDI so the console test can replay the frames recorded from the originals.
//
// The original repaints every 50 ms but latches the time it SHOWS: after the clock moves on, each
// group (hour, minute, second) counts repaints 0..3 and only on the fourth one adopts the new
// value.  Meanwhile every digit of that group is drawn from the animation rows of the OLD digit's
// sheet column - the split-flap animation.  A sheet is 4 rows of cells: row 0 the digit itself,
// rows 1..3 its flap towards the next digit; column 10 of the hour ones sheet is the 3 -> 0 flap
// the day needs, shown only at 23:59:59.
#pragma once
#include "../win_compat.h"

namespace digital {

enum { VariantCount = 4, DigitCount = 6, FlipSteps = 4 };
// digit 0 hour tens, 1 hour ones, 2 minute tens, 3 minute ones, 4 second tens, 5 second ones

// The two bitmaps behind every digit (ids of the original EXE): the one AND-ed first, then the one OR-ed.
const int kMaskIds[DigitCount] = { 104, 107, 109, 111, 113, 115 };
const int kGlyphIds[DigitCount] = { 102, 106, 108, 110, 112, 114 };

struct Layout {
    int plate_w, plate_h;          // the background plate: the whole window
    int colon_x, colon_y, colon_w, colon_h;
    int cell_w, cell_h;            // sheet cell; a digit blits cell_w-1 x cell_h-1 pixels
    POINT digits[DigitCount];      // where each digit is blitted
};

// One digit as the original draws it: BitBlt(destination AND mask) then BitBlt(destination OR
// glyph), same rectangle and the same sheet cell both times.  `mask` / `glyph` are the bitmap ids
// of the original EXE (102..116).
struct Cell {
    int x, y, w, h;
    int mask, glyph;
    int sx, sy;
};

struct Plan {
    Cell cell[DigitCount];
    bool Equals(const Plan& other) const;
};

const Layout& LayoutOf(int variant);

class FlipClock {
public:
    explicit FlipClock(int variant);
    void Reset(int h, int m, int s);                 // the shown time starts settled at h:m:s
    // One timer tick at h:m:s plus the repaint it invalidates.  Returns the plan that was drawn;
    // the shown time and counters carry over to the next frame.
    const Plan& Frame(int h, int m, int s);

private:
    int variant_;
    int shown_[3];                 // hour, minute, second on screen
    int count_[3];                 // repaints since a group fell behind the clock, 0..FlipSteps-1
    Plan plan_;
};

}  // namespace digital
