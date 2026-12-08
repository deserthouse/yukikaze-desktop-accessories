#include "analog_hands.h"

namespace analog {

namespace {

struct Needle {
    int cx, cy;                 // pivot, logical pixels
    double w;                   // half width of the base
    double l;                   // pivot -> tip
    double t;                   // pivot -> tail
};

// [variant][hand], values of the original's double constants
const Needle kNeedles[VariantCount][HandCount] = {
    { { 198, 185, 8, 70, 9 }, { 198, 185, 7, 90, 8 }, { 198, 185, 3, 95, 7 } },
    { { 120, 110, 6, 35, 8 }, { 120, 110, 5, 50, 8 }, { 120, 110, 2, 60, 8 } },
    { {  90,  82, 5, 30, 7 }, {  90,  82, 4, 40, 7 }, {  90,  82, 2, 45, 7 } },
    { {  73,  66, 4, 26, 6 }, {  73,  66, 4, 33, 6 }, {  73,  66, 2, 38, 6 } },
};

// The original's __ftol: truncate toward zero.  Each product is truncated on its own and the
// integer pivot is added afterwards, which is not the same as rounding the final vertex.
inline int Trunc(double v) { return static_cast<int>(v); }

}  // namespace

void ComputeHand(int variant, Hand hand, int deg, POINT out[4]) {
    const Needle& n = kNeedles[variant][hand];
    const double th = static_cast<double>(deg) * kDegToRad;
    const double s = sin(th);
    const double c = cos(th);
    out[0].x = n.cx + Trunc(n.w * s);      // base, left of the needle
    out[0].y = n.cy - Trunc(n.w * c);
    out[1].x = n.cx + Trunc(n.l * c);      // tip
    out[1].y = n.cy + Trunc(n.l * s);
    out[2].x = n.cx - Trunc(n.w * s);      // base, right of the needle
    out[2].y = n.cy + Trunc(n.w * c);
    out[3].x = n.cx - Trunc(n.t * c);      // tail
    out[3].y = n.cy - Trunc(n.t * s);
}

}  // namespace analog
