// Base class of every accessory window: a borderless, per-pixel-alpha ("layered") popup with a
// premultiplied back buffer.  Provides what the 2003 originals each hand-rolled (plus what they got
// wrong): drag by any opaque pixel, tray icon + popup menu, DPI-aware scaling, position persistence
// that survives resolution changes, top-most handling, clean shutdown.
#pragma once
#include "../win_compat.h"
#include "app.h"
#include "gdi.h"
#include "settings.h"
#include "tray.h"

namespace app {

// message the tray icon sends its owner (wParam/lParam per the version-4 protocol)
const UINT kTrayMessage = WM_APP + 1;

class SpriteWindow {
public:
    SpriteWindow();
    virtual ~SpriteWindow();
    // Every accessory process hosts exactly one main window: this is its message loop.
    int Run(const wchar_t* class_name, i18n::StrId title);
    HWND hwnd() const { return hwnd_; }
    const std::wstring& section() const { return section_; }

    void Resize(int logical_w, int logical_h);      // back buffer + window to a logical size
    void Show(bool show = true);
    int logical_w() const { return logical_w_; }
    int logical_h() const { return logical_h_; }
    gdi::Bitmap32& buf() { return buf_; }
    void Present();                                 // push the back buffer to the screen
    void RenderFrame() { if (!buf_.empty()) { OnPaint(buf_); Present(); } }
    void SetTopmost(bool on);
    bool topmost() const { return topmost_; }
    void PopupMenu(POINT screen);
    void Close();
    void TrayAttach(i18n::StrId tip);
    void TrayRetip(i18n::StrId tip);
    // What the user is told without a box in the way: a balloon over the tray icon (nothing where
    // there is none, as in a test run), and a line of the log either way.
    void TrayBalloon(i18n::StrId title, const std::wstring& text, DWORD icon);

protected:
    // ---- customisation points ----
    virtual void OnCreated() = 0;                   // load sprites, then call Resize()
    virtual void OnPaint(gdi::Bitmap32&) = 0;       // compose one frame into the back buffer
    virtual void OnScaleChanged() {}                // DPI changed: reload scaled sprites
    virtual void OnTimer(int /*id*/) {}
    virtual void OnCommand(int /*id*/) {}
    virtual void OnBuildMenu(HMENU /*menu*/, POINT /*screen*/) {}
    virtual void OnTrayEvent(UINT event, int x, int y);
    virtual void OnDoubleClick(POINT /*screen*/) {}
    virtual void OnRightClick(POINT screen) { PopupMenu(screen); }
    // An opaque pixel under the mouse, in logical pixels.  HTCAPTION (the default) lets the system drag
    // the window by it, as the 2003 accessories were dragged anywhere; an accessory that takes clicks
    // itself answers HTCLIENT for those pixels and gets the client mouse messages through OnMessage.
    virtual int OnHitTest(POINT /*logical*/) { return HTCAPTION; }
    virtual void OnDestroy() {}
    virtual void OnDisplayChange() {}
    virtual bool OnMessage(UINT, WPARAM, LPARAM, LRESULT*) { return false; }
    virtual int icon_res_id() const = 0;             // IDR_<MODULE>_ICON

    void set_section(const wchar_t* s) { section_ = s; }
    void RestorePosition(POINT default_logical);
    void RestorePositionPx(POINT default_physical);   // default anchored to the screen, not to the scale
    void SavePosition();
    // Where the originals put a new accessory: the bottom-right corner of the primary work area.
    POINT BottomRightOfWorkArea(int width, int height) const;
    POINT CenterOfScreen(int width, int height) const;       // (the original calendar's default place)
    void SetTimerMs(int id, int ms) { SetTimer(hwnd_, static_cast<UINT_PTR>(id), static_cast<UINT>(ms), NULL); }
    void KillTimerId(int id) { KillTimer(hwnd_, static_cast<UINT_PTR>(id)); }
    // An accessory whose window is not on the screen until something puts it there (the mail checker's
    // plane): the window stays hidden once it is made.
    void StartHidden() { hidden_start_ = true; }

private:
    static LRESULT CALLBACK WndProcThunk(HWND, UINT, WPARAM, LPARAM);
    LRESULT WndProc(UINT msg, WPARAM wp, LPARAM lp);
    void ApplyDpi(UINT dpi);
    void DumpFrame() const;

    HWND hwnd_;
    gdi::Bitmap32 buf_;
    gdi::Icon icon_;
    Tray tray_;
    std::wstring section_;
    std::wstring class_name_;
    int logical_w_, logical_h_;
    bool topmost_;
    bool in_size_move_;
    bool user_moved_;
    bool tray_version_4_;
    bool hidden_start_;
};

}  // namespace app
