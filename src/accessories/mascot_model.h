// The mascot's flight, with no window in it: what the original MASCOT.EXE did on its 33 ms tick - where
// the plane goes after the mouse cursor or a window's corner, how it hovers, banks, turns and leaves the
// screen, which of its 24 frames it shows - as recorded in tests/golden/mascot_ticks.txt and
// mascot_frames.txt (its timer procedure and helpers, instruction for instruction).
#pragma once
#include <math.h>

namespace mascot {

enum { kWidth = 119, kHeight = 117, kDirections = 8, kBanks = 3, kSlots = kDirections * kBanks };
enum { kTimerMs = 33 };
enum { kSylph = 0, kMaven = 1 };                 // the two airframes ([mascot] type)
enum { kMouse = 0, kWindow = 1 };                // what it goes for ([mascot] action)

// The original's tray menu entries
enum { kMenuExit = 40001, kMenuMouse = 40002, kMenuWindow = 40003, kMenuSylph = 40006, kMenuMaven = 40007 };

struct Rect {
    int left, top, right, bottom;
};

// What the desktop answers during one tick.  Anything "known" replaces what the tick before had.
struct Desktop {
    bool cursor_known;
    int cursor_x, cursor_y;
    bool foreground_known;          // the foreground window ...
    bool foreground_none;           // ... there is none
    bool foreground_self;           // ... it is the mascot's own window
    Rect foreground;                // ... or the rectangle it covers
    bool tray_known;                // the task bar (Shell_TrayWnd) ...
    bool tray_none;                 // ... FindWindow finds none
    Rect tray;                      // ... or its rectangle
    Desktop() : cursor_known(false), cursor_x(0), cursor_y(0), foreground_known(false), foreground_none(false),
                foreground_self(false), tray_known(false), tray_none(false) {
        foreground.left = foreground.top = foreground.right = foreground.bottom = 0;
        tray.left = tray.top = tray.right = tray.bottom = 0;
    }
};

// Everything the original kept in globals about the flight
struct Flight {
    int x, y;                       // the window's place
    int direction, bank;            // the frame shown: slot = direction + 8 * bank
    float angle;                    // the heading, radians
    int dx, dy;                     // where it is flying to
    int count;                      // its prey has kept still for count ticks (5 a tick)
    int state;                      // 0 = hunting, 1 = at its prey
    int tx, ty;                     // the prey it caught
    int patience;                   // ticks it has been flying at its exit point
    int mode, side;                 // the pattern it is in, the side it left by
    int kase;                       // what the last step towards its target came to
    int type, action;
};

// The original's bitmap of a slot (101..152): three banks of seven frames, each closed by one single frame.
int FrameId(int type, int slot);

// The frame (direction, bank) the original shows for a heading: one of twelve 30-degree sectors.
void HeadingFrame(float angle_radians, int* direction, int* bank);

// Its "is (x0, y0) within r of (x1, y1)": the distance test, with the radius off by one.
bool Within(int x0, int y0, int x1, int y1, int r);

// Its test of whether a target - seen from the plane: x ahead of it, y to its right - lies in the
// 120-pixel circle over its nose; which, as it wrote it, is the circle's outside for a target below it
// and its inside for one above it.
bool Beside(int x, int y);

// One step of the flight towards a target: 0 = it stays where it is (too close), 1 = onwards, 2 / 3 = a
// banking turn.  Moves the flight and turns its heading.
int Step(Flight& flight, int tx, int ty);

// The remake's resource of a frame: the module's id base plus the original's id (IDR_MASCOT_BMP101 = 7101).
enum { kResourceBase = 7101, kFirstFrameId = 101 };
inline int ResourceOf(int frame_id) { return kResourceBase - kFirstFrameId + frame_id; }

class Model {
public:
    Model();
    // A mascot as the original starts one: at the right edge of a screen of `screen_w` x `screen_h`, top,
    // heading 0, hunting, with its rand() seeded with `seed` (theirs: time(0)).
    void Start(int type, int action, unsigned seed, int screen_w, int screen_h);
    // One WM_TIMER: what the desktop answers is `desktop`; the flight and the window follow.
    void Tick(const Desktop& desktop);
    // One tray menu entry about the flight (kMenuMouse / kMenuWindow / kMenuSylph / kMenuMaven); any other
    // id (kMenuExit included) leaves the flight alone.
    void Command(int menu_id);
    // The whole screen, in pixels, changed under it (a display change): its playfield follows.
    void SetScreen(int screen_w, int screen_h);

    const Flight& flight() const { return f_; }
    int slot() const { return f_.direction + kDirections * f_.bank; }
    int frame_id() const { return FrameId(f_.type, slot()); }
    // What the last tick (or an airframe entry) did to its window: how many SetWindowPos calls placed it,
    // and whether it was cut to the shape of the frame it shows (the original set a region and repainted
    // after every step, and at once when the airframe was switched).
    int moves() const { return moves_; }
    bool reshaped() const { return reshaped_; }
    unsigned seed() const { return seed_; }

private:
    int Rand();
    Rect SelfRect() const;

    Flight f_;
    unsigned seed_;
    int screen_w_, screen_h_;
    int cursor_x_, cursor_y_;        // the mouse, as last told
    bool foreground_known_;          // a foreground window whose rectangle is known
    bool foreground_none_, foreground_self_, has_tray_;
    Rect foreground_, tray_;
    Rect stack_rect_;                // the RECT on the original's stack: a failed GetWindowRect left it
    int moves_;
    bool reshaped_;
};

}  // namespace mascot
