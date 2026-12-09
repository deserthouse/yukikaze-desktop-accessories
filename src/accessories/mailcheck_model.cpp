#include "mailcheck_model.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

namespace mailcheck {

namespace {

// The original's float pi / 180 (0x3C8EFA35), as exactly a double holds it: its thread multiplied the
// heading in degrees by this before fsin / fcos.
const double kDegree = 0.01745329238474369;

// The original's _ftol: truncation towards zero.
inline int Trunc(double v) { return static_cast<int>(v); }

// The first bitmap of an airframe's seventeen frames.
int FirstFrame(int airframe) { return airframe == kMaven ? 104 : 123; }

}  // namespace

int FrameId(int airframe, int frame) {
    if (frame < 0 || frame >= kFrames)
        return 0;
    return FirstFrame(airframe) + frame;
}

void StepMath(int speed, int angle, int* dx, int* dy) {
    const double radians = static_cast<double>(angle) * kDegree;
    *dx = Trunc(static_cast<double>(speed) * cos(radians));
    *dy = Trunc(static_cast<double>(speed) * sin(radians));
}

unsigned TimerPeriod(int minutes) {
    return static_cast<unsigned>(minutes) * 60000u;
}

Model::Model() {
    Start(kSylph, 0, kIntervalDefault, 1920, 1080);
}

void Model::Start(int airframe, int sound, int interval, int screen_w, int screen_h) {
    airframe_ = airframe;
    sound_ = sound;
    interval_ = interval;
    screen_w_ = screen_w;
    screen_h_ = screen_h;
    shown_ = -1;                                  // nothing is loaded until mail is found
    memset(frames_, 0, sizeof(frames_));
    memset(&f_, 0, sizeof(f_));
    flying_ = false;
}

bool Model::Command(int menu_id) {
    if (menu_id != kMenuSylph && menu_id != kMenuMaven)
        return false;
    airframe_ = menu_id == kMenuMaven ? kMaven : kSylph;
    return true;                                  // ... and the window saves the settings
}

Outcome Model::Check(int result, bool flying) {
    Outcome out;
    if (result > 99)
        result = 99;
    out.count = result;
    if (result < 0) {
        // the original stopped the timer, said what was wrong in a box, and armed the timer again
        out.stop_timer = true;
        out.box = result == -2 ? kBoxConnection : (result >= -7 && result <= -5 ? kBoxSettings : kBoxSystem);
        out.rearm = true;
        out.period = TimerPeriod(interval_);
        return out;
    }
    if (result == 0)
        return out;
    // the other airframe than the one loaded (or none at all): seventeen bitmaps, and the window cut to
    // the first of them at once
    if (airframe_ != shown_) {
        shown_ = airframe_;
        for (int i = 0; i < kFrames; i++)
            frames_[i] = FrameId(airframe_, i);
        out.reload = true;
        out.region = 0;
    }
    f_.x = screen_w_;                             // the right edge of the screen ...
    f_.y = screen_h_ - 180;                       // ... 180 pixels above its bottom
    f_.count = f_.state = f_.frame = 0;
    f_.speed = 5;
    f_.angle = 180;                               // flying left
    f_.stop = screen_w_ - screen_w_ / 6;           // a sixth of the way in from the right ...
    f_.limit = (screen_w_ - 82) / 2;              // ... and about the middle of the screen: there it dives
    out.placed = true;
    out.x = f_.x;
    out.y = f_.y;
    out.start_thread = !flying;                   // a plane already in the air starts over from there
    out.sound = sound_;
    flying_ = true;
    return out;
}

bool Model::Tick() {
    switch (f_.state) {
        case 0:                                   // accelerating to 14 pixels a tick, as far as its stop
            f_.speed = f_.speed + 2 > 14 ? 14 : f_.speed + 2;
            if (f_.x > f_.stop)
                break;
            f_.state = 1;
            f_.frame = 1;
            f_.speed = 0;
            break;
        case 1:
            f_.count++;
            if (f_.count % 3 != 0)
                break;
            f_.state = 2;
            f_.frame = 2;
            break;
        case 2:
            f_.count++;
            if (f_.count % 3 != 0)
                break;
            f_.state = 3;
            f_.frame = 3;
            f_.count = 0;
            break;
        case 3:                                   // a small animation where it stopped ...
            f_.count++;
            if (f_.count <= 20)
                break;
            f_.state += 2;                        // ... (to 5: no step ever selects 4)
            f_.frame += 2;
            f_.count = 0;
            break;
        case 5:
            f_.count++;
            if (f_.count % 3 != 0)
                break;
            f_.state = 6;
            f_.frame = 0;
            break;
        case 6:                                   // accelerating to 20, as far as its limit: then nose down
            f_.speed = f_.speed + 2 > 20 ? 20 : f_.speed + 2;
            if (f_.x > f_.limit)
                break;
            f_.state = 7;
            f_.frame = 6;
            f_.speed = 16;
            break;
        case 7:                                   // the loop: a full turn in 36 ticks, a frame every third
            f_.angle += 10;
            if (f_.angle == 540) {
                f_.state = 8;
                f_.frame = 0;
                f_.angle = 180;
                break;
            }
            if (f_.angle % 30 != 0)
                break;
            f_.frame++;
            if (f_.frame == 17) {
                f_.frame = 0;
                f_.speed -= 2;
            } else if (f_.frame < 11) {
                f_.speed -= 2;                    // ... slower through the top of the loop ...
            } else {
                f_.speed += 2;                    // ... faster again down its other side
            }
            break;
        case 8:                                   // level again, 3 pixels a tick faster, off to the left
            f_.speed += 3;
            break;
        default:
            break;
    }
    int dx, dy;
    StepMath(f_.speed, f_.angle, &dx, &dy);
    f_.x += dx;
    f_.y += dy;
    if (f_.x + kWidth >= 0)
        return true;
    flying_ = false;                              // off the screen's left: the window is parked, the thread ends
    return false;
}

int ParseInterval(const char* text) {
    int i = 0;
    while (text[i] == ' ' || text[i] == '\t' || text[i] == '\n' || text[i] == '\v' || text[i] == '\f' ||
           text[i] == '\r')
        i++;
    bool negative = false;
    if (text[i] == '+' || text[i] == '-') {
        negative = text[i] == '-';
        i++;
    }
    unsigned value = 0;
    while (text[i] >= '0' && text[i] <= '9') {
        value = value * 10u + static_cast<unsigned>(text[i] - '0');
        i++;
    }
    return static_cast<int>(negative ? 0u - value : value);
}

int SpinValue(const char* text, int delta) {
    const int value = ParseInterval(text) - delta;
    if (value < kIntervalMin)
        return kIntervalMax;
    if (value > kIntervalMax)
        return kIntervalMin;
    return value;
}

// The text an out-of-range interval is replaced with: the last one the spin agreed to, as "%2d".
void IntervalText(int value, char* out) {
    sprintf(out, "%2d", value);
}

Point DialogPosition(int screen_w, int screen_h, const bool* has, const int* value) {
    Point p;
    p.x = has[0] ? value[0] : (screen_w - 291) / 2;
    p.y = has[1] ? value[1] : (screen_h - 276) / 2;
    const int desktop_w = has[2] ? value[2] : screen_w;
    const int desktop_h = has[3] ? value[3] : screen_h;
    if (desktop_w != screen_w || desktop_h != screen_h) {     // saved on another screen: the middle again
        p.x = (screen_w - 291) / 2;
        p.y = (screen_h - 276) / 2;
    }
    return p;
}

void PositionEntries(int left, int top, int screen_w, int screen_h, char (*out)[16]) {
    sprintf(out[0], "%d", left);
    sprintf(out[1], "%d", top);
    sprintf(out[2], "%d", screen_w);
    sprintf(out[3], "%d", screen_h);
}

void DecodeLegacy(const unsigned char* file, int size, Legacy* out) {
    memset(out->block, 0, kLegacySize);           // what lies behind a short file is what was there: zeros
    const int n = size > kLegacySize ? kLegacySize : (size > 0 ? size : 0);
    memcpy(out->block, file, static_cast<size_t>(n));
    for (int i = 0; i < kLegacyStrings; i++)
        out->block[i] ^= 0xC0;
}

const unsigned char* LegacyString(const Legacy& block, int field, int* length) {
    static const int at[3] = { 0, 256, 320 };
    const int from = at[field < 0 || field > 2 ? 0 : field];
    int end = from;
    while (end < kLegacySize && block.block[end] != 0)
        end++;
    *length = end - from;
    return block.block + from;
}

}  // namespace mailcheck
