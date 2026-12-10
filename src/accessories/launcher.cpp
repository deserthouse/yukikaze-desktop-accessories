#include "launcher.h"
#include "../app/dialog.h"
#include "../app/sound.h"
#include "../res/resource_ids.h"
#include <sstream>

namespace {

// One item of a popup menu: text, a radio dot when `radio`, marked when `checked`.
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

// The kinds' names, in the order of their buttons
const i18n::StrId kNames[launcher::kButtons] = {
    i18n::S_accessory_analog, i18n::S_accessory_digital, i18n::S_accessory_calendar, i18n::S_accessory_calculator,
    i18n::S_accessory_mailcheck, i18n::S_accessory_mascot, i18n::S_accessory_photostand, i18n::S_accessory_wallpaper,
    i18n::S_accessory_slide, i18n::S_accessory_round,
};

// What the two menus call their entries: the clocks' four sizes, then large and small
const i18n::StrId kSizes[4] = { i18n::S_common_extra_large, i18n::S_common_large, i18n::S_common_medium,
                                i18n::S_common_small };

// ASCII text as wide (the original's program and folder names, for the log)
std::wstring Widen(const std::string& text) {
    return std::wstring(text.begin(), text.end());
}

std::wstring Number(long value) {
    std::wostringstream out;
    out << value;
    return out.str();
}

// A path as the started accessory sees it: a relative one is taken from the launcher's own working
// directory, which is not the accessory's.
std::wstring Absolute(const std::wstring& path) {
    if (path.size() >= 2 && path[1] == L':')
        return path;
    if (!path.empty() && (path[0] == L'\\' || path[0] == L'/'))
        return path;
    wchar_t cwd[MAX_PATH * 2];
    const DWORD n = GetCurrentDirectoryW(MAX_PATH * 2, cwd);
    if (!n || n >= MAX_PATH * 2)
        return path;
    return std::wstring(cwd) + L"\\" + path;
}

// How long an accessory started by a test run lives: long enough to show itself
const unsigned long kChildTestMs = 6000;

// What an accessory is started with: its name, and whatever this launcher was started with that is
// its to pass on (the language, the settings folder, a private desktop and the log of a test run).
std::wstring ChildCommand(const std::wstring& exe, const std::wstring& accessory) {
    std::wstring command = L"\"" + exe + L"\" --accessory " + accessory;
    const app::Options& opt = app::opt();
    if (!opt.lang.empty())
        command += L" --lang " + opt.lang;
    if (!opt.settings_dir.empty())
        command += L" --settings-dir \"" + Absolute(opt.settings_dir) + L"\"";
    if (!opt.desktop.empty())
        command += L" --desktop " + opt.desktop;
    if (opt.log)
        command += L" --log";
    if (opt.quit_after_ms > 0)                     // a test run only ever starts test runs
        command += L" --quit-after " + Number(opt.quit_after_ms > static_cast<int>(kChildTestMs) ? kChildTestMs
                                                 : static_cast<unsigned long>(opt.quit_after_ms));
    return command;
}

launcher::Edges EdgesOf(const RECT& rc) {
    const launcher::Edges e = { rc.left, rc.top, rc.right, rc.bottom };
    return e;
}

// The rectangle of every screen there is (the virtual screen): what a drag keeps the launcher inside
launcher::Edges DesktopBounds() {
    const int x = GetSystemMetrics(SM_XVIRTUALSCREEN), y = GetSystemMetrics(SM_YVIRTUALSCREEN);
    const launcher::Edges bounds = { x, y, x + GetSystemMetrics(SM_CXVIRTUALSCREEN), y + GetSystemMetrics(SM_CYVIRTUALSCREEN) };
    return bounds;
}

// The primary screen's rectangle: where a launcher that is on no screen at all is brought back to
launcher::Edges PrimaryBounds() {
    const POINT origin = { 0, 0 };
    MONITORINFO info;
    memset(&info, 0, sizeof(info));
    info.cbSize = sizeof(info);
    launcher::Edges bounds = { 0, 0, GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN) };
    if (GetMonitorInfoW(MonitorFromPoint(origin, MONITOR_DEFAULTTOPRIMARY), &info)) {
        bounds.left = info.rcMonitor.left;
        bounds.top = info.rcMonitor.top;
        bounds.right = info.rcMonitor.right;
        bounds.bottom = info.rcMonitor.bottom;
    }
    return bounds;
}

// The original's 5 pixels of slack, in the window's own scale (the original ran unscaled)
int DragMargin() {
    return app::S(launcher::kDragMargin);
}

}  // namespace

Launcher::Launcher()
    : menu_button_(-1), from_tray_(false), tooltips_(NULL) {
    for (int i = 0; i < launcher::kButtons; i++)
        types_[i] = launcher::DefaultType(i);
}

Launcher::~Launcher() {
}

int Launcher::icon_res_id() const {
    return IDR_LAUNCHER_ICON;
}

// The original's window was opaque and blitted everything with SRCCOPY: no colour key anywhere.
bool Launcher::LoadArt() {
    gdi::Bitmap32* bitmaps[3] = { &background_, &pressed_, &shown_ };
    const int ids[3] = { IDR_LAUNCHER_BMP102, IDR_LAUNCHER_BMP103, IDR_LAUNCHER_BMP104 };
    for (int i = 0; i < 3; i++) {
        if (!gdi::load_bitmap(*bitmaps[i], ids[i], CLR_INVALID)) {
            app::Log(L"launcher: bitmap %d missing", launcher::kBackground + i);
            return false;
        }
    }
    if (background_.width() < launcher::kWidth || background_.height() < launcher::kHeight
            || shown_.width() < 216 + launcher::kButton || pressed_.width() < 216 + launcher::kButton
            || shown_.height() < launcher::kButton || pressed_.height() < launcher::kButton) {
        app::Log(L"launcher: the bitmaps are too small for the face (%dx%d, %dx%d, %dx%d)", background_.width(),
                 background_.height(), pressed_.width(), pressed_.height(), shown_.width(), shown_.height());
        return false;
    }
    return frame_.create(launcher::kWidth, launcher::kHeight);
}

// One blit of a plan on the colour channels of an opaque frame; past the bitmap nothing changes.
// `greyed`: the interior of the tile in grey (launcher::GreyedPixel), its bevel as it is.
void Launcher::Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy, bool greyed) {
    for (int j = 0; j < h; j++) {
        const int ty = y + j, ssy = sy + j;
        if (ty < 0 || ty >= frame_.height() || ssy < 0 || ssy >= src.height())
            continue;
        for (int i = 0; i < w; i++) {
            const int tx = x + i, ssx = sx + i;
            if (tx < 0 || tx >= frame_.width() || ssx < 0 || ssx >= src.width())
                continue;
            const unsigned colour = src.pixel(ssx, ssy) & 0xFFFFFF;
            const bool inside = greyed && i >= launcher::kBevel && i < w - launcher::kBevel && j >= launcher::kBevel
                                && j < h - launcher::kBevel;
            frame_.set_pixel(tx, ty, 0xFF000000 | (inside ? launcher::GreyedPixel(colour) : colour));
        }
    }
}

// The original's WM_PAINT (the background, whole) and, over it, what each of its ten child buttons
// painted itself: its tile of the shown sheet - of the pressed sheet while it is held.  A button whose
// kind is not in the archive is shown greyed, from the shown sheet: it is never held.
void Launcher::Compose() {
    if (frame_.empty())
        return;
    const launcher::Blit back = launcher::Background();
    Draw(back.x, back.y, back.w, back.h, background_, back.sx, back.sy);
    for (int button = 0; button < launcher::kButtons; button++) {
        const bool greyed = launcher::Greyed(button);
        const bool held = !greyed && press_.looks_pressed(button + 1);
        const launcher::Blit face = launcher::Face(button, held);
        const launcher::Rect place = launcher::ButtonRect(button);
        Draw(place.x, place.y, face.w, face.h, held ? pressed_ : shown_, face.sx, face.sy, greyed);
    }
}

void Launcher::Refresh() {
    Compose();
    RenderFrame();
    std::wstring types;
    for (int i = 0; i < launcher::kButtons; i++)
        types += (i ? L"," : L"") + Number(types_[i]);
    app::Log(L"launcher: held=%d types=%s", press_.looks_pressed(press_.pressed()) ? press_.pressed() - 1 : -1, types.c_str());
}

// A tooltip over each button, saying its kind's name - as the original gave each of its buttons one.
void Launcher::SetTooltips() {
    if (!hwnd())
        return;
    if (!tooltips_) {
        tooltips_ = CreateWindowExW(WS_EX_TOPMOST, L"tooltips_class32", NULL, WS_POPUP | TTS_ALWAYSTIP | TTS_NOPREFIX,
                                    CW_USEDEFAULT, CW_USEDEFAULT, CW_USEDEFAULT, CW_USEDEFAULT, hwnd(), NULL,
                                    app::inst(), NULL);
        if (!tooltips_) {
            app::Log(L"launcher: tooltips_class32 could not be made (error %lu)", GetLastError());
            return;
        }
    }
    // The tools of the scale before (a missing one is not an error), then one per button
    TOOLINFOW ti;
    memset(&ti, 0, sizeof(ti));
    ti.cbSize = sizeof(ti);
    ti.hwnd = hwnd();
    for (int button = 0; button < launcher::kButtons; button++) {
        ti.uId = static_cast<UINT_PTR>(button);
        SendMessageW(tooltips_, TTM_DELTOOLW, 0, reinterpret_cast<LPARAM>(&ti));
    }
    for (int button = 0; button < launcher::kButtons; button++) {
        const launcher::Rect r = launcher::ButtonRect(button);
        const RECT client = app::S(RECT { r.x, r.y, r.x + r.w, r.y + r.h });
        tip_texts_[button] = i18n::Tr(kNames[button]);
        memset(&ti, 0, sizeof(ti));
        ti.cbSize = sizeof(ti);
        ti.uFlags = TTF_SUBCLASS;                 // the launcher's own mouse messages tell the tooltip
        ti.hwnd = hwnd();
        ti.uId = static_cast<UINT_PTR>(button);
        ti.rect = client;
        ti.lpszText = const_cast<wchar_t*>(tip_texts_[button].c_str());
        const LRESULT added = SendMessageW(tooltips_, TTM_ADDTOOLW, 0, reinterpret_cast<LPARAM>(&ti));
        app::Log(L"launcher: tooltip %d rect=%ld,%ld,%ld,%ld text=%s (%s)", button, client.left, client.top, client.right,
                 client.bottom, tip_texts_[button].c_str(), added ? L"added" : L"not added");
    }
}

// What is said when an accessory could not be started
void Launcher::TellFailed(int button, unsigned long error) {
    const std::wstring text = i18n::Fmt(i18n::S_launch_failed, i18n::Tr(kNames[button]), error);
    app::Log(L"launcher: message icon=error text=%s", text.c_str());
    app::MessageDlg(hwnd(), text.c_str(), i18n::Tr(Title()), MB_ICONERROR | MB_OK);
}

// A click on a button starts the accessory its kind has selected, as the original started its EXE with
// ShellExecute.  A kind with one program starts it whatever the ini says; one with several does nothing
// for a variant it has not (the original's).  (The buttons whose kinds are not in the archive are greyed
// and never come here: a press on one is swallowed in OnMessage.)
void Launcher::Launch(int button) {
    const int type = types_[button];
    std::string file, folder;
    std::wstring name;
    launcher::OriginalProgram(button, type, &file, &folder);        // what the 2003 launcher would have run
    if (!launcher::Accessory(button, type, &name)) {
        app::Log(L"launcher: click button=%d type=%d -> nothing: the kind has no such variant", button, type);
        return;
    }
    app::Log(L"launcher: click button=%d type=%d accessory=%s original=%s in %s", button, type, name.c_str(),
             Widen(file).c_str(), Widen(folder).c_str());
    wchar_t path[MAX_PATH * 2];
    const DWORD n = GetModuleFileNameW(NULL, path, MAX_PATH * 2);
    const std::wstring exe = (n > 0 && n < MAX_PATH * 2) ? std::wstring(path, n) : std::wstring(L"Yukikaze.exe");
    const std::wstring command = ChildCommand(exe, name);
    std::vector<wchar_t> line(command.begin(), command.end());
    line.push_back(0);
    app::Log(L"launcher: command %s", command.c_str());
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof(si));
    memset(&pi, 0, sizeof(pi));
    si.cb = sizeof(si);
    if (!CreateProcessW(exe.c_str(), &line[0], NULL, NULL, FALSE, 0, NULL, app::exe_dir().c_str(), &si, &pi)) {
        const DWORD error = GetLastError();
        app::Log(L"launcher: not started error=%lu", error);
        TellFailed(button, error);
        return;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    app::Log(L"launcher: started pid=%lu accessory=%s", pi.dwProcessId, name.c_str());
}

void Launcher::OnCreated() {
    set_section(L"launcher");
    if (!LoadArt())
        return;
    Resize(launcher::kWidth, launcher::kHeight);
    RestorePositionPx(CenterOfScreen(app::S(launcher::kWidth), app::S(launcher::kHeight)));   // the original opened mid-screen
    TrayAttach(Title());
    for (int button = 0; button < launcher::kButtons; button++) {
        wchar_t key[16];
        swprintf(key, L"type%d", button);
        types_[button] = settings::GetInt(section().c_str(), key, launcher::DefaultType(button));
    }
    SetTooltips();
    // The screenshot harness: "--show press=<n>" holds button n down, as the mouse would (a greyed one
    // takes no press: said so, and left as it is)
    if (app::opt().show.compare(0, 6, L"press=") == 0) {
        const int button = _wtoi(app::opt().show.c_str() + 6);
        if (launcher::Greyed(button))
            app::Log(L"launcher: press refused button=%d", button);
        else
            press_.down(button + 1);
    }
    Refresh();
    // ...and "--show moving=<launcher_frames.txt>" asks the window, for every drag line of the vectors,
    // where it may be dragged to
    if (app::opt().show.compare(0, 7, L"moving=") == 0)
        DragScript(app::opt().show.substr(7));
    if (app::opt().quit_after_ms == 0)
        app::PlayWave(IDR_WAVE_LAUN);            // the original's start-up sound, from its folder
}

// The message is sent from inside: the system does not carry WM_MOVING between processes (its rectangle
// is a pointer).  Each line is answered by the window procedure's own line of the log.
void Launcher::DragScript(const std::wstring& path) {
    FILE* f = _wfopen(path.c_str(), L"rb");
    if (!f) {
        app::Log(L"launcher: cannot read %s", path.c_str());
        return;
    }
    char line[512];
    int asked = 0;
    while (fgets(line, sizeof(line), f)) {
        RECT rc;
        if (sscanf(line, "W %ld %ld %ld %ld", &rc.left, &rc.top, &rc.right, &rc.bottom) == 4) {
            SendMessageW(hwnd(), WM_MOVING, HTCAPTION, reinterpret_cast<LPARAM>(&rc));
            asked++;
        }
    }
    fclose(f);
    app::Log(L"launcher: drags asked: %d", asked);
}

void Launcher::OnScaleChanged() {
    Resize(launcher::kWidth, launcher::kHeight);
    SetTooltips();
    if (!frame_.empty())
        Refresh();
}

void Launcher::OnPaint(gdi::Bitmap32& target) {
    if (frame_.empty())
        return;
    // composed at the logical size, then resampled as a whole
    if (app::scale().num == app::scale().den)
        target.copy_from(frame_);
    else
        gdi::resample(target, frame_, app::scale());
}

// A right click on a button that has a menu gets the menu of its kind's variants, the radio mark on
// the one selected (the original's menus 106 and 107); anywhere else, and from the tray icon, EXIT.
// (The original handed menu 105's top level to TrackPopupMenu - a bar of one popup, a dummy, holding
// EXIT - which by that API's behaviour shows the dummy first and EXIT under it; the remake leaves the
// dummy level out.)
void Launcher::OnBuildMenu(HMENU menu, POINT screen) {
    int button = -1;
    if (!from_tray_) {
        POINT p = screen;
        ScreenToClient(hwnd(), &p);
        const POINT logical = app::ToLogical(p);
        button = launcher::ButtonAt(logical.x, logical.y);
        if (launcher::MenuCount(button) <= 0)
            button = -1;
    }
    from_tray_ = false;
    menu_button_ = button;
    if (button < 0) {
        AddItem(menu, i18n::Tr(i18n::S_common_exit), launcher::kMenuExit, false, false);
        return;
    }
    const int count = launcher::MenuCount(button), first = launcher::MenuFirst(button);
    for (int k = 0; k < count; k++) {            // the clocks' menu: the four sizes; the others': large and small
        const i18n::StrId name = count == 2 ? (k == 0 ? i18n::S_common_large : i18n::S_common_small) : kSizes[k];
        AddItem(menu, i18n::Tr(name), first + k, true, k == types_[button]);
    }
}

void Launcher::OnCommand(int id) {
    if (id == launcher::kMenuExit) {
        Close();                                 // the original's entry destroyed its window
        return;
    }
    if (menu_button_ < 0)
        return;
    const int button = menu_button_;
    menu_button_ = -1;
    const int type = launcher::TypeOfEntry(button, id);
    if (type < 0)
        return;                                  // not one of its entries: nothing changes (the original's)
    types_[button] = type;                       // kept at once: the original only wrote it on exit
    wchar_t key[16];
    swprintf(key, L"type%d", button);
    settings::SetInt(section().c_str(), key, type);
    app::Log(L"launcher: select button=%d entry=%d type=%d", button, id, type);
}

// The tray icon: a right click opens the face's menu wherever the icon sits; a click on it raises the
// launcher (the original's), bringing back one that was hidden or minimised.
void Launcher::OnTrayEvent(UINT event, int x, int y) {
    if (event == WM_CONTEXTMENU || event == WM_RBUTTONUP) {
        from_tray_ = true;
        POINT at = { x, y };
        PopupMenu(at);
    } else if (event == NIN_SELECT || event == NIN_KEYSELECT || event == WM_LBUTTONDBLCLK) {
        app::Log(L"launcher: tray event=%u raised", event);
        ShowWindow(hwnd(), SW_RESTORE);
        SetForegroundWindow(hwnd());
    } else {
        SpriteWindow::OnTrayEvent(event, x, y);
    }
}

// The buttons take clicks; the rest of the face is dragged by (the original answered HTCAPTION
// everywhere of its own, the buttons being child windows).
int Launcher::OnHitTest(POINT logical) {
    return launcher::HitTest(logical.x, logical.y) == 1 ? HTCLIENT : HTCAPTION;
}

// The original did nothing when the display changed, and a launcher left off every screen by a new
// resolution or an unplugged monitor was lost until its ini was edited.  Here it is put where a drag
// could have left it: inside the rectangle of the screens, or on the primary screen if it is on none.
void Launcher::OnDisplayChange() {
    RECT rc;
    GetWindowRect(hwnd(), &rc);
    launcher::Edges window = EdgesOf(rc);
    const bool lost = MonitorFromRect(&rc, MONITOR_DEFAULTTONULL) == NULL;
    const launcher::Edges bounds = lost ? PrimaryBounds() : DesktopBounds();
    launcher::Dragged(&window, bounds, DragMargin());
    app::Log(L"launcher: display change from=%d,%d,%d,%d to=%d,%d,%d,%d bounds=%d,%d,%d,%d", rc.left, rc.top, rc.right,
             rc.bottom, window.left, window.top, window.right, window.bottom, bounds.left, bounds.top, bounds.right,
             bounds.bottom);
    if (window.left != rc.left || window.top != rc.top)
        SetWindowPos(hwnd(), NULL, window.left, window.top, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
}

bool Launcher::OnMessage(UINT msg, WPARAM, LPARAM lp, LRESULT* result) {
    POINT at = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
    const POINT p = app::ToLogical(at);
    const int under = launcher::ButtonAt(p.x, p.y) + 1;             // 0 = no button
    switch (msg) {
    // (a quick second click arrives as WM_LBUTTONDBLCLK: on a button it is a second press; a greyed one
    // takes no press at all)
    case WM_LBUTTONDOWN:
    case WM_LBUTTONDBLCLK:
        if (under > 0 && launcher::Greyed(under - 1)) {
            *result = 0;
            return true;
        }
        press_.down(under);
        if (press_.pressed()) {                  // the button shows pressed until it is released
            SetCapture(hwnd());
            Refresh();
            *result = 0;
            return true;
        }
        return false;
    case WM_MOUSEMOVE:
        if (press_.move(under))
            Refresh();
        return false;
    case WM_LBUTTONUP:
        if (press_.pressed()) {
            const int id = press_.up();          // 0 = the cursor had left the button: no click
            ReleaseCapture();
            Refresh();
            if (id)
                Launch(id - 1);
            *result = 0;
            return true;
        }
        return false;
    case WM_CAPTURECHANGED:                      // the capture was taken away mid-press
        if (press_.pressed()) {
            press_.cancel();
            Refresh();
        }
        return false;
    // Dragged: the system proposes a rectangle (lParam), the original's rule says where it may be
    case WM_MOVING: {
        RECT* drag = reinterpret_cast<RECT*>(lp);
        const launcher::Edges before = EdgesOf(*drag);
        launcher::Edges window = before;
        const launcher::Edges bounds = DesktopBounds();
        launcher::Dragged(&window, bounds, DragMargin());
        drag->left = window.left;
        drag->top = window.top;
        drag->right = window.right;
        drag->bottom = window.bottom;
        app::Log(L"launcher: drag from=%d,%d,%d,%d to=%d,%d,%d,%d bounds=%d,%d,%d,%d", before.left, before.top,
                 before.right, before.bottom, window.left, window.top, window.right, window.bottom, bounds.left,
                 bounds.top, bounds.right, bounds.bottom);
        *result = TRUE;
        return true;
    }
    }
    return false;
}
