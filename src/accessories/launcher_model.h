// The launcher's layout and logic, with no window in it: where its ten buttons stand and how they look,
// which variant of each kind is selected and how the menu picks it, what a click starts - all as
// recorded in tests/golden/launcher_frames.txt from the original LAUNCHER.EXE.
#pragma once
#include <string>

namespace launcher {

enum { kBackground = 102, kPressed = 103, kShown = 104, kButtons = 10, kButton = 24 };
enum { kRopSrcCopy = 0x00CC0020 };
enum { kWidth = 150, kHeight = 58 };
// The kinds, in the order of their buttons
enum Kind { kAnalog = 0, kDigital, kCalendar, kCalculator, kMailCheck, kMascot, kPhotoStand, kWallpaper, kSliding, kRounding };
// The originals' ids: the buttons are controls 2000 .., the menu entries start at 40002 (the clocks' four
// sizes) and 40006 (large / small)
enum { kButtonFirst = 2000, kMenuSizeFirst = 40002, kMenuBigFirst = 40006, kMenuExit = 40001 };
// DRAWITEMSTRUCT.itemState as the original's buttons were asked
enum { kOdsSelected = 0x0001, kOdsFocus = 0x0010 };

struct Rect {
    int x, y, w, h;
};

// One blit, as the original issued it
struct Blit {
    int x, y, w, h, bmp, sx, sy;
    unsigned rop;
};

// One of the ten kinds
struct KindInfo {
    const wchar_t* name;        // the remake's accessory: analog0 .., calendar1 .. where `numbered`, else as is
    const char* program;        // what the original started (printf: the variant's number where `numbered`)
    const char* folder;         // ... in this folder of its installation
    int variants;               // how many the kind has (0 = one program, whatever the ini says)
    int numbered;               // the variant's number starts here; -1 = one program
};

const KindInfo& Info(int button);

Rect ButtonRect(int button);                // in the window: 24 x 24, two rows of five
int ButtonAt(int x, int y);                 // the button at a point of the window, -1 = none
// The face's hit test: -1 outside, 1 (HTCLIENT) on a button, 2 (HTCAPTION) everywhere else - the original
// was dragged by all of its face, the buttons being child windows of their own.
int HitTest(int x, int y);

// The face's WM_PAINT
Blit Background();
// One button's look in its own rectangle: the original showed a button pressed (sheet 103) only while
// DRAWITEMSTRUCT.itemState had ODS_SELECTED and ODS_FOCUS both, shown (sheet 104) otherwise.
bool PressedLook(unsigned item_state);
Blit Face(int button, bool pressed);

int Variants(int button);                   // how many the kind has: 4, 4, 2, 2, 1, 1, 2, 1, 1, 1
int DefaultType(int button);                // what [launcher] type<n> says when it says nothing
// The menu a right click on the button offers: the id of its first entry (0 = the button has none) and
// how many entries it has
int MenuFirst(int button);
int MenuCount(int button);
int RadioEntry(int button, int type);       // the entry the radio mark is on while `type` is selected
// The variant an entry of that menu selects; -1 = the entry is not one of the button's own
int TypeOfEntry(int button, int id);

// What the original started for a click on `button` with variant `type` selected; false = nothing (the
// kind has no such variant).
bool OriginalProgram(int button, int type, std::string* file, std::string* folder);
// The remake's accessory for the same click (false as above).
bool Accessory(int button, int type, std::wstring* name);
// Whether that kind is in the archive the remake was made of (the wallpaper and the two puzzles were not).
bool InArchive(int button);
// Shown greyed out, and taking no presses: the buttons whose kind is not in the archive.
bool Greyed(int button);

// A greyed tile keeps its bevel and has the interior of its shown tile in grey: each pixel's luminance, kept
// kGreyedContrast per cent of its distance from the button's face colour.
enum { kButtonFace = 0x00C0C0C0, kGreyedContrast = 45, kBevel = 2 };
unsigned GreyedPixel(unsigned colour);        // 0x00RRGGBB -> 0x00VVVVVV (the surfaces' order)

// A rectangle by its edges, as RECT has them
struct Edges {
    int left, top, right, bottom;
};

// How far past an edge a drag may go before the rectangle is put flush to it (the original's 5 pixels)
enum { kDragMargin = 5 };

// While the launcher is dragged (WM_MOVING), its rectangle is kept inside the screen as the original kept
// it: a side more than `margin` pixels past an edge of `bounds` is put flush to that edge - left and
// top first, then right and bottom.  (The original took the taskbar's place into account, which changes
// nothing on one screen and goes wild on two; the remake keeps to this rule over the whole desktop.)
void Dragged(Edges* window, const Edges& bounds, int margin = kDragMargin);

}  // namespace launcher
