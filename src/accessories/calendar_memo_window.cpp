#include "calendar_memo_window.h"
#include "calendar.h"
#include "../app/dialog.h"
#include "../app/settings.h"
#include "calendar_art.h"
#include "calendar_memo.h"

namespace {

const wchar_t kClassName[] = L"Yukikaze.memo";
enum { kTimerAutosave = 1 };
const UINT kAutosaveMs = 2000;                 // a memo is written this long after the last keystroke
// the edit's font: the original's 14 pixel "ＭＳ ゴシック" where it exists, else the UI font of the language
const wchar_t* const kGothic[] = { L"\xFF2D\xFF33\x30B4\x30B7\x30C3\x30AF", L"MS Gothic", NULL };

HRGN OpaqueRegion(const gdi::Bitmap32& s) {
    // every horizontal run of pixels that count as paper (alpha >= 128 at a scaled size)
    std::vector<RECT> rects;
    for (int y = 0; y < s.height(); y++) {
        const uint32_t* row = s.pixels() + static_cast<size_t>(y) * s.width();
        for (int x = 0; x < s.width();) {
            if ((row[x] >> 24) < 128) {
                x++;
                continue;
            }
            int x1 = x;
            while (x1 < s.width() && (row[x1] >> 24) >= 128)
                x1++;
            RECT r = { x, y, x1, y + 1 };
            rects.push_back(r);
            x = x1;
        }
    }
    std::vector<BYTE> data(sizeof(RGNDATAHEADER) + rects.size() * sizeof(RECT), 0);
    RGNDATA* rg = reinterpret_cast<RGNDATA*>(&data[0]);
    rg->rdh.dwSize = sizeof(RGNDATAHEADER);
    rg->rdh.iType = RDH_RECTANGLES;
    rg->rdh.nCount = static_cast<DWORD>(rects.size());
    rg->rdh.nRgnSize = static_cast<DWORD>(rects.size() * sizeof(RECT));
    rg->rdh.rcBound.right = s.width();
    rg->rdh.rcBound.bottom = s.height();
    if (!rects.empty())
        memcpy(rg->Buffer, &rects[0], rects.size() * sizeof(RECT));
    return ExtCreateRegion(NULL, static_cast<DWORD>(data.size()), rg);
}

}  // namespace

MemoWindow::MemoWindow(HWND owner, int variant)
    : owner_(owner), hwnd_(NULL), edit_(NULL), font_(NULL), variant_(variant), year_(0), month_(0), day_(0),
      dirty_(false), broken_(false), told_(false) {
    Create();
}

MemoWindow::~MemoWindow() {
    if (hwnd_)
        DestroyWindow(hwnd_);
}

LRESULT CALLBACK MemoWindow::WndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    MemoWindow* self = reinterpret_cast<MemoWindow*>(GetWindowLongPtrW(hwnd, GWLP_USERDATA));
    if (msg == WM_NCCREATE) {
        CREATESTRUCTW* cs = reinterpret_cast<CREATESTRUCTW*>(lp);
        self = static_cast<MemoWindow*>(cs->lpCreateParams);
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(self));
        if (self)
            self->hwnd_ = hwnd;
    }
    return self ? self->Handle(msg, wp, lp) : DefWindowProcW(hwnd, msg, wp, lp);
}

bool MemoWindow::Create() {
    const int v = variant_;
    // the paper is chroma-keyed: exactly its non-key pixels were the original's window region
    if (!gdi::load_bitmap(paper_, calendar_art::res_id(v, calendar::kMemoPaper), CLR_DEFAULT)
            || !gdi::load_bitmap(digits_, calendar_art::res_id(v, calendar::kMemoDigits), CLR_INVALID)
            || !gdi::load_bitmap(buttons_, calendar_art::res_id(v, calendar::kMemoButtons), CLR_INVALID))
        return false;
    const calendar::MemoLayout& l = calendar::MemoLayoutOf();
    if (paper_.width() != l.w || paper_.height() != l.h || !frame_.create(l.w, l.h)) {
        app::Log(L"memo: art missing or not of the expected size (paper %dx%d, digits %dx%d, buttons %dx%d)",
                 paper_.width(), paper_.height(), digits_.width(), buttons_.width());
        return false;
    }

    WNDCLASSEXW wc;
    memset(&wc, 0, sizeof(wc));
    wc.cbSize = sizeof(wc);
    wc.style = CS_DBLCLKS;
    wc.lpfnWndProc = &MemoWindow::WndProc;
    wc.hInstance = app::inst();
    wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW);
    wc.lpszClassName = kClassName;
    RegisterClassExW(&wc);                 // ERROR_CLASS_ALREADY_EXISTS is fine (the class survives the process)

    // Owned by its calendar: above it, and gone with it.  The scale is set up once hwnd_ exists.
    if (!CreateWindowExW(WS_EX_TOOLWINDOW, kClassName, i18n::Tr(i18n::S_calendar_memo_title),
                         WS_POPUP | WS_CLIPCHILDREN, 0, 0, l.w, l.h, owner_, NULL, app::inst(), this)) {
        app::Log(L"memo: CreateWindowEx failed: %lu", GetLastError());
        return false;
    }
    // The original's edit, down to its limit.  (It had no scroll bar, so a memo longer than the pad
    // could not be read to its end: see FitScrollbar.)
    RECT logical = { l.edit.x, l.edit.y, l.edit.x + l.edit.w, l.edit.y + l.edit.h };
    const RECT e = app::S(logical);
    edit_ = CreateWindowExW(0, L"EDIT", NULL, WS_CHILD | WS_VISIBLE | ES_MULTILINE | ES_WANTRETURN | ES_AUTOVSCROLL,
                            e.left, e.top, e.right - e.left, e.bottom - e.top, hwnd_,
                            reinterpret_cast<HMENU>(static_cast<INT_PTR>(calendar::kMemoEdit)), app::inst(), NULL);
    if (!edit_) {
        app::Log(L"memo: the edit could not be made: %lu", GetLastError());
        DestroyWindow(hwnd_);
        return false;
    }
    SendMessageW(edit_, EM_SETLIMITTEXT, calendar_memo::kMaxChars, 0);
    Place();
    return true;
}

// The frame at the window's scale, for the screen: opaque, as a window with a region has no alpha.
void MemoWindow::UpdateShown() {
    gdi::resample(shown_, frame_, app::scale());
    // the semi-transparent rim of the resampled paper is paper as far as the screen is concerned
    const size_t n = static_cast<size_t>(shown_.width()) * shown_.height();
    uint32_t* p = shown_.pixels();
    for (size_t i = 0; i < n; i++)
        if ((p[i] >> 24) >= 128)
            p[i] = 0xFF000000 | (p[i] & 0xFFFFFF);
}

// Everything that depends on the scale: the window's size and region, the edit's rectangle and font.
void MemoWindow::Place() {
    const calendar::MemoLayout& l = calendar::MemoLayoutOf();
    SIZE logical = { l.w, l.h };
    const SIZE size = app::S(logical);
    Compose();
    UpdateShown();
    SetWindowPos(hwnd_, NULL, 0, 0, size.cx, size.cy, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);
    HRGN region = OpaqueRegion(shown_);      // what the original cut from the paper's colour key
    if (region)
        SetWindowRgn(hwnd_, region, TRUE);   // the system owns the region from here

    RECT edit = { l.edit.x, l.edit.y, l.edit.x + l.edit.w, l.edit.y + l.edit.h };
    const RECT e = app::S(edit);
    SetWindowPos(edit_, NULL, e.left, e.top, e.right - e.left, e.bottom - e.top, SWP_NOZORDER | SWP_NOACTIVATE);
    const wchar_t* face = NULL;
    int point_size = 9;
    bool gothic = false;
    for (int i = 0; kGothic[i] && !gothic; i++)
        gothic = i18n::Current() == i18n::Japanese && app::FontInstalled(kGothic[i]);
    if (gothic)
        face = kGothic[1];
    else
        app::UiFont(&face, &point_size);      // the height below is the original's, whatever the face's size
    HFONT font = CreateFontW(-app::S(14), 0, 0, 0, FW_NORMAL, FALSE, FALSE, FALSE, DEFAULT_CHARSET, OUT_DEFAULT_PRECIS,
                             CLIP_DEFAULT_PRECIS, gothic ? ANTIALIASED_QUALITY : CLEARTYPE_QUALITY, DEFAULT_PITCH | FF_DONTCARE,
                             face);
    if (!font)
        font = (HFONT)GetStockObject(DEFAULT_GUI_FONT);
    SendMessageW(edit_, WM_SETFONT, reinterpret_cast<WPARAM>(font), MAKELPARAM(TRUE, 0));
    if (font_)
        DeleteObject(font_);
    font_ = font;
    FitScrollbar();
}

// The original's edit had no scroll bar: a memo longer than the pad could not be read to its end.
// One appears when the memo outgrows the pad and goes again when it fits - so a memo that fits keeps
// the pad's whole original width.  (With the bar the text is narrower, so it never stops being needed
// by appearing; without it the text is wider, so it never starts being needed by disappearing.)
void MemoWindow::FitScrollbar() {
    if (!edit_ || !font_)
        return;
    RECT rc;
    GetClientRect(edit_, &rc);
    HDC dc = GetDC(edit_);
    const HGDIOBJ old = SelectObject(dc, font_);
    TEXTMETRICW tm;
    const bool metric = GetTextMetricsW(dc, &tm) != FALSE;
    SelectObject(dc, old);
    ReleaseDC(edit_, dc);
    if (!metric || tm.tmHeight + tm.tmExternalLeading <= 0)
        return;
    const int lines = static_cast<int>(SendMessageW(edit_, EM_GETLINECOUNT, 0, 0));
    const bool want = lines > rc.bottom / (tm.tmHeight + tm.tmExternalLeading);
    const LONG style = GetWindowLongW(edit_, GWL_STYLE);
    if (want == ((style & WS_VSCROLL) != 0))
        return;
    SetWindowLongW(edit_, GWL_STYLE, want ? style | WS_VSCROLL : style & ~WS_VSCROLL);
    SetWindowPos(edit_, NULL, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED);
}

void MemoWindow::ScaleChanged() {
    if (hwnd_)
        Place();
}

// A blit of the original's plan, on the colour channels only: nothing is ever drawn outside the
// paper's own pixels.
void MemoWindow::Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy) {
    for (int j = 0; j < h; j++) {
        const int ty = y + j, ssy = sy + j;
        if (ty < 0 || ty >= frame_.height() || ssy < 0 || ssy >= src.height())
            continue;
        for (int i = 0; i < w; i++) {
            const int tx = x + i, ssx = sx + i;
            if (tx < 0 || tx >= frame_.width() || ssx < 0 || ssx >= src.width() || !frame_.opaque(tx, ty))
                continue;
            frame_.set_pixel(tx, ty, 0xFF000000 | (src.pixel(ssx, ssy) & 0xFFFFFF));
        }
    }
}

// The original's frame: paper, the date, then the two buttons (which it kept as child windows).
void MemoWindow::Compose() {
    frame_.copy_from(paper_);
    calendar::Blit plan[calendar::kMaxMemoBlits];
    const int count = year_ ? calendar::BuildMemoFrame(year_, month_, day_, plan) : 0;
    for (int i = 1; i < count; i++)
        Draw(plan[i].x, plan[i].y, plan[i].w, plan[i].h, digits_, plan[i].sx, plan[i].sy);
    const calendar::MemoLayout& l = calendar::MemoLayoutOf();
    for (int i = 0; i < 2; i++) {
        const calendar::Button& b = l.button[i];
        const bool pressed = press_.looks_pressed(b.id);
        Draw(b.rect.x, b.rect.y, b.rect.w, b.rect.h, buttons_, pressed ? b.pressed_x : b.normal_x,
             pressed ? b.pressed_y : b.normal_y);
    }
}

void MemoWindow::Repaint() {
    if (!hwnd_)
        return;
    Compose();
    UpdateShown();
    InvalidateRect(hwnd_, NULL, FALSE);
    UpdateWindow(hwnd_);
    Dump();
}

void MemoWindow::Paint(HDC dc) {
    if (!shown_.empty())
        BitBlt(dc, 0, 0, shown_.width(), shown_.height(), shown_.dc(), 0, 0, SRCCOPY);
}

int MemoWindow::ButtonAt(int x, int y) const {
    const calendar::MemoLayout& l = calendar::MemoLayoutOf();
    for (int i = 0; i < 2; i++) {
        const calendar::Rect& r = l.button[i].rect;
        if (x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h)
            return l.button[i].id;
    }
    return 0;
}

void MemoWindow::Press(int button) {
    if (button == calendar::kMemoSave)
        Save();
    else if (button == calendar::kMemoExit)
        Close(false);
}

void MemoWindow::LoadDay() {
    std::wstring text;
    broken_ = !calendar_memo::Read(settings::dir(), year_, month_, day_, &text);
    if (broken_) {
        // Nothing may be written into a file that was not understood.  The pad says so itself - a
        // read-only, grey edit - instead of holding a memo, and is asked again next time.
        text = i18n::Fmt(i18n::S_calendar_memo_unreadable, year_, month_);
    }
    SetWindowTextW(edit_, text.c_str());
    SendMessageW(edit_, EM_SETSEL, 0, 0);
    SendMessageW(edit_, EM_SCROLLCARET, 0, 0);
    SendMessageW(edit_, EM_SETREADONLY, broken_ ? TRUE : FALSE, 0);
    saved_ = broken_ ? std::wstring() : text;   // (the explanation is not the memo)
    dirty_ = false;
    KillTimer(hwnd_, kTimerAutosave);            // loading the text is not the user typing
    FitScrollbar();
}

// Writes the memo if the edit holds something that is not on disk.  -> it is on disk now.
bool MemoWindow::Save() {
    if (hwnd_)
        KillTimer(hwnd_, kTimerAutosave);
    if (!dirty_ || !edit_)
        return true;
    wchar_t text[calendar_memo::kMaxChars + 2];
    GetWindowTextW(edit_, text, sizeof(text) / sizeof(text[0]));
    if (text == saved_) {
        dirty_ = false;
        return true;
    }
    if (broken_)
        return false;
    if (calendar_memo::Write(settings::dir(), year_, month_, day_, text)) {
        saved_ = text;
        dirty_ = false;
        return true;
    }
    if (!told_) {
        told_ = true;
        app::MessageDlg(hwnd_, i18n::Tr(i18n::S_calendar_memo_unsaved), i18n::Tr(i18n::S_calendar_memo_title), MB_ICONERROR | MB_OK);
    }
    return false;
}

void MemoWindow::Dump() const {
    if (!app::opt().dump.empty())
        gdi::write_frame_dump((app::opt().dump + L".memo").c_str(), frame_);
}

bool MemoWindow::ShowDay(int year, int month, int day) {
    if (!hwnd_)
        return false;
    const bool open = IsWindowVisible(hwnd_) != FALSE;
    if (year_ && !(year_ == year && month_ == month && day_ == day))
        Save();                               // the memo that is on the pad goes to disk before it is replaced
    year_ = year;
    month_ = month;
    day_ = day;
    LoadDay();
    Repaint();
    if (!open) {
        // The original opened the pad to the right of its calendar - or to its left when the screen
        // was not wide enough for that spot - without looking whether the pad would then fit.  Here it
        // goes wherever it fits on the calendar's monitor.
        RECT cal;
        GetWindowRect(owner_, &cal);
        MONITORINFO mi;
        memset(&mi, 0, sizeof(mi));
        mi.cbSize = sizeof(mi);
        RECT work = { 0, 0, GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN) };
        if (GetMonitorInfoW(MonitorFromWindow(owner_, MONITOR_DEFAULTTONEAREST), &mi))
            work = mi.rcWork;
        const int w = app::S(calendar::MemoLayoutOf().w), h = app::S(calendar::MemoLayoutOf().h), gap = app::S(5);
        int x = cal.right + gap;
        if (x + w > work.right)
            x = cal.left - gap - w;
        if (x + w > work.right)
            x = work.right - w;
        if (x < work.left)
            x = work.left;
        int y = cal.top;
        if (y + h > work.bottom)
            y = work.bottom - h;
        if (y < work.top)
            y = work.top;
        SetWindowPos(hwnd_, HWND_TOP, x, y, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW);
    }
    return true;
}

void MemoWindow::Close(bool force) {
    if (!hwnd_)
        return;
    if (!Save() && !force) {
        told_ = true;                         // the reason was given; do not repeat it
        const int answer = app::MessageDlg(hwnd_, i18n::Tr(i18n::S_calendar_memo_close_anyway),
                                           i18n::Tr(i18n::S_calendar_memo_title), MB_ICONWARNING | MB_YESNO | MB_DEFBUTTON2);
        if (answer != IDYES)
            return;
    }
    DestroyWindow(hwnd_);
}

void MemoWindow::Reload() {
    if (hwnd_ && !dirty_)
        LoadDay();
}

LRESULT MemoWindow::Handle(UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
    case WM_NCCREATE:
        return TRUE;
    case WM_NCHITTEST: {                     // the paper drags the pad, as in the original; the buttons take clicks
        LRESULT hit = DefWindowProcW(hwnd_, msg, wp, lp);
        if (hit != HTCLIENT)
            return hit;
        POINT at = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
        ScreenToClient(hwnd_, &at);
        const POINT p = app::ToLogical(at);
        return ButtonAt(p.x, p.y) ? HTCLIENT : HTCAPTION;
    }
    case WM_ERASEBKGND:
        return 1;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(hwnd_, &ps);
        if (dc)
            Paint(dc);
        EndPaint(hwnd_, &ps);
        return 0;
    }
    case WM_LBUTTONDOWN: {
        POINT at = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
        const POINT p = app::ToLogical(at);
        const int id = ButtonAt(p.x, p.y);
        if (id) {                             // the button shows pressed until it is released
            press_.down(id);
            SetCapture(hwnd_);
            Repaint();
        }
        return 0;
    }
    case WM_MOUSEMOVE: {
        POINT at = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
        const POINT p = app::ToLogical(at);
        if (press_.move(ButtonAt(p.x, p.y)))
            Repaint();
        return 0;
    }
    case WM_LBUTTONUP:
        if (press_.pressed()) {
            const int id = press_.up();
            ReleaseCapture();
            Repaint();
            if (id)
                Press(id);
        }
        return 0;
    case WM_CAPTURECHANGED:
        if (press_.pressed()) {               // the capture was taken away mid-press
            press_.cancel();
            Repaint();
        }
        return 0;
    case WM_COMMAND:
        if (LOWORD(wp) == calendar::kMemoEdit && HIWORD(wp) == EN_CHANGE) {
            dirty_ = true;
            SetTimer(hwnd_, kTimerAutosave, kAutosaveMs, NULL);
            FitScrollbar();
        }
        return 0;
    case WM_TIMER:
        if (wp == kTimerAutosave && hwnd_) {
            KillTimer(hwnd_, kTimerAutosave);
            Save();
        }
        return 0;
    case WM_ENDSESSION:
        if (wp)
            Save();
        return 0;
    case WM_DPICHANGED:                      // the pad is drawn at its calendar's scale, which says so itself
        return 0;
    case WM_DESTROY:
        if (hwnd_)
            KillTimer(hwnd_, kTimerAutosave);
        Save();
        if (font_) {
            DeleteObject(font_);
            font_ = NULL;
        }
        PostMessageW(owner_, kMemoClosedMessage, 0, 0);
        hwnd_ = NULL;
        edit_ = NULL;
        return 0;
    }
    return DefWindowProcW(hwnd_, msg, wp, lp);
}
