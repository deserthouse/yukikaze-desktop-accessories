#include "calendar.h"
#include "../app/dialog.h"
#include "calendar_art.h"
#include "calendar_memo.h"
#include "calendar_memo_window.h"

namespace {

enum { kMenuExit = 40001, kMenuImport = 40002, kTimerToday = 1 };   // the exit id is the original's
const UINT kTodayPeriodMs = 30000;                // how often "today" is read again (the original read it once)
const UINT kRunImport = WM_APP + 2;               // the screenshot harness's stand-in for the menu's import

}  // namespace

Calendar::Calendar(int variant)
    : variant_(variant), layout_(calendar::LayoutOf(variant)), month_(), today_year_(0), today_month_(0),
      today_day_(0), sel_year_(0), sel_month_(0), sel_day_(0) {
}

Calendar::~Calendar() {
}

int Calendar::icon_res_id() const {
    return calendar_art::icon_id(variant_);
}

// The plate is chroma-keyed: exactly its non-key pixels were the original's window region.  The sheets
// are opaque sources.  Anything missing or not of the size the layout reads from leaves the window unshown
// rather than garbled.
bool Calendar::LoadArt() {
    const int v = variant_;
    const char* what = NULL;
    do {
        if (!gdi::load_bitmap(plate_, calendar_art::res_id(v, calendar::kPlate), CLR_DEFAULT))
            what = "plate";
        else if (!gdi::load_bitmap(digits_, calendar_art::res_id(v, calendar::kDigitSheet), CLR_INVALID))
            what = "digit sheet";
        else if (!gdi::load_bitmap(plaque_, calendar_art::res_id(v, calendar::kPlaqueSheet), CLR_INVALID))
            what = "plaque sheet";
        else if (!gdi::load_bitmap(years_, calendar_art::res_id(v, calendar::kYearStrip), CLR_INVALID))
            what = "year strip";
        else if (plate_.width() != layout_.plate_w || plate_.height() != layout_.plate_h)
            what = "plate size";
        else if (digits_.width() < layout_.digit_pitch_x * 31
                 || digits_.height() < layout_.digit_pitch_y * (calendar::kSelectedRow + 2) + layout_.cell_h)
            what = "digit sheet size";
        else if (years_.width() != layout_.year_plaque.w
                 || years_.height() != layout_.year_pitch * (calendar::kLastYear - 2000 + 1))
            what = "year strip size";
        else if (!frame_.create(plate_.width(), plate_.height()))
            what = "frame buffer";
    } while (false);
    if (!what)
        return true;
    app::Log(L"calendar%d: %S missing or not of the expected size (plate %dx%d, digits %dx%d, plaque %dx%d, years %dx%d)",
             variant_, what, plate_.width(), plate_.height(), digits_.width(), digits_.height(), plaque_.width(),
             plaque_.height(), years_.width(), years_.height());
    return false;
}

const gdi::Bitmap32& Calendar::ArtOf(int bitmap_id) const {
    switch (bitmap_id) {
        case calendar::kDigitSheet: return digits_;
        case calendar::kPlaqueSheet: return plaque_;
        case calendar::kYearStrip: return years_;
        default: return plate_;
    }
}

// One BitBlt of the original's plan, on the colour channels only: the alpha stays the plate's, so
// nothing is ever drawn outside the region the original cut from the plate.
void Calendar::Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy, unsigned rop) {
    for (int j = 0; j < h; j++) {
        const int ty = y + j, ssy = sy + j;
        if (ty < 0 || ty >= frame_.height() || ssy < 0 || ssy >= src.height())
            continue;
        for (int i = 0; i < w; i++) {
            const int tx = x + i, ssx = sx + i;
            if (tx < 0 || tx >= frame_.width() || ssx < 0 || ssx >= src.width() || !frame_.opaque(tx, ty))
                continue;
            uint32_t c = frame_.pixel(tx, ty) & 0xFFFFFF, s = src.pixel(ssx, ssy) & 0xFFFFFF;
            if (rop == calendar::kRopSrcCopy)
                c = s;
            else if (rop == calendar::kRopSrcAnd)
                c &= s;
            else
                c |= s;
            frame_.set_pixel(tx, ty, 0xFF000000 | c);
        }
    }
}

void Calendar::Compose() {
    if (frame_.empty())
        return;
    calendar::Blit plan[calendar::kMaxFrameBlits];
    const int count = calendar::BuildFrame(layout_, month_, today_year_, today_month_, today_day_, sel_year_,
                                           sel_month_, sel_day_, plan);
    for (int i = 0; i < count; i++) {
        if (i == 0) {
            frame_.copy_from(plate_);                 // the plate restores every pixel of the frame ...
        } else {
            const calendar::Blit& b = plan[i];        // ... and everything else follows the original's order
            Draw(b.x, b.y, b.w, b.h, ArtOf(b.bmp), b.sx, b.sy, b.rop);
        }
    }
    // the five buttons, which the original kept as owner-drawn child windows over the plate
    for (int i = 0; i < 5; i++) {
        const calendar::Button& b = layout_.button[i];
        const bool pressed = press_.looks_pressed(b.id);
        Draw(b.rect.x, b.rect.y, b.rect.w, b.rect.h, plaque_, pressed ? b.pressed_x : b.normal_x,
             pressed ? b.pressed_y : b.normal_y, calendar::kRopSrcCopy);
    }
}

POINT Calendar::DefaultPosition() const {
    const SIZE size = app::S(SIZE { layout_.plate_w, layout_.plate_h });
    return CenterOfScreen(size.cx, size.cy);          // the original opened the calendar mid-screen
}

void Calendar::OnCreated() {
    wchar_t name[32];
    swprintf(name, L"calendar%d", variant_);
    set_section(name);
    if (!LoadArt())
        return;
    // the month on display when the calendar opens is today's (clamped to the years it can show)
    const SYSTEMTIME t = app::now();
    today_year_ = t.wYear;
    today_month_ = t.wMonth;
    today_day_ = t.wDay;
    int year = t.wYear;
    if (year < calendar::kFirstYear)
        year = calendar::kFirstYear;
    if (year > calendar::kLastYear)
        year = calendar::kLastYear;
    calendar::Build(&month_, year, t.wMonth);
    Resize(layout_.plate_w, layout_.plate_h);
    RestorePositionPx(DefaultPosition());
    TrayAttach(Title());
    SetTimerMs(kTimerToday, kTodayPeriodMs);
    Compose();
    RenderFrame();
    // The screenshot harness: "--show import=<folder>" does what the tray menu's import does after the
    // pick.  (The Open dialog needs a foreground window, which a private desktop has none of.)
    if (app::opt().show.compare(0, 7, L"import=") == 0) {
        show_import_ = app::opt().show.substr(7);
        PostMessageW(hwnd(), kRunImport, 0, 0);
    }
}

void Calendar::OnDestroy() {
    // The pad goes first, and takes the opportunity to save what is on it.
    memo_.reset();
}

void Calendar::OnScaleChanged() {
    if (!plate_.empty())
        Resize(layout_.plate_w, layout_.plate_h);
    if (memo_)
        memo_->ScaleChanged();
}

void Calendar::OnPaint(gdi::Bitmap32& target) {
    if (frame_.empty())
        return;
    // composed at the logical size, then resampled as a whole
    if (app::scale().num == app::scale().den)
        target.copy_from(frame_);
    else
        gdi::resample(target, frame_, app::scale());
}

void Calendar::OnTimer(int id) {
    if (id != kTimerToday)
        return;
    // the day turned over while the calendar was open
    const SYSTEMTIME t = app::now();
    if (t.wYear == today_year_ && t.wMonth == today_month_ && t.wDay == today_day_)
        return;
    today_year_ = t.wYear;
    today_month_ = t.wMonth;
    today_day_ = t.wDay;
    Compose();
    RenderFrame();
}

void Calendar::OnBuildMenu(HMENU menu, POINT /*screen*/) {
    AppendMenuW(menu, MF_STRING, kMenuImport, i18n::Tr(i18n::S_calendar_import_memos));
    AppendMenuW(menu, MF_SEPARATOR, 0, NULL);
    AppendMenuW(menu, MF_STRING, kMenuExit, i18n::Tr(i18n::S_common_exit));
}

void Calendar::OnCommand(int id) {
    if (id == kMenuExit)
        Close();
    else if (id == kMenuImport)
        ImportMemos();
}

// The original's rule: the day grid takes clicks, the rest of the plate is dragged by.  Here the grid
// ends with its 42 cells - the strip right of them, out of which the original read its "day", drags too.
int Calendar::OnHitTest(POINT logical) {
    if (calendar::ButtonAt(layout_, logical.x, logical.y) || calendar::InGrid(layout_, logical.x, logical.y))
        return HTCLIENT;
    return HTCAPTION;
}

bool Calendar::OnMessage(UINT msg, WPARAM, LPARAM lp, LRESULT* result) {
    POINT at = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
    const POINT p = app::ToLogical(at);
    switch (msg) {
    case kRunImport:                                   // the screenshot harness (see OnCreated)
        ImportFolder(show_import_);
        *result = 0;
        return true;
    case kMemoClosedMessage:                            // the pad's EXIT: the day is no longer selected
        sel_year_ = sel_month_ = sel_day_ = 0;
        memo_.reset();
        Compose();
        RenderFrame();
        *result = 0;
        return true;
    case WM_LBUTTONDOWN:
        press_.down(calendar::ButtonAt(layout_, p.x, p.y));
        if (press_.pressed()) {                         // the button shows pressed until it is released
            SetCapture(hwnd());
            Compose();
            RenderFrame();
        } else if (calendar::InGrid(layout_, p.x, p.y)) {
            SelectDay(calendar::DayAt(layout_, month_, p.x, p.y));
        }
        *result = 0;
        return true;
    case WM_MOUSEMOVE:
        if (press_.move(calendar::ButtonAt(layout_, p.x, p.y))) {   // a pressed button follows the cursor, like a real one
            Compose();
            RenderFrame();
        }
        return false;
    case WM_LBUTTONUP:
        if (press_.pressed()) {
            const int id = press_.up();                 // 0 = the cursor had left the button
            ReleaseCapture();
            Compose();
            RenderFrame();
            if (id)
                Press(id);
            *result = 0;
            return true;
        }
        return false;
    case WM_CAPTURECHANGED:                             // the capture was taken away mid-press
        if (press_.pressed()) {
            press_.cancel();
            Compose();
            RenderFrame();
        }
        return false;
    case WM_LBUTTONDBLCLK:                              // the second click of a double click on a day
        *result = 0;
        return true;
    }
    return false;
}

void Calendar::Press(int button_id) {
    if (button_id == calendar::kClose) {
        Close();
        return;
    }
    int year = month_.year, month = month_.month;
    // Step refuses (and leaves the month) at either end of the range, as the original's guards did
    const int action = button_id == calendar::kPrevYear ? calendar::kStepPrevYear
                      : button_id == calendar::kNextYear ? calendar::kStepNextYear
                      : button_id == calendar::kPrevMonth ? calendar::kStepPrevMonth : calendar::kStepNextMonth;
    if (calendar::Step(&year, &month, action))
        ShowMonth(year, month);
}

void Calendar::ShowMonth(int year, int month) {
    calendar::Build(&month_, year, month);
    Compose();
    RenderFrame();
}

void Calendar::SelectDay(int day) {
    // The original's bookkeeping: a click in the grid replaces the selection, an empty cell empties it,
    // and the selection survives a change of month (the paint only marks it in its own month).
    sel_year_ = month_.year;
    sel_month_ = month_.month;
    sel_day_ = day;
    Compose();
    RenderFrame();
    // A day's cell opens the memo pad on it.  An empty cell only empties the selection; the pad, if
    // open, stays as it is.
    if (!day)
        return;
    if (!memo_) {
        memo_.reset(new MemoWindow(hwnd(), variant_));
        if (!memo_->valid()) {
            memo_.reset();
            return;
        }
    }
    memo_->ShowDay(sel_year_, sel_month_, day);
}

// The tray menu's import: the user points at one of the 2003 version's memo files, and every
// <yyyy><mm>.dat beside it is converted.  The files themselves are not touched.
void Calendar::ImportMemos() {
    std::wstring filter = i18n::Tr(i18n::S_calendar_import_memo_files);
    filter.append(L" (*.dat)\0*.dat\0", 15);          // (a literal with a NUL in it would stop at the NUL)
    filter += i18n::Tr(i18n::S_calendar_import_all_files);
    filter.append(L" (*.*)\0*.*\0", 11);
    filter.push_back(L'\0');
    wchar_t file[MAX_PATH] = L"";
    OPENFILENAMEW ofn;
    memset(&ofn, 0, sizeof(ofn));
    ofn.lStructSize = sizeof(ofn);
    ofn.hwndOwner = hwnd();
    ofn.lpstrFilter = filter.c_str();
    ofn.lpstrTitle = i18n::Tr(i18n::S_calendar_import_pick);
    ofn.lpstrFile = file;
    ofn.nMaxFile = MAX_PATH;
    ofn.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_HIDEREADONLY;
    if (!GetOpenFileNameW(&ofn))
        return;
    std::wstring folder(file);
    const size_t slash = folder.find_last_of(L"\\/");
    if (slash == std::wstring::npos)
        folder = L".";
    else
        folder.erase(slash);
    ImportFolder(folder);
}

// After the pick: every <yyyy><mm>.dat in the folder is converted, the outcome is shown, and the pad
// reads its month again.
void Calendar::ImportFolder(const std::wstring& from) {
    const int count = calendar_memo::ImportLegacyFolder(from, settings::dir());
    if (count > 0) {
        app::MessageDlg(hwnd(), i18n::Fmt(i18n::S_calendar_import_done, count).c_str(), i18n::Tr(i18n::S_calendar_import_title),
                        MB_ICONINFORMATION | MB_OK);
    } else {
        app::MsgBox(hwnd(), count < 0 ? i18n::S_calendar_import_failed : i18n::S_calendar_import_none,
                    i18n::S_calendar_import_title, MB_ICONWARNING | MB_OK);
    }
    if (memo_)
        memo_->Reload();
}
