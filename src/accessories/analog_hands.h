// Geometry of the four analog clock faces, reproduced pixel for pixel from the original
// ANALOG0..3.EXE WM_PAINT code.  The needles were derived with tools/fit_analog_hands.py and are
// verified against the emulator-recorded vectors in tests/golden/analog_hands.txt over every angle
// the clock can ever show (tests/analog_golden_runner.cpp).
#pragma once
#include "../win_compat.h"

namespace analog {

enum Hand { HandHour, HandMinute, HandSecond, HandCount };
enum { VariantCount = 4 };

// The original converts integer degrees with a *single-precision* pi/180 widened to double.  The
// difference matters: sin(90 degrees) comes out as 0.999999999999999, so a 70 px hand truncated to
// integer pixels reaches only 69 px at 12 o'clock.  Keep the constant to stay pixel-identical.
const double kDegToRad = 0.017453293005625408;

// Angles exactly as the original computes them (integer arithmetic, integer division truncates).
inline int HourDeg(int hour, int minute) { return 30 * hour - 90 + minute / 2; }
inline int MinuteDeg(int unit) { return 6 * unit - 90; }      // minute and second hand

// The needle of `hand` on face `variant` at `deg`: four polygon vertices in logical (96-dpi) pixels.
void ComputeHand(int variant, Hand hand, int deg, POINT out[4]);

}  // namespace analog
