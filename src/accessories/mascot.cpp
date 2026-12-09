#include "mascot.h"
#include "../res/resource_ids.h"
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <utility>
#include <vector>

namespace {

const int kTickTimer = 1;
const int kScriptBatch = 50;          // lines of a recorded flight in one timer message

// One item of the tray menu: text, a radio dot when `radio`, marked when `checked`.
void AddItem(HMENU menu, const wchar_t* text, int id, bool radio, bool checked) {
    MENUITEMINFOW mi;
    memset(&mi, 0, sizeof(mi));
    mi.cbSize = sizeof(mi);
    mi.fMask = MIIM_FTYPE | MIIM_ID | MIIM_STRING | MIIM_STATE;
    mi.fType = radio ? MFT_RADIOCHECK : MFT_STRING;
    mi.fState = checked ? MFS_CHECKED : MFS_UNCHECKED;
    mi.wID = static_cast<UINT>(id);
    mi.dwTypeData = const_cast<wchar_t*>(text);
    InsertMenuItemW(menu, static_cast<UINT>(-1), TRUE, &mi);
}

// "l,t,r,b" as the recorded flights spell a rectangle
bool ReadRect(const char* text, mascot::Rect* r) {
    return sscanf(text, "%d,%d,%d,%d", &r->left, &r->top, &r->right, &r->bottom) == 4;
}

// What one "M x y = ..." / "W fg tray = ..." line of a recorded flight tells the mascot about its desktop
bool DesktopFromLine(const std::string& line, mascot::Desktop* d) {
    int x = 0, y = 0;
    if (line[0] == 'M') {
        if (sscanf(line.c_str(), "M %d %d =", &x, &y) != 2)
            return false;
        d->cursor_known = true;
        d->cursor_x = x;
        d->cursor_y = y;
        return true;
    }
    char foreground[64], tray[64];
    if (line[0] != 'W' || sscanf(line.c_str(), "W %63s %63s =", foreground, tray) != 2)
        return false;
    d->foreground_known = true;
    if (strcmp(foreground, "-") == 0)
        d->foreground_none = true;
    else if (strcmp(foreground, "self") == 0)
        d->foreground_self = true;
    else if (!ReadRect(foreground, &d->foreground))
        return false;
    d->tray_known = true;
    if (strcmp(tray, "-") == 0)
        d->tray_none = true;
    else if (!ReadRect(tray, &d->tray))
        return false;
    return true;
}

}  // namespace

Mascot::Mascot()
    : shown_(0), held_(-1), scripted_(false), play_w_(0), play_h_(0), next_line_(0), ticks_(0) {
    place_scale_.num = place_scale_.den = 1;
    origin_.x = origin_.y = 0;
}

Mascot::~Mascot() {
}

int Mascot::icon_res_id() const {
    return IDR_MASCOT_ICON;
}

// The 24 frames of the airframe the flight shows, their key colour (pixel (0,0)) made transparent -
// and every other pixel kept: the planes carry isolated specks of their own (exhaust), which the
// original showed.  What goes besides the key is the key colour left in the art - specks a few steps
// off it, mostly among the exhaust particles, which the original showed as near-magenta dots.
bool Mascot::LoadFrames() {
    frames_.clear();
    scaled_.clear();
    shown_ = 0;
    for (int slot = 0; slot < mascot::kSlots; slot++) {
        gdi::Bitmap32 frame;
        const int id = mascot::FrameId(model_.flight().type, slot);
        if (!gdi::load_bitmap(frame, mascot::ResourceOf(id), CLR_DEFAULT, true)) {
            app::Log(L"mascot: bitmap %d missing", id);
            return false;
        }
        if (frame.width() != mascot::kWidth || frame.height() != mascot::kHeight) {
            app::Log(L"mascot: bitmap %d is %dx%d, not %dx%d", id, frame.width(), frame.height(), mascot::kWidth,
                     mascot::kHeight);
            return false;
        }
        frames_.push_back(std::move(frame));
    }
    ScaleFrames();
    return true;
}

void Mascot::ScaleFrames() {
    scaled_.clear();
    if (app::scale().num == app::scale().den)
        return;
    for (int slot = 0; slot < mascot::kSlots; slot++) {
        gdi::Bitmap32 big;
        if (!gdi::resample(big, frames_[slot], app::scale())) {
            app::Log(L"mascot: frame %d cannot be scaled to %d/%d", slot, app::scale().num, app::scale().den);
            return;
        }
        scaled_.push_back(std::move(big));
    }
}

void Mascot::OnPaint(gdi::Bitmap32& target) {
    if (frames_.empty())
        return;
    // (the slot can run past the table for one tick when its step comes to nothing: the window then keeps
    // what it showed, as the original's did - it did not repaint either)
    const int slot = held_ >= 0 ? held_ : model_.slot();
    if (slot < 0 || slot >= mascot::kSlots)
        return;
    const gdi::Bitmap32& frame = scaled_.size() == frames_.size() ? scaled_[slot] : frames_[slot];
    if (frame.width() == target.width() && frame.height() == target.height())
        target.copy_from(frame);
    else
        gdi::resample(target, frame, app::scale());
}

void Mascot::ShowFrame() {
    const int id = mascot::FrameId(model_.flight().type, held_ >= 0 ? held_ : model_.slot());
    if (frames_.empty() || id == shown_)
        return;                                    // the original repainted after every step; the same
    shown_ = id;                                   // frame need not go to the screen thirty times a second
    RenderFrame();
}

void Mascot::Place() {
    POINT at = { origin_.x + MulDiv(model_.flight().x, place_scale_.num, place_scale_.den),
                 origin_.y + MulDiv(model_.flight().y, place_scale_.num, place_scale_.den) };
    SetWindowPos(hwnd(), NULL, at.x, at.y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
}

// The original flew over the primary screen and measured it in its own pixels.  Here the whole virtual
// screen is the playfield - a second monitor is more desktop to fly over - and it is measured in the
// pixels of the scale the mascot started with, so that it is the same playfield whatever DPI the
// monitor it happens to be on has.
void Mascot::UpdatePlayfield() {
    origin_.x = GetSystemMetrics(SM_XVIRTUALSCREEN);
    origin_.y = GetSystemMetrics(SM_YVIRTUALSCREEN);
    play_w_ = MulDiv(GetSystemMetrics(SM_CXVIRTUALSCREEN), place_scale_.den, place_scale_.num);
    play_h_ = MulDiv(GetSystemMetrics(SM_CYVIRTUALSCREEN), place_scale_.den, place_scale_.num);
    model_.SetScreen(play_w_, play_h_);
}

POINT Mascot::ToPlayfield(POINT screen) const {
    POINT r = { static_cast<int>(static_cast<int64_t>(screen.x - origin_.x) * place_scale_.den / place_scale_.num),
                static_cast<int>(static_cast<int64_t>(screen.y - origin_.y) * place_scale_.den / place_scale_.num) };
    return r;
}

mascot::Rect Mascot::ToPlayfield(const RECT& screen) const {
    POINT a = { screen.left, screen.top }, b = { screen.right, screen.bottom };
    a = ToPlayfield(a);
    b = ToPlayfield(b);
    mascot::Rect r = { a.x, a.y, b.x, b.y };
    return r;
}

void Mascot::ReadDesktop(mascot::Desktop* d) {
    POINT cursor;
    if (GetCursorPos(&cursor)) {
        cursor = ToPlayfield(cursor);
        d->cursor_known = true;
        d->cursor_x = cursor.x;
        d->cursor_y = cursor.y;
    }
    RECT rc;
    const HWND front = GetForegroundWindow();
    d->foreground_known = true;
    if (!front)
        d->foreground_none = true;
    else if (front == hwnd())
        d->foreground_self = true;
    else if (GetWindowRect(front, &rc))
        d->foreground = ToPlayfield(rc);
    else
        d->foreground_none = true;          // (the original flew at whatever its stack still held)
    const HWND bar = FindWindowW(L"Shell_TrayWnd", NULL);
    d->tray_known = true;
    if (bar && GetWindowRect(bar, &rc))
        d->tray = ToPlayfield(rc);
    else
        d->tray_none = true;
}

void Mascot::Apply(const mascot::Desktop& d) {
    model_.Tick(d);
    if (model_.moves() > 0) {
        Place();
        // (a straight run shows the same frame tick after tick; the screenshot harness wants every place)
        if (!app::opt().dump.empty())
            Present();
    }
    ShowFrame();
    ticks_++;
}

// The flight's state and where its window really is, one line a tick, as the recorded flights spell
// theirs ("x y dir bank angle state count patience mode side tx ty dx dy case moves region frame rand").
void Mascot::LogState(int tick) const {
    const mascot::Flight& f = model_.flight();
    unsigned bits;
    memcpy(&bits, &f.angle, sizeof(bits));
    RECT rc;
    GetWindowRect(hwnd(), &rc);
    app::Log(L"mascot: tick=%d x=%d y=%d dir=%d bank=%d angle=%08x state=%d count=%d patience=%d mode=%d side=%d "
             L"tx=%d ty=%d dx=%d dy=%d case=%d moves=%d region=%d frame=%d rand=%08x win=%ld,%ld,%ld,%ld", tick, f.x, f.y,
             f.direction, f.bank, bits, f.state, f.count, f.patience, f.mode, f.side, f.tx, f.ty, f.dx, f.dy, f.kase,
             model_.moves(), model_.reshaped() ? model_.slot() : -1, model_.frame_id(), model_.seed(), rc.left, rc.top,
             rc.right, rc.bottom);
}

bool Mascot::ReadScript(const std::wstring& path) {
    FILE* f = _wfopen(path.c_str(), L"rb");
    if (!f) {
        app::Log(L"mascot: cannot read %s", path.c_str());
        return false;
    }
    std::string all;
    char buf[4096];
    size_t n;
    while ((n = fread(buf, 1, sizeof(buf), f)) > 0)
        all.append(buf, n);
    fclose(f);
    size_t start = 0;
    while (start < all.size()) {
        const size_t newline = all.find('\n', start);
        size_t end = newline == std::string::npos ? all.size() : newline;
        if (end > start && all[end - 1] == '\r')
            end--;
        if (end > start && all[start] != '#')
            script_.push_back(all.substr(start, end - start));
        if (newline == std::string::npos)
            break;
        start = newline + 1;
    }
    return !script_.empty();
}

// A recorded flight, flown as fast as the window can follow it: every tick just as the 33 ms timer
// would have run it, and the window placed and repainted after each.
void Mascot::RunScript() {
    for (int n = 0; n < kScriptBatch && next_line_ < script_.size(); n++) {
        const std::string line = script_[next_line_++];
        if (line[0] == 'C') {
            char name[64];
            int kind = 0, action = 0, width = 0, height = 0;
            unsigned seed = 0;
            if (sscanf(line.c_str(), "C %63s %d %d %u %d %d", name, &kind, &action, &seed, &width, &height) != 6)
                continue;
            model_.Start(kind, action, seed, width, height);
            if (!LoadFrames())
                break;
            ShowFrame();
            Place();
            ticks_ = 0;
            app::Log(L"mascot: flight=%S", name);
        } else if (line[0] == 'K') {
            int id = 0;
            if (sscanf(line.c_str(), "K %d", &id) != 1)
                continue;
            const int before = model_.flight().type;
            model_.Command(id);
            if (model_.flight().type != before) {      // an airframe switch reloads every frame, at once
                if (!LoadFrames())
                    break;
            }
            ShowFrame();
            app::Log(L"mascot: command=%d region=%d frame=%d", id, model_.reshaped() ? model_.slot() : -1,
                     model_.frame_id());
        } else if (line[0] == 'M' || line[0] == 'W') {
            mascot::Desktop d;
            if (!DesktopFromLine(line, &d))
                continue;
            Apply(d);
            LogState(ticks_ - 1);
        }
    }
    if (next_line_ >= script_.size()) {
        KillTimerId(kTickTimer);
        app::Log(L"mascot: script done: %d ticks", ticks_);
    }
}

void Mascot::OnCreated() {
    set_section(L"mascot");
    // never in front on its own: a click on the plane must not take the focus from what the user is doing
    SetWindowLongPtr(hwnd(), GWL_EXSTYLE, GetWindowLongPtr(hwnd(), GWL_EXSTYLE) | WS_EX_NOACTIVATE);
    place_scale_ = app::scale();
    UpdatePlayfield();

    // [mascot] type = the airframe (anything but 0 is Mave, as the original read it), action = what it
    // goes for.  (Any other action the original flew at garbage: here it is the mouse.)
    int type = settings::GetInt(section().c_str(), L"type", 0) ? mascot::kMaven : mascot::kSylph;
    int action = settings::GetInt(section().c_str(), L"action", 0) == mascot::kWindow ? mascot::kWindow : mascot::kMouse;

    // The screenshot harness: "--show frame=<airframe>:<slot>" shows that frame and does nothing else;
    // "--show script=<file>" flies a recorded flight.
    const std::wstring& show = app::opt().show;
    if (show.compare(0, 6, L"frame=") == 0) {
        int kind = 0, slot = 0;
        if (swscanf(show.c_str(), L"frame=%d:%d", &kind, &slot) == 2 && (kind == 0 || kind == 1) && slot >= 0
            && slot < mascot::kSlots) {
            type = kind;
            held_ = slot;
        }
    } else if (show.compare(0, 7, L"script=") == 0) {
        scripted_ = ReadScript(show.substr(7));
    }
    model_.Start(type, action, static_cast<unsigned>(time(NULL)), play_w_, play_h_);
    if (!LoadFrames())
        return;
    Resize(mascot::kWidth, mascot::kHeight);
    ShowFrame();
    Place();
    if (held_ >= 0) {                                 // a frame held for a screenshot: on screen, at rest
        POINT at = { origin_.x + app::S(16), origin_.y + app::S(16) };
        SetWindowPos(hwnd(), NULL, at.x, at.y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
    }
    SetTopmost(true);
    if (scripted_) {
        SetTimerMs(kTickTimer, 1);
        return;
    }
    TrayAttach(Title());
    app::Log(L"mascot: airframe=%d behaviour=%d playfield=%dx%d at %ld,%ld scale=%d/%d held=%d", type, action, play_w_,
             play_h_, origin_.x, origin_.y, place_scale_.num, place_scale_.den, held_);
    if (held_ < 0)
        SetTimerMs(kTickTimer, mascot::kTimerMs);
}

void Mascot::OnScaleChanged() {
    if (frames_.empty())
        return;
    ScaleFrames();
    Resize(mascot::kWidth, mascot::kHeight);
    shown_ = 0;                                       // the same frame, at this size
    ShowFrame();
    Place();
}

void Mascot::OnDisplayChange() {
    UpdatePlayfield();                                // the same flight over whatever the screens are now
    Place();
}

void Mascot::OnTimer(int id) {
    if (id != kTickTimer)
        return;
    if (scripted_) {
        RunScript();
        return;
    }
    mascot::Desktop d;
    ReadDesktop(&d);
    Apply(d);
}

void Mascot::SetAirframe(int type) {
    const int before = model_.flight().type;
    model_.Command(type == mascot::kMaven ? mascot::kMenuMaven : mascot::kMenuSylph);
    if (model_.flight().type == before)
        return;                                       // the airframe shown: nothing at all
    if (LoadFrames())
        ShowFrame();
    app::Log(L"mascot: airframe=%d", model_.flight().type);
    SavePrefs();
}

// The original's keys in [mascot]: type = the airframe, action = what it goes for.
void Mascot::SavePrefs() {
    settings::SetInt(section().c_str(), L"type", model_.flight().type);
    settings::SetInt(section().c_str(), L"action", model_.flight().action);
}

void Mascot::OnBuildMenu(HMENU menu, POINT /*screen*/) {
    const int type = model_.flight().type, action = model_.flight().action;
    // the original's menu: two submenus with a radio mark on what is shown, a bar, EXIT
    HMENU airframe = CreatePopupMenu();
    AddItem(airframe, i18n::Tr(i18n::S_mascot_sylph), mascot::kMenuSylph, true, type == mascot::kSylph);
    AddItem(airframe, i18n::Tr(i18n::S_mascot_maven), mascot::kMenuMaven, true, type == mascot::kMaven);
    AppendMenuW(menu, MF_STRING | MF_POPUP, reinterpret_cast<UINT_PTR>(airframe), i18n::Tr(i18n::S_mascot_airframe));
    HMENU behaviour = CreatePopupMenu();
    AddItem(behaviour, i18n::Tr(i18n::S_mascot_mouse), mascot::kMenuMouse, true, action == mascot::kMouse);
    AddItem(behaviour, i18n::Tr(i18n::S_mascot_window), mascot::kMenuWindow, true, action == mascot::kWindow);
    AppendMenuW(menu, MF_STRING | MF_POPUP, reinterpret_cast<UINT_PTR>(behaviour), i18n::Tr(i18n::S_mascot_behaviour));
    AppendMenuW(menu, MF_SEPARATOR, 0, NULL);
    AddItem(menu, i18n::Tr(i18n::S_common_exit), mascot::kMenuExit, false, false);
}

void Mascot::OnCommand(int id) {
    switch (id) {
        case mascot::kMenuSylph:
        case mascot::kMenuMaven:
            SetAirframe(id == mascot::kMenuMaven ? mascot::kMaven : mascot::kSylph);
            break;
        case mascot::kMenuMouse:
        case mascot::kMenuWindow:
            model_.Command(id);
            app::Log(L"mascot: behaviour=%d", model_.flight().action);
            SavePrefs();
            break;
        case mascot::kMenuExit:
            Close();                                  // the original's EXIT destroyed its own window
            break;
        default:
            break;                                    // an id it does not know: nothing happens
    }
}

// The tray icon's right click opens the menu; anything else on it does nothing (as the original's).
void Mascot::OnTrayEvent(UINT event, int x, int y) {
    if (event == WM_CONTEXTMENU || event == WM_RBUTTONUP) {
        POINT at = { x, y };
        OnRightClick(at);
    }
}

// A popup menu closes when its owner is in front and the user clicks elsewhere.  This window never
// takes the foreground by itself - so it is allowed to for the menu's sake only, and the window that
// was in front before gets its place back.
void Mascot::OnRightClick(POINT screen) {
    const HWND before = GetForegroundWindow();
    SetWindowLongPtr(hwnd(), GWL_EXSTYLE, GetWindowLongPtr(hwnd(), GWL_EXSTYLE) & ~WS_EX_NOACTIVATE);
    PopupMenu(screen);
    SetWindowLongPtr(hwnd(), GWL_EXSTYLE, GetWindowLongPtr(hwnd(), GWL_EXSTYLE) | WS_EX_NOACTIVATE);
    if (before && before != hwnd() && IsWindow(before))
        SetForegroundWindow(before);
}

void Mascot::OnDestroy() {
    if (!scripted_)
        SavePrefs();                                  // what it last showed, as the original saved at exit
}
