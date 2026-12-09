#include "mascot_model.h"
#include <string.h>

namespace mascot {

namespace {

const double kPi = 3.141592653589793;
const double kTwoPi = 6.283185307179586;
const double kTenDegrees = 0.17453292519943295;
const double kTwentyDegrees = 0.3490658503988659;

// The original added and multiplied in 32-bit integers; what overflowed, wrapped.
inline unsigned U32(int v) { return static_cast<unsigned>(v); }
inline int Wrap(unsigned v) { return static_cast<int>(v); }
inline int Add(int a, int b) { return Wrap(U32(a) + U32(b)); }
inline unsigned Squared(unsigned v) { return v * v; }

// The original's _ftol: truncation towards zero.
inline int Trunc(double v) { return static_cast<int>(v); }

// (sector -> direction, bank), the original's table at 0x40b1a0: headings in degrees, 0 = up, clockwise.
const int kSectors[12][2] = {
    { 1, 1 }, { 1, 0 }, { 2, 0 }, { 3, 0 }, { 4, 0 }, { 5, 0 }, { 5, 1 }, { 5, 2 }, { 4, 2 }, { 3, 2 }, { 2, 2 }, { 1, 2 },
};

// The cosine of the angle between two vectors - or 1.0 where either is next to nothing (as the original
// tested: less than half a unit long, or no number at all).
double CosBetween(int ax, int ay, int bx, int by) {
    const double la = sqrt(static_cast<double>(Squared(U32(ax)) + Squared(U32(ay))));
    const double lb = sqrt(static_cast<double>(Squared(U32(bx)) + Squared(U32(by))));
    if (!(la >= 0.5) || !(lb >= 0.5))
        return 1.0;
    return static_cast<double>(Wrap(U32(ax) * U32(bx) + U32(ay) * U32(by))) / (la * lb);
}

}  // namespace

bool Within(int x0, int y0, int x1, int y1, int r) {
    return Wrap(Squared(U32(x1) - U32(x0)) + Squared(U32(y1) - U32(y0))) < Wrap(Squared(U32(1 + r)));
}

// The circle's centre is (0, 120) for a target below the plane and (0, -120) for one above it - as the
// original wrote it.
bool Beside(int x, int y) {
    if (y >= 0)
        return sqrt(static_cast<double>(Squared(U32(x)) + Squared(U32(y) - 120u))) >= 120.0;
    return sqrt(static_cast<double>(Squared(U32(x)) + Squared(U32(y) + 120u))) < 120.0;
}

int FrameId(int type, int slot) {
    if (slot < 0 || slot >= kSlots)
        return 0;
    // three banks of seven frames, each closed by one single frame
    static const int singles[2][kBanks] = { { 124, 126, 123 }, { 151, 152, 148 } };
    const int bank = slot / kDirections, direction = slot % kDirections;
    if (direction < kDirections - 1)
        return (type == kSylph ? 101 : 127) + 7 * bank + direction;
    return singles[type == kSylph ? 0 : 1][bank];
}

void HeadingFrame(float angle, int* direction, int* bank) {
    // the original: (int)(angle * (float)57.29578), then the sector by 15, 45, ..., 315
    const int degree = Trunc(static_cast<double>(angle) * static_cast<double>(57.2957763671875f));
    static const int bounds[11] = { 15, 45, 75, 105, 135, 165, 195, 225, 255, 285, 315 };
    int sector = 0;
    while (sector < 11 && degree >= bounds[sector])
        sector++;
    if (sector == 11 && degree >= 345)
        sector = 0;                               // 345 .. 360 is the first sector again
    *direction = kSectors[sector][0];
    *bank = kSectors[sector][1];
}

// One step towards (tx, ty): 0 = it stays where it is (too close), 1 = onwards, 2 / 3 = a banking turn.
int Step(Flight& f, int tx, int ty) {
    const double a = f.angle;
    const int vx = Trunc(cos(a + kPi) * 256.0);           // where its nose points, as a whole number
    const int vy = Trunc(sin(a + kPi) * 256.0);
    const int dx = Add(tx, -f.x), dy = Add(ty, -f.y);
    const double to_target = atan2(static_cast<double>(dy), static_cast<double>(dx));
    const double dist = sqrt(static_cast<double>(Squared(U32(dx)) + Squared(U32(dy))));
    if (dist < 20.0)
        return 0;
    if (!(CosBetween(dx, dy, vx, vy) < cos(kTwentyDegrees))) {     // already pointing within 20 degrees of it
        const int step = dist < 150.0 ? 10 : 30;                  // the last 150 pixels slowly
        f.x = Add(f.x, Trunc(cos(a - kPi) * static_cast<double>(step)));
        f.y = Add(f.y, Trunc(sin(a - kPi) * static_cast<double>(step)));
        f.angle = static_cast<float>(fmod(to_target + kPi + kTwoPi, kTwoPi));
        return 1;
    }
    // A turn of 10 degrees about a pivot just behind the plane: (-20, +1) one way, (-20, -1) the other.
    // Which way: what it did last (case 3 keeps on turning that way), else whether its target lies beside
    // it.  The pivot's place is the original's arithmetic: cosine and sine of 100 degrees, times 120.
    const double k100 = 1.7453292519943295;
    int pivot_x, pivot_y, turn;
    double delta;
    bool tight = f.kase == 3;
    if (f.kase == 0 || f.kase == 1) {
        // its target, seen from the plane: (x cos a - y sin a, -(x sin a - y cos a))
        const double c = cos(a), s = sin(a);
        const int rx = Trunc(dx * c - dy * s);
        const int ry = -Trunc(dx * s - dy * c);
        tight = Beside(rx, ry);
    }
    if (tight) {
        pivot_x = Trunc(cos(-k100) * 120.0);                        // -20
        pivot_y = Trunc((sin(-k100) + 1.0) * 120.0);                // 1
        delta = -kTenDegrees;
        turn = 3;
    } else {
        pivot_x = Trunc(cos(k100) * 120.0);                         // -20
        pivot_y = Trunc(sin(k100) * 120.0 - 120.0);                 // -1
        delta = kTenDegrees;
        turn = 2;
    }
    const double t = -a, c = cos(t), s = sin(t);
    f.x = Add(f.x, Trunc(pivot_x * c - pivot_y * s));
    f.y = Add(f.y, Trunc(-(pivot_x * s + pivot_y * c)));
    f.angle = static_cast<float>(fmod(delta + a + kTwoPi, kTwoPi));
    return turn;
}

Model::Model() {
    f_.x = f_.y = 0;
    Start(kSylph, kMouse, 1, 1920, 1080);
}

void Model::Start(int type, int action, unsigned seed, int screen_w, int screen_h) {
    memset(&f_, 0, sizeof(f_));
    f_.type = type;
    f_.action = action;
    f_.x = screen_w;                 // the original opened its window at the right edge of the screen
    seed_ = seed;
    screen_w_ = screen_w;
    screen_h_ = screen_h;
    cursor_x_ = cursor_y_ = 0;
    foreground_known_ = foreground_none_ = foreground_self_ = false;
    has_tray_ = true;                // the task bar is there, at the bottom, until told otherwise
    foreground_.left = foreground_.top = foreground_.right = foreground_.bottom = 0;
    tray_.left = 0;                 // the task bar at the bottom of the screen, until a tick says otherwise
    tray_.top = screen_h - 40;
    tray_.right = screen_w;
    tray_.bottom = screen_h;
    memset(&stack_rect_, 0, sizeof(stack_rect_));
    moves_ = 0;
    reshaped_ = false;
}

void Model::SetScreen(int screen_w, int screen_h) {
    screen_w_ = screen_w;
    screen_h_ = screen_h;
}

Rect Model::SelfRect() const {
    Rect r = { f_.x, f_.y, f_.x + kWidth, f_.y + kHeight };
    return r;
}

int Model::Rand() {                  // the original's: its CRT's rand()
    seed_ = seed_ * 214013u + 2531011u;
    return static_cast<int>((seed_ >> 16) & 0x7FFF);
}

void Model::Tick(const Desktop& d) {
    moves_ = 0;
    reshaped_ = false;
    int px, py;                                    // its prey
    if (f_.action == kMouse) {
        if (d.cursor_known) {
            cursor_x_ = d.cursor_x;
            cursor_y_ = d.cursor_y;
        }
        px = cursor_x_;
        py = cursor_y_;
    } else {
        // The foreground window's top-left corner; the task bar's where the foreground is none, the
        // mascot itself, or hangs over the screen's top or below its bottom.  With no rectangle to be had
        // at all (no foreground window and no task bar) it goes for the last rectangle it was told of:
        // the original went for whatever its stack still held from the message before.
        if (d.foreground_known) {
            foreground_known_ = !d.foreground_none;
            foreground_none_ = d.foreground_none;
            foreground_self_ = d.foreground_self;
            foreground_ = d.foreground;
        }
        if (d.tray_known) {
            has_tray_ = !d.tray_none;
            if (!d.tray_none)
                tray_ = d.tray;
        }
        Rect rc = stack_rect_;
        if (!foreground_none_ && foreground_known_)
            rc = foreground_self_ ? SelfRect() : foreground_;
        if (foreground_self_ || foreground_none_ || rc.top <= 0 || rc.top > screen_h_) {
            if (has_tray_)
                rc = tray_;
            if (rc.top < 0) {                      // a task bar above the screen: the screen's bottom corner is the prey
                const int bottom = screen_h_;
                if (rc.right > screen_w_) {
                    px = 0;
                    py = bottom;
                } else {
                    int left = rc.left;
                    if (left < 0) {
                        left = rc.right;
                        rc.left = left;
                    }
                    px = left;
                    py = bottom;
                }
                stack_rect_ = rc;
                goto have;
            }
        }
        px = rc.left;
        py = rc.top;
    have:
        stack_rect_ = rc;
    }

    if (f_.state != 0) {
        if (f_.tx != px || f_.ty != py) {          // its prey moved: after it again
            f_.state = 0;
            f_.count = 0;
            return;
        }
    } else if (Within(px, py, f_.x, f_.y, 30)) {   // the prey is within reach: it holds still over it ...
        f_.count += 5;
        if (f_.count > 90) {                       // ... bobbing
            f_.y = Add(f_.y, Trunc(sin(static_cast<double>(f_.count)) * 3.0));
            moves_++;
        }
        if (f_.count < 490)
            return;
        // ... until it has had enough: it caught it, and picks where to fly to next
        f_.state = 1;
        f_.tx = px;
        f_.ty = py;
        f_.patience = 0;
        f_.mode = 0;
        if (Rand() % 10 == 0) {                    // one time in ten: straight off the screen
            f_.mode = 1;
            if (Rand() % 2 == 0) {
                f_.dx = -269;
                f_.dy = Rand() % (screen_h_ - kHeight);
                f_.side = 1;
            } else {
                f_.dx = screen_w_ + 150;
                f_.dy = Rand() % (screen_h_ - kHeight);
                f_.side = 0;
            }
        } else {                                  // otherwise somewhere on the screen
            f_.dx = Rand() % (screen_w_ - kWidth);
            f_.dy = Rand() % (screen_h_ - kHeight);
        }
        return;
    }

    if (f_.state != 0) {                           // flying at its exit point: arrived there (or gave up)?
        if (!Within(f_.dx, f_.dy, f_.x, f_.y, 30) && f_.patience < 150) {
            f_.patience++;
        } else if (f_.mode == 1 || f_.mode == 2) { // it went off one side: come back in from the other
            f_.mode++;
            if (f_.side == 0) {
                f_.side = 1;
                f_.dx = -269;
            } else {
                f_.side = 0;
                f_.dx = screen_w_ + 150;
            }
            f_.dy = Rand() % (screen_h_ - kHeight);
            f_.patience = 0;
        } else {
            f_.mode = 0;
            if (Rand() % 10 != 0) {               // nine times in ten: somewhere else on the screen, at least
                for (int tries = 0; tries < 10; tries++) {   // at least 251 pixels away (ten tries at most)
                    f_.dx = Rand() % (screen_w_ - kWidth);
                    f_.dy = Rand() % (screen_h_ - kHeight);
                    if (!Within(f_.x, f_.y, f_.dx, f_.dy, 250))
                        break;
                }
            } else {                             // once: off the screen first
                f_.mode = 1;
                if (Rand() % 2 == 0) {
                    f_.dx = -269;
                    f_.side = 1;
                } else {
                    f_.dx = screen_w_ + 150;
                    f_.side = 0;
                }
                f_.dy = Rand() % (screen_h_ - kHeight);
            }
            f_.patience = 0;
        }
    }

    f_.count = 0;
    // The original nudged its direction and bank here before it stepped.  What the step comes to replaces
    // both (below) unless it comes to nothing, which takes a target within 20 pixels of the plane - so no
    // flight ever shows this.  It is kept as the original had it.
    switch (f_.direction % kDirections) {
        case 0:
            f_.direction++;
            break;
        case 6:
            f_.direction--;
            break;
        case 7:
            if (f_.bank != 1)
                f_.direction -= 4;
            break;
        default:
            if (f_.direction == 2 && f_.bank == 1) {
                f_.direction = 2;
                f_.bank = 0;
            } else if (f_.direction == 3 && f_.bank == 1) {
                f_.direction = 4;
                f_.bank = 0;
            } else if (f_.direction == 4 && f_.bank == 1) {
                f_.direction = 2;
                f_.bank = 2;
            } else if (f_.direction == 7 && f_.bank == 1) {
                f_.direction = 4;
                f_.bank = 2;
            }
            break;
    }
    const int k = Step(f_, f_.state != 0 ? f_.dx : px, f_.state != 0 ? f_.dy : py);
    f_.kase = k;
    if (k == 0)
        return;
    HeadingFrame(f_.angle, &f_.direction, &f_.bank);
    if (k == 1) {
        // coming up on its target: level its wings
        const bool settled = f_.state == 1 ? Within(f_.dx, f_.dy, f_.x, f_.y, 150) : Within(px, py, f_.x, f_.y, 150);
        if (!settled) {
            switch (f_.direction % kDirections) {
                case 1:
                    f_.direction--;
                    break;
                case 5:
                    f_.direction++;
                    break;
                case 3:
                    if (f_.bank != 1)
                        f_.direction += 4;
                    break;
                default:
                    if (f_.direction == 2) {
                        if (f_.bank == 0) {
                            f_.direction = 2;
                            f_.bank = 1;
                        } else if (f_.bank == 2) {
                            f_.direction = 4;
                            f_.bank = 1;
                        }
                    } else if (f_.direction == 4) {
                        if (f_.bank == 0) {
                            f_.direction = 3;
                            f_.bank = 1;
                        } else if (f_.bank == 2) {
                            f_.direction = 7;
                            f_.bank = 1;
                        }
                    }
                    break;
            }
        }
    }
    moves_++;                                    // SetWindowPos
    reshaped_ = true;                            // ... the region of the frame shown, a repaint
}

void Model::Command(int menu_id) {
    const int type = f_.type;
    switch (menu_id) {
        case kMenuMouse:
            f_.action = kMouse;
            break;
        case kMenuWindow:
            f_.action = kWindow;
            break;
        case kMenuSylph:
            f_.type = kSylph;
            break;
        case kMenuMaven:
            f_.type = kMaven;
            break;
        default:
            break;
    }
    moves_ = 0;
    // the other airframe: every frame is loaded again and the window cut to the one it shows, at once
    reshaped_ = f_.type != type;
}

}  // namespace mascot
