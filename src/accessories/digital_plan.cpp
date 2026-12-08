#include "digital_plan.h"

namespace digital {

namespace {

const Layout kLayouts[VariantCount] = {
    { 504, 190, 286, 103, 16, 38, 36, 39, { { 220, 103 }, { 251, 103 }, { 298, 103 }, { 333, 103 }, { 364, 119 }, { 383, 119 } } },
    { 307, 118, 174, 65, 14, 21, 22, 22, { { 135, 65 }, { 153, 65 }, { 185, 65 }, { 206, 65 }, { 224, 72 }, { 236, 72 } } },
    { 230, 89, 130, 49, 11, 15, 16, 16, { { 102, 49 }, { 115, 49 }, { 139, 49 }, { 154, 49 }, { 167, 54 }, { 176, 54 } } },
    { 185, 71, 105, 39, 8, 13, 14, 14, { { 81, 39 }, { 92, 39 }, { 111, 39 }, { 124, 39 }, { 135, 43 }, { 142, 43 } } },
};

}  // namespace

bool Plan::Equals(const Plan& other) const {
    for (int d = 0; d < DigitCount; d++) {
        const Cell& a = cell[d];
        const Cell& b = other.cell[d];
        if (a.sx != b.sx || a.sy != b.sy || a.mask != b.mask || a.glyph != b.glyph || a.x != b.x || a.y != b.y)
            return false;
    }
    return true;
}

const Layout& LayoutOf(int variant) {
    return kLayouts[variant >= 0 && variant < VariantCount ? variant : 0];
}

FlipClock::FlipClock(int variant)
    : variant_(variant >= 0 && variant < VariantCount ? variant : 0) {
    Reset(0, 0, 0);
}

void FlipClock::Reset(int h, int m, int s) {
    shown_[0] = h;
    shown_[1] = m;
    shown_[2] = s;
    count_[0] = count_[1] = count_[2] = 0;
}

const Plan& FlipClock::Frame(int h, int m, int s) {
    const Layout& layout = LayoutOf(variant_);
    for (int d = 0; d < DigitCount; d++) {
        const int group = d / 2;
        const int v = shown_[group];
        const int row = count_[group];
        const bool ones = d % 2 == 1;
        int column = ones ? v % 10 : v / 10;
        // Which sheet cell the digit comes from.  The counter (row) only counts where the digit is
        // actually about to change - and never when the shown value equals the current second, a
        // quirk of the original: the ones digit jumps instead of flapping on a 0 -> 1 roll-over.
        int flip = 0;
        if (ones) {
            if (group == 0 && shown_[0] == 23 && shown_[1] == 59 && shown_[2] == 59)
                column = 10;                                     // the day's 3 -> 0 flap
            if (v != s)
                flip = row;
        } else if (v % 10 == 9 || (group == 0 && v == 23)) {    // tens: 09->10, 19->20 and 23->00
            flip = row;
        }
        Cell& c = plan_.cell[d];
        c.x = layout.digits[d].x;
        c.y = layout.digits[d].y;
        c.w = layout.cell_w - 1;
        c.h = layout.cell_h - 1;
        c.mask = kMaskIds[d];
        c.glyph = kGlyphIds[d];
        c.sx = column * layout.cell_w;
        c.sy = flip * layout.cell_h;
    }
    // then the latches catch up, one repaint at a time
    const int actual[3] = { h, m, s };
    for (int g = 0; g < 3; g++) {
        if (shown_[g] == actual[g])
            continue;
        if (++count_[g] == FlipSteps) {
            count_[g] = 0;
            shown_[g] = actual[g];
        }
    }
    return plan_;
}

}  // namespace digital
