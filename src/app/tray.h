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

private:
    NOTIFYICONDATAW nid_;
    bool added_;
    bool v4_;
};

}  // namespace app
