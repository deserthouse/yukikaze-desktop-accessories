#include "calendar_model.h"
#include <string.h>

namespace calendar {
namespace {

const int kMonthDays[12] = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 };
const int kDaysInYear = 366;

bool Leap(int year) {
    return year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
}

int NthWeekday(int year, int month, int wd, int n) {
    return 1 + (wd - Weekday(year, month, 1) + 7) % 7 + 7 * (n - 1);
}

struct Date { int month, day; };

// Art. 2 as it stood in `year`: every change from 2000 (成人の日 and 体育の日 became Mondays) to the
// Tokyo Games is in here.
int NamedHolidays(int year, Date* out) {
    int n = 0;
    const bool games = year == 2020 || year == 2021;
    const Date days[] = {
        { 1, 1 }, { 2, 11 }, { 4, 29 }, { 5, 3 }, { 5, 5 }, { 11, 3 }, { 11, 23 },
        { 1, NthWeekday(year, 1, 1, 2) },                                     // 成人の日
        { 3, VernalEquinox(year) }, { 9, AutumnEquinox(year) },
        { 7, year >= 2003 ? NthWeekday(year, 7, 1, 3) : 20 },                 // 海の日
        { 9, year >= 2003 ? NthWeekday(year, 9, 1, 3) : 15 },                 // 敬老の日
        { 10, NthWeekday(year, 10, 1, 2) },                                   // 体育の日 / スポーツの日
    };
    for (size_t i = 0; i < sizeof(days) / sizeof(days[0]); i++) {
        if (games && (days[i].month == 7 || days[i].month == 10))             // 海の日 and スポーツの日 moved ...
            continue;
        out[n++] = days[i];
    }
    if (year <= 2018)
        out[n++] = Date{ 12, 23 };                                            // 天皇誕生日 ...
    else if (year >= 2020)
        out[n++] = Date{ 2, 23 };                                             // ... of the present Emperor, since 2020
    if (year >= 2007)
        out[n++] = Date{ 5, 4 };                                              // みどりの日 (4/29 became 昭和の日)
    if (year >= 2016 && !games)
        out[n++] = Date{ 8, 11 };                                             // 山の日
    if (year == 2019) {
        out[n++] = Date{ 5, 1 };                                              // 即位の日
        out[n++] = Date{ 10, 22 };                                            // 即位礼正殿の節
    }
    if (games) {
        out[n++] = Date{ 7, year == 2020 ? 23 : 22 };                         // 海の日
        out[n++] = Date{ 7, year == 2020 ? 24 : 23 };                         // スポーツの日
        out[n++] = Date{ 8, year == 2020 ? 10 : 8 };                          // 山の日
    }
    return n;
}

struct Year {
    int year;
    bool named[kDaysInYear];
    bool off[kDaysInYear];
};

Year g_cache;

const Year& YearTable(int year) {
    if (g_cache.year == year)
        return g_cache;
    Year t;
    memset(&t, 0, sizeof(t));
    t.year = year;
    const int days = MonthStart(year, 12) + kMonthDays[11];
    Date named[24];
    const int count = NamedHolidays(year, named);
    for (int i = 0; i < count; i++) {
        const int index = MonthStart(year, named[i].month) + named[i].day - 1;
        t.named[index] = t.off[index] = true;
    }
    const int jan1 = Weekday(year, 1, 1);
    // art. 3(3): a day between two named holidays.  Until みどりの日 moved to May 4 the text
    // excluded Sundays (May 4, 2003 was a working Sunday); from 2007 on no Sunday can sit between
    // two named holidays, so the later rewording changes nothing.
    for (int i = 1; i < days - 1; i++) {
        if (t.named[i - 1] && t.named[i + 1] && (year >= 2007 || (jan1 + i) % 7 != 0))
            t.off[i] = true;
    }
    // art. 3(2): a day off that falls on a Sunday moves to the nearest later day that is not one
    bool pending = false;
    for (int i = 0; i < days; i++) {
        if (t.off[i]) {
            if ((jan1 + i) % 7 == 0)
                pending = true;
        } else if (pending) {
            t.off[i] = true;
            pending = false;
        }
    }
    g_cache = t;
    return g_cache;
}

Rect MakeRect(int x, int y, int w, int h) {
    Rect r = { x, y, w, h };
    return r;
}

Button MakeButton(int id, int x, int y, int w, int h, int nx, int ny, int px, int py) {
    Button b;
    b.id = id;
    b.rect = MakeRect(x, y, w, h);
    b.normal_x = nx; b.normal_y = ny; b.pressed_x = px; b.pressed_y = py;
    return b;
}

Layout MakeLayout(int variant, int plate_w, int plate_h, const Button* buttons, Rect year_plaque, Rect month_plaque,
                  int year_pitch, int month_sx, int month_pitch, int grid_x, int grid_y,
                  int pitch_x, int pitch_y, int cell_w, int cell_h, int digit_pitch_x, int digit_pitch_y,
                  int today_w, int today_h, int today_mask_y, int today_glyph_y) {
    Layout l;
    memset(&l, 0, sizeof(l));
    l.variant = variant;
    l.plate_w = plate_w;
    l.plate_h = plate_h;
    for (int i = 0; i < 5; i++)
        l.button[i] = buttons[i];
    l.year_plaque = year_plaque;
    l.month_plaque = month_plaque;
    l.year_pitch = year_pitch;
    l.month_sx = month_sx;
    l.month_pitch = month_pitch;
    l.grid_x = grid_x;
    l.grid_y = grid_y;
    l.pitch_x = pitch_x;
    l.pitch_y = pitch_y;
    l.cell_w = cell_w;
    l.cell_h = cell_h;
    l.digit_pitch_x = digit_pitch_x;
    l.digit_pitch_y = digit_pitch_y;
    l.today_w = today_w;
    l.today_h = today_h;
    l.today_mask_y = today_mask_y;
    l.today_glyph_y = today_glyph_y;
    return l;
}

Blit MakeBlit(int x, int y, int w, int h, int bmp, int sx, int sy, unsigned rop) {
    Blit b;
    b.x = x; b.y = y; b.w = w; b.h = h; b.bmp = bmp; b.sx = sx; b.sy = sy; b.rop = rop;
    return b;
}

}  // namespace

int DaysInMonth(int year, int month) {
    if (month < 1 || month > 12)
        return 0;
    return kMonthDays[month - 1] + (month == 2 && Leap(year) ? 1 : 0);
}

int MonthStart(int year, int month) {
    int n = 0;
    for (int m = 0; m < month - 1; m++)
        n += kMonthDays[m];
    return month > 2 && Leap(year) ? n + 1 : n;
}

int Weekday(int year, int month, int day) {
    int y = year, m = month;
    if (m < 3) {                              // January and February belong to the previous year
        m += 12;
        y--;
    }
    return (day + (13 * m + 8) / 5 + y + y / 4 - y / 100 + y / 400) % 7;
}

int VernalEquinox(int year) {
    const int n = year - 2000;
    return static_cast<int>(n * 0.242194 + 20.69115 - n / 4);
}

int AutumnEquinox(int year) {
    const int n = year - 2000;
    return static_cast<int>(n * 0.242194 + 23.09 - n / 4);
}

bool IsOff(int year, int month, int day) {
    if (year < kFirstYear || year > kLastYear || day < 1 || day > DaysInMonth(year, month))
        return false;
    return YearTable(year).off[MonthStart(year, month) + day - 1];
}

void Build(Month* out, int year, int month) {
    memset(out, 0, sizeof(*out));
    out->year = year;
    out->month = month;
    out->first_weekday = Weekday(year, month, 1);
    out->days = DaysInMonth(year, month);
    for (int d = 1; d <= out->days; d++) {
        const int cell = out->first_weekday + d - 1;
        const int wd = cell % 7;
        out->day[cell] = static_cast<unsigned char>(d);
        out->type[cell] = static_cast<unsigned char>(IsOff(year, month, d) ? kHoliday
                                                  : wd == 0 ? kSunday : wd == 6 ? kSaturday : kWeekday);
    }
}

bool Step(int* year, int* month, int action, int first, int last) {
    int y = *year, m = *month;
    switch (action) {
    case kStepPrevMonth:
        if (m > 1) m--; else if (y <= first) return false; else { m = 12; y--; }
        break;
    case kStepNextMonth:
        if (m < 12) m++; else if (y >= last) return false; else { m = 1; y++; }
        break;
    case kStepPrevYear:
        if (y <= first) return false;
        y--;
        break;
    case kStepNextYear:
        if (y >= last) return false;
        y++;
        break;
    default:
        return false;
    }
    *year = y;
    *month = m;
    return true;
}

const Layout& LayoutOf(int variant) {
    static const Button kButtons1[5] = {
        MakeButton(kClose, 158, 7, 34, 16, 0, 174, 0, 191),
        MakeButton(kPrevYear, 72, 10, 6, 9, 0, 154, 14, 154),
        MakeButton(kNextYear, 124, 10, 6, 9, 7, 154, 21, 154),
        MakeButton(kPrevMonth, 44, 207, 6, 9, 0, 164, 14, 164),
        MakeButton(kNextMonth, 155, 207, 6, 9, 7, 164, 21, 164),
    };
    static const Button kButtons2[5] = {
        MakeButton(kClose, 118, 5, 28, 14, 0, 148, 0, 163),
        MakeButton(kPrevYear, 56, 9, 4, 7, 0, 132, 10, 132),
        MakeButton(kNextYear, 95, 9, 4, 7, 5, 132, 15, 132),
        MakeButton(kPrevMonth, 34, 159, 4, 7, 0, 140, 10, 140),
        MakeButton(kNextMonth, 119, 159, 4, 7, 5, 140, 15, 140),
    };
    static const Layout kLayouts[2] = {
        MakeLayout(1, 203, 227, kButtons1, MakeRect(83, 9, 35, 13), MakeRect(52, 203, 101, 18), 14, 36, 19,
                   20, 58, 24, 23, 19, 15, 20, 16, 21, 17, 225, 208),
        MakeLayout(2, 156, 174, kButtons2, MakeRect(63, 7, 29, 11), MakeRect(40, 156, 77, 13), 12, 30, 14,
                   14, 47, 19, 17, 14, 11, 15, 12, 16, 13, 191, 178),
    };
    return kLayouts[variant == 2 ? 1 : 0];
}

int BuildFrame(const Layout& l, const Month& m, int today_year, int today_month, int today_day,
               int sel_year, int sel_month, int sel_day, Blit* out) {
    int n = 0;
    out[n++] = MakeBlit(0, 0, l.plate_w, l.plate_h, kPlate, 0, 0, kRopSrcCopy);
    out[n++] = MakeBlit(l.year_plaque.x, l.year_plaque.y, l.year_plaque.w, l.year_plaque.h, kYearStrip, 0,
                        l.year_pitch * (m.year - 2000), kRopSrcCopy);
    out[n++] = MakeBlit(l.month_plaque.x, l.month_plaque.y, l.month_plaque.w, l.month_plaque.h, kPlaqueSheet,
                        l.month_sx, l.month_pitch * (m.month - 1), kRopSrcCopy);
    for (int i = 0; i < kCells; i++) {
        const int d = m.day[i];
        if (!d)
            continue;
        const int x = l.grid_x + l.pitch_x * (i % 7), y = l.grid_y + l.pitch_y * (i / 7);
        const int style = m.type[i] == kHoliday ? kSunday : m.type[i];
        const int number = l.digit_pitch_x * (d - 1);
        if (m.year == today_year && m.month == today_month && d == today_day) {
            out[n++] = MakeBlit(x, y, l.cell_w, l.cell_h, kDigitSheet, number, l.digit_pitch_y * style, kRopSrcCopy);
            out[n++] = MakeBlit(x - 1, y - 1, l.today_w, l.today_h, kPlaqueSheet, 0, l.today_mask_y, kRopSrcAnd);
            out[n++] = MakeBlit(x - 1, y - 1, l.today_w, l.today_h, kPlaqueSheet, 0, l.today_glyph_y, kRopSrcPaint);
        }
        // the selected day takes its number from the highlighted rows of the sheet instead
        const bool selected = m.year == sel_year && m.month == sel_month && d == sel_day;
        out[n++] = MakeBlit(x, y, l.cell_w, l.cell_h, kDigitSheet, number,
                            l.digit_pitch_y * (style + (selected ? kSelectedRow : 0)), kRopSrcCopy);
    }
    return n;
}

int BuildMemoFrame(int year, int month, int day, Blit* out) {
    const int yy = year - 2000;                // the paper is printed with a "20" already
    int n = 0;
    out[n++] = MakeBlit(0, 0, 226, 304, kMemoPaper, 0, 0, kRopSrcCopy);
    out[n++] = MakeBlit(78, 42, 10, 16, kMemoDigits, 11 * (yy / 10), 0, kRopSrcCopy);
    out[n++] = MakeBlit(89, 42, 10, 16, kMemoDigits, 11 * (yy % 10), 0, kRopSrcCopy);
    if (month >= 10)
        out[n++] = MakeBlit(114, 42, 10, 16, kMemoDigits, 11 * (month / 10), 0, kRopSrcCopy);
    out[n++] = MakeBlit(125, 42, 10, 16, kMemoDigits, 11 * (month % 10), 0, kRopSrcCopy);
    if (day >= 10)
        out[n++] = MakeBlit(149, 42, 10, 16, kMemoDigits, 11 * (day / 10), 0, kRopSrcCopy);
    out[n++] = MakeBlit(160, 42, 10, 16, kMemoDigits, 11 * (day % 10), 0, kRopSrcCopy);
    return n;
}

const MemoLayout& MemoLayoutOf() {
    static const MemoLayout kMemo = {
        226, 304, { 28, 71, 180, 200 },
        { MakeButton(kMemoSave, 140, 281, 35, 16, 0, 0, 0, 17), MakeButton(kMemoExit, 175, 281, 35, 16, 36, 0, 36, 17) }
    };
    return kMemo;
}

int ButtonAt(const Layout& l, int x, int y) {
    for (int i = 0; i < 5; i++) {
        const Rect& r = l.button[i].rect;
        if (x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h)
            return l.button[i].id;
    }
    return 0;
}

bool InGrid(const Layout& l, int x, int y) {
    return x >= l.grid_x && x < l.grid_x + 7 * l.pitch_x && y >= l.grid_y && y < l.grid_y + 6 * l.pitch_y;
}

int DayAt(const Layout& l, const Month& m, int x, int y) {
    if (!InGrid(l, x, y))
        return 0;
    const int col = (x - l.grid_x) / l.pitch_x, row = (y - l.grid_y) / l.pitch_y;
    return m.day[7 * row + col];
}

}  // namespace calendar
