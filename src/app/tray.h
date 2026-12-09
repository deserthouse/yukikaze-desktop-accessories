// Notification-area icon.  Uses the version-4 tray protocol (screen coordinates, NIN_SELECT /
// WM_CONTEXTMENU semantics, NIF_SHOWTIP) so the icons behave correctly on Windows 10/11 trays; falls
// back to the legacy protocol if the shell refuses NIM_SETVERSION.
#pragma once
#include "../win_compat.h"

namespace app {

class Tray {
public:
    Tray();
    ~Tray();
    bool add(HWND owner, HICON icon, const wchar_t* tip, UINT callback_message, UINT id = 1);
    void remove();
    bool valid() const { return added_; }
    bool version4() const { return v4_; }
    void set_tip(const wchar_t* tip);
    void set_icon(HICON icon);
    // A balloon above the icon: `text` up to 255 characters and `title` up to 63, longer ones cut;
    // `icon` one of NIIF_INFO / NIIF_WARNING / NIIF_ERROR.  Nothing where there is no icon.
    void balloon(const wchar_t* title, const wchar_t* text, DWORD icon);

private:
    NOTIFYICONDATAW nid_;
    bool added_;
    bool v4_;
};

}  // namespace app
