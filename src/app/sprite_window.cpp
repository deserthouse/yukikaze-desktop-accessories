#include "sprite_window.h"
#include <windowsx.h>

namespace app {

namespace {

std::wstring UserObjectName(HANDLE handle) {
    wchar_t name[128] = { 0 };
    DWORD needed = 0;
    GetUserObjectInformationW(handle, UOI_NAME, name, sizeof(name), &needed);
    return name;
}

const UINT_PTR kQuitTimer = 0x7FFF;      // reserved timer id: --quit-after
const UINT kTrayId = 1;

// What a menu holds, item by item and submenus included, for the log ("menu item 0.1: ...").
void LogMenuItems(HMENU menu, const wchar_t* path) {
    const int count = GetMenuItemCount(menu);
    for (int i = 0; i < count; i++) {
        MENUITEMINFOW mi;
        memset(&mi, 0, sizeof(mi));
        mi.cbSize = sizeof(mi);
        mi.fMask = MIIM_FTYPE | MIIM_ID | MIIM_STRING | MIIM_STATE | MIIM_SUBMENU;
        wchar_t text[128] = { 0 };
        mi.dwTypeData = text;
        mi.cch = 127;
        if (!GetMenuItemInfoW(menu, i, TRUE, &mi))
            continue;
        app::Log(L"menu item %s%d: type=0x%04x id=%d state=0x%04x text=\"%s\"", path, i, mi.fType, mi.wID, mi.fState,
                 mi.fType == MFT_SEPARATOR ? L"-" : text);
        if (mi.hSubMenu) {
            wchar_t child[64];
            swprintf(child, L"%s%d.", path, i);
            LogMenuItems(mi.hSubMenu, child);
        }
    }
}
}

SpriteWindow::SpriteWindow()
    : hwnd_(NULL), logical_w_(0), logical_h_(0), topmost_(false), in_size_move_(false), user_moved_(false),
      tray_version_4_(false), hidden_start_(false) {
}

SpriteWindow::~SpriteWindow() {
    if (hwnd_)
        DestroyWindow(hwnd_);
}

int SpriteWindow::Run(const wchar_t* class_name, i18n::StrId title) {
    class_name_ = class_name;
    // (rpcndr.h #defines `small`, so these must not be called big/small)
    gdi::Icon icon_large(gdi::load_icon(icon_res_id(), 32)), icon_tiny(gdi::load_icon(icon_res_id(), 16));
    WNDCLASSEXW wc;
    memset(&wc, 0, sizeof(wc));
    wc.cbSize = sizeof(wc);
    wc.style = CS_DBLCLKS;
    wc.lpfnWndProc = &SpriteWindow::WndProcThunk;
    wc.hInstance = app::inst();
    wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW);
    wc.hIcon = icon_large.get();
    wc.hIconSm = icon_tiny.get();
    wc.lpszClassName = class_name;
    RegisterClassExW(&wc);                  // ERROR_CLASS_ALREADY_EXISTS is fine (class survives the process)

    // provisional 1x1 window; the real size follows once sprites are loaded for this window's DPI
    hwnd_ = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_LAYERED, class_name, i18n::Tr(title), WS_POPUP,
                            0, 0, 1, 1, NULL, NULL, app::inst(), this);
    if (!hwnd_) {
        app::Log(L"CreateWindowEx failed: %lu", GetLastError());
        return 1;
    }
    app::Log(L"hwnd %p created (err=%lu); dpi=%u; window station=%s desktop=%s", hwnd_, GetLastError(), DpiForWindow(hwnd_),
             UserObjectName(GetProcessWindowStation()).c_str(),
             UserObjectName(GetThreadDesktop(GetCurrentThreadId())).c_str());
    icon_.reset(gdi::load_icon(icon_res_id(), 16));
    ApplyDpi(DpiForWindow(hwnd_));
    OnCreated();
    app::Log(L"after OnCreated: logical %dx%d, buffer %dx%d, scale %d/%d", logical_w_, logical_h_, buf_.width(), buf_.height(),
             app::scale().num, app::scale().den);
    if (!hidden_start_)
        Show(SW_SHOWNOACTIVATE);
    if (app::opt().quit_after_ms > 0)
        SetTimer(hwnd_, kQuitTimer, static_cast<UINT>(app::opt().quit_after_ms), NULL);
    if (app::opt().show == L"menu") {
        POINT here = { 0, 0 };
        PopupMenu(here);
    }

    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    return static_cast<int>(msg.wParam);
}

LRESULT CALLBACK SpriteWindow::WndProcThunk(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    SpriteWindow* self = reinterpret_cast<SpriteWindow*>(GetWindowLongPtrW(hwnd, GWLP_USERDATA));
    if (msg == WM_NCCREATE) {
        CREATESTRUCTW* cs = reinterpret_cast<CREATESTRUCTW*>(lp);
        self = static_cast<SpriteWindow*>(cs->lpCreateParams);
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(self));
    }
    return self ? self->WndProc(msg, wp, lp) : DefWindowProcW(hwnd, msg, wp, lp);
}

void SpriteWindow::ApplyDpi(UINT dpi) {
    if (app::opt().scale.num > 0)
        return;                             // scale forced on the command line
    Scale s = app::ScaleFromDpi(dpi);
    if (s.num != app::scale().num || s.den != app::scale().den) {
        app::set_scale(s);
        OnScaleChanged();
    }
}

LRESULT SpriteWindow::WndProc(UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
    case WM_NCCREATE:
        return TRUE;
    case WM_NCHITTEST: {                    // opaque pixels behave like a title bar: the system drags the window
        POINT p = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
        ScreenToClient(hwnd_, &p);
        if (buf_.empty())
            return HTNOWHERE;
        if (p.x >= 0 && p.y >= 0 && p.x < buf_.width() && p.y < buf_.height() && buf_.opaque(p.x, p.y))
            return OnHitTest(app::ToLogical(p));
        return HTTRANSPARENT;
    }
    case WM_CONTEXTMENU: {                  // right click on a pixel an accessory answers HTCLIENT for
        POINT p;
        if (lp == static_cast<LPARAM>(-1)) {            // keyboard (Shift+F10 / menu key): the window's centre
            RECT rc;
            GetClientRect(hwnd_, &rc);
            p.x = (rc.left + rc.right) / 2;
            p.y = (rc.top + rc.bottom) / 2;
            ClientToScreen(hwnd_, &p);
        } else {
            p.x = GET_X_LPARAM(lp);
            p.y = GET_Y_LPARAM(lp);
        }
        OnRightClick(p);
        return 0;
    }
    case WM_NCRBUTTONUP: {
        POINT p = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
        OnRightClick(p);
        return 0;
    }
    case WM_NCLBUTTONDBLCLK: {
        POINT p = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
        OnDoubleClick(p);
        return 0;
    }
    case WM_PRINT:
    case WM_PRINTCLIENT:                    // screenshots / thumbnails of a layered window
        gdi::draw_to_hdc(reinterpret_cast<HDC>(wp), buf_, 0, 0);
        return 0;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        BeginPaint(hwnd_, &ps);
        EndPaint(hwnd_, &ps);
        if (!buf_.empty())
            Present();
        return 0;
    }
    case WM_ERASEBKGND:
        return 1;
    case WM_DPICHANGED:
        ApplyDpi(HIWORD(wp));
        return 0;
    case WM_DISPLAYCHANGE:
        OnDisplayChange();
        return 0;
    case WM_ENTERSIZEMOVE:
        in_size_move_ = true;
        return 0;
    case WM_EXITSIZEMOVE:
        in_size_move_ = false;
        if (user_moved_) {
            SavePosition();
            user_moved_ = false;
        }
        return 0;
    case WM_MOVE:
        if (in_size_move_)
            user_moved_ = true;
        return 0;
    case WM_TIMER:
        if (wp == kQuitTimer) {
            DestroyWindow(hwnd_);
            return 0;
        }
        OnTimer(static_cast<int>(wp));
        return 0;
    case WM_COMMAND:
        OnCommand(LOWORD(wp));
        return 0;
    case kTrayMessage: {
        UINT event;
        POINT p;
        if (tray_version_4_) {              // v4: LOWORD(lParam) = event, wParam = screen coordinates
            event = LOWORD(lp);
            p.x = GET_X_LPARAM(wp);
            p.y = GET_Y_LPARAM(wp);
        } else {                            // legacy: lParam = mouse message, wParam = client coordinates
            event = static_cast<UINT>(lp);
            p.x = GET_X_LPARAM(wp);
            p.y = GET_Y_LPARAM(wp);
            ClientToScreen(hwnd_, &p);
        }
        OnTrayEvent(event, p.x, p.y);
        return 0;
    }
    case WM_CLOSE:
        DestroyWindow(hwnd_);
        return 0;
    case WM_DESTROY:
        tray_.remove();
        if (user_moved_)
            SavePosition();
        OnDestroy();
        PostQuitMessage(0);
        return 0;
    case WM_ENDSESSION:
        if (wp) {
            tray_.remove();
            if (user_moved_)
                SavePosition();
            OnDestroy();
        }
        return 0;
    }
    LRESULT result = 0;
    if (OnMessage(msg, wp, lp, &result))
        return result;
    return DefWindowProcW(hwnd_, msg, wp, lp);
}

void SpriteWindow::Resize(int logical_w, int logical_h) {
    logical_w_ = logical_w;
    logical_h_ = logical_h;
    SIZE p = { app::S(logical_w), app::S(logical_h) };
    if (!buf_.create(p.cx, p.cy))
        return;
    SetWindowPos(hwnd_, NULL, 0, 0, p.cx, p.cy, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);
}

void SpriteWindow::Show(bool show) {
    ShowWindow(hwnd_, show ? SW_SHOWNOACTIVATE : SW_HIDE);
}

void SpriteWindow::Present() {
    if (buf_.empty() || !hwnd_)
        return;
    HDC screen = GetDC(NULL);
    BLENDFUNCTION bf = { AC_SRC_OVER, 0, 255, AC_SRC_ALPHA };
    POINT src = { 0, 0 };
    SIZE size = { buf_.width(), buf_.height() };
    UpdateLayeredWindow(hwnd_, screen, NULL, &size, buf_.dc(), &src, 0, &bf, ULW_ALPHA);
    ReleaseDC(NULL, screen);
    if (!app::opt().dump.empty())
        DumpFrame();
}

// The screenshot harness reads the composed frame with its real alpha from this file
// (PrintWindow flattens transparency to black).
void SpriteWindow::DumpFrame() const {
    if (!buf_.empty())
        gdi::write_frame_dump(app::opt().dump.c_str(), buf_);
}

void SpriteWindow::SetTopmost(bool on) {
    topmost_ = on;
    SetWindowPos(hwnd_, on ? HWND_TOPMOST : HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
}

void SpriteWindow::Close() {
    if (hwnd_)
        DestroyWindow(hwnd_);
}

void SpriteWindow::TrayAttach(i18n::StrId tip) {
    if (app::opt().quit_after_ms > 0 && !app::opt().tray)
        return;                         // test run: never leave an icon in a real notification area
    tray_.add(hwnd_, icon_.get(), i18n::Tr(tip), kTrayMessage, kTrayId);
    tray_version_4_ = tray_.version4();
}

void SpriteWindow::TrayRetip(i18n::StrId tip) {
    tray_.set_tip(i18n::Tr(tip));
}

void SpriteWindow::TrayBalloon(i18n::StrId title, const std::wstring& text, DWORD icon) {
    tray_.balloon(i18n::Tr(title), text.c_str(), icon);
    // (one line of the log for one balloon: a line break in the text is written as \n)
    std::wstring said = text;
    for (size_t at = said.find(L'\n'); at != std::wstring::npos; at = said.find(L'\n'))
        said.replace(at, 1, L"\\n");
    app::Log(L"balloon: icon=%lu title=\"%s\" text=\"%s\"", static_cast<unsigned long>(icon), i18n::Tr(title),
             said.c_str());
}

void SpriteWindow::OnTrayEvent(UINT event, int x, int y) {
    POINT at = { x, y };
    switch (event) {
    case WM_CONTEXTMENU:
    case WM_RBUTTONUP:
        PopupMenu(at);
        break;
    case NIN_SELECT:
    case NIN_KEYSELECT:
        OnDoubleClick(at);                  // single left click / Enter on a version-4 tray icon
        break;
    case WM_LBUTTONDBLCLK:
        OnDoubleClick(at);
        break;
    default:
        SetForegroundWindow(hwnd_);
        break;
    }
}

void SpriteWindow::PopupMenu(POINT screen) {
    gdi::Menu menu(CreatePopupMenu());
    if (!menu.get()) {
        app::Log(L"CreatePopupMenu failed: %lu", GetLastError());
        return;
    }
    POINT pt = screen;
    OnBuildMenu(menu.get(), pt);
    const int count = GetMenuItemCount(menu.get());
    if (app::opt().show == L"menu") {
        app::Log(L"popup menu built: %d items (error %lu)", count, GetLastError());
        LogMenuItems(menu.get(), L"");        // screenshot harness: a private desktop has no foreground
        return;                               // window, so the popup could never open
    }
    if (count <= 0)
        return;
    SetForegroundWindow(hwnd_);                     // lets the menu close when the user clicks outside
    TrackPopupMenu(menu.get(), TPM_RIGHTBUTTON | TPM_LEFTALIGN | TPM_TOPALIGN, pt.x, pt.y, 0, hwnd_, NULL);
    PostMessageW(hwnd_, WM_NULL, 0, 0);
}

POINT SpriteWindow::BottomRightOfWorkArea(int width, int height) const {
    RECT work;
    if (!SystemParametersInfoW(SPI_GETWORKAREA, 0, &work, 0)) {
        work.left = work.top = 0;
        work.right = GetSystemMetrics(SM_CXSCREEN);
        work.bottom = GetSystemMetrics(SM_CYSCREEN);
    }
    POINT p = { work.right - width, work.bottom - height };
    return p;
}

POINT SpriteWindow::CenterOfScreen(int width, int height) const {
    POINT p = { (GetSystemMetrics(SM_CXSCREEN) - width) / 2, (GetSystemMetrics(SM_CYSCREEN) - height) / 2 };
    return p;
}

void SpriteWindow::RestorePosition(POINT default_logical) {
    RestorePositionPx(app::S(default_logical));
}

void SpriteWindow::RestorePositionPx(POINT fallback) {
    RECT rc;
    GetWindowRect(hwnd_, &rc);
    const int w = rc.right - rc.left, h = rc.bottom - rc.top;
    SIZE screen = { GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN) };
    POINT pos = fallback;
    if (app::opt().pos_x != INT_MIN) {
        pos.x = app::opt().pos_x;
        pos.y = app::opt().pos_y;
    } else if (!section_.empty()) {
        // the original rule: a saved position is only trusted while the screen size is unchanged
        if (settings::GetInt(section_.c_str(), L"desktopx", 0) == screen.cx &&
            settings::GetInt(section_.c_str(), L"desktopy", 0) == screen.cy) {
            pos.x = settings::GetInt(section_.c_str(), L"x", pos.x);
            pos.y = settings::GetInt(section_.c_str(), L"y", pos.y);
        }
    }
    // ...and it must still be on a monitor (the original happily restored windows onto unplugged screens)
    RECT wr = { pos.x, pos.y, pos.x + w, pos.y + h };
    if (!MonitorFromRect(&wr, MONITOR_DEFAULTTONULL)) {
        pos = fallback;
        wr.left = pos.x; wr.top = pos.y; wr.right = pos.x + w; wr.bottom = pos.y + h;
        if (!MonitorFromRect(&wr, MONITOR_DEFAULTTONULL)) {
            pos.x = (screen.cx - w) / 2;
            pos.y = (screen.cy - h) / 2;
        }
    }
    SetWindowPos(hwnd_, NULL, pos.x, pos.y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
    user_moved_ = false;
}

void SpriteWindow::SavePosition() {
    if (section_.empty())
        return;
    RECT rc;
    GetWindowRect(hwnd_, &rc);
    settings::SetInt(section_.c_str(), L"x", rc.left);
    settings::SetInt(section_.c_str(), L"y", rc.top);
    settings::SetInt(section_.c_str(), L"desktopx", GetSystemMetrics(SM_CXSCREEN));
    settings::SetInt(section_.c_str(), L"desktopy", GetSystemMetrics(SM_CYSCREEN));
}

}  // namespace app
