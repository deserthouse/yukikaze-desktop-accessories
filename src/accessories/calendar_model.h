// The month model of the calendars, with no window in it, so that it can be compared line by line
// with the vectors recorded from the originals (tests/golden/calendar_grids.txt) and with the
// Cabinet Office's own holiday list (tests/golden/jp_holidays_official.txt).
//
// Conventions are the originals': weekday 0 = Sunday .. 6 = Saturday; 42 cells in 6 rows of 7,
// column = weekday; day type 0 weekday, 1 Saturday, 2 Sunday, 3 holiday.
#pragma once

namespace calendar {

enum { kFirstYear = 2000, kLastYear = 2099, kCells = 42 };
enum DayType { kWeekday = 0, kSaturday = 1, kSunday = 2, kHoliday = 3 };
enum Action { kStepToday = 0, kStepPrevMonth = 1, kStepNextMonth = 2, kStepPrevYear = 3, kStepNextYear = 4 };

struct Month {
    int year, month, first_weekday, days;
    unsigned char day[kCells];                 // 0 in the cells before the first and after the last day
    unsigned char type[kCells];
};

// The model starts in 2000 (the year 成人の日 and 体育の日 became Mondays); the equinox formula it
// uses is the one good for 1980..2099, so 2099 is the last year.
int DaysInMonth(int year, int month);
int MonthStart(int year, int month);           // day of year, 0-based, of the 1st of `month`
int Weekday(int year, int month, int day);
int VernalEquinox(int year);                   // day of March
int AutumnEquinox(int year);                   // day of September
bool IsOff(int year, int month, int day);      // a day off by the law in force in that year
void Build(Month* out, int year, int month);
// One press of ◀ month / ▶ month / ◀ year / ▶ year, with the guards the originals put in front of
// their month function; false (and nothing moved) at either end of the range.
bool Step(int* year, int* month, int action, int first = kFirstYear, int last = kLastYear);

// ------------------------------------------------------------------ what the originals draw
struct Rect { int x, y, w, h; };
struct Button { int id; Rect rect; int normal_x, normal_y, pressed_x, pressed_y; };   // image sources in the plaque sheet
struct Layout {
    int variant;
    int plate_w, plate_h;
    Button button[5];                          // kClose, kPrevYear, kNextYear, kPrevMonth, kNextMonth
    Rect year_plaque, month_plaque;
    int year_pitch, month_sx, month_pitch;     // source: (0, year_pitch * (year - 2000)), (month_sx, month_pitch * (month - 1))
    int grid_x, grid_y;                         // day grid origin = where the originals' click rectangle starts
    int pitch_x, pitch_y, cell_w, cell_h;
    int digit_pitch_x, digit_pitch_y;          // day numbers: column = day - 1, row = weekday / Saturday / Sunday style
    int today_w, today_h, today_mask_y, today_glyph_y;   // frame drawn around today's cell, at (x - 1, y - 1)
};
enum { kClose = 1000, kPrevYear = 1001, kNextYear = 1002, kPrevMonth = 1003, kNextMonth = 1004 };
const Layout& LayoutOf(int variant);           // 1 or 2

// Bitmap ids of the originals.  The plaque sheet carries year plaques for 2000..2010 only; the year
// strip (not an original resource: tools/export_assets.py extends the plaque sheet's year column to
// 2099 with the original glyphs, 2000..2010 byte for byte) is where the year plaque comes from.
enum { kPlate = 101, kDigitSheet = 102, kPlaqueSheet = 103, kMemoPaper = 104, kMemoButtons = 107, kMemoDigits = 108 };
enum { kYearStrip = 150 };
enum { kRopSrcCopy = 0x00CC0020, kRopSrcAnd = 0x008800C6, kRopSrcPaint = 0x00EE0086 };

struct Blit { int x, y, w, h, bmp, sx, sy; unsigned rop; };
enum { kMaxFrameBlits = 3 + kCells + 3, kMaxMemoBlits = 7 };
// The digit sheet's rows: 0 weekday, 1 Saturday, 2 Sunday (and holidays), and the same three again
// for the selected day (black / light blue / light red on a white tile).
enum { kSelectedRow = 3 };
// The month window, in logical (100 %) pixels: plate, plaques, every day number, and - exactly as the
// original draws it - today's number, the frame's mask and picture, and the number once more on top;
// the selected day (sy, sm, sd) shows the highlighted number instead.  "Today" of 1900-1-1 marks nothing.
// `month.year` must be in kFirstYear..kLastYear, which is what Step keeps it at.
int BuildFrame(const Layout& layout, const Month& month, int today_year, int today_month, int today_day,
               int sel_year, int sel_month, int sel_day, Blit* out);
// The memo window's paper and its printed date; -> number of blits.
int BuildMemoFrame(int year, int month, int day, Blit* out);

// ---- the memo window (the original's "memo"): the paper of BuildMemoFrame, an edit, two buttons
struct MemoLayout {
    int w, h;
    Rect edit;                                    // the multi-line edit
    Button button[2];                             // kMemoSave, kMemoExit; images in the memo button sheet
};
enum { kMemoSave = 1010, kMemoExit = 1011, kMemoEdit = 1012 };
const MemoLayout& MemoLayoutOf();                // the same for both calendars

int ButtonAt(const Layout& layout, int x, int y);                         // button id, or 0
// Inside the rectangle of the 42 cells.  The originals' click rectangle was wider: a strip right of
// the last column and one row below the grid fell into cells 42..48, past their 42-cell array, where
// they "selected" whatever byte lay there; those pixels are not part of the grid here.
bool InGrid(const Layout& layout, int x, int y);
// Day of the cell under (x, y): 0 outside the grid and in a cell that is empty in this month.
int DayAt(const Layout& layout, const Month& month, int x, int y);

}  // namespace calendar
