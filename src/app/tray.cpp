#include "tray.h"

namespace app {

Tray::Tray() : added_(false), v4_(false) {
    memset(&nid_, 0, sizeof(nid_));
}

Tray::~Tray() {
    remove();
}

bool Tray::add(HWND owner, HICON icon, const wchar_t* tip, UINT callback_message, UINT id) {
    remove();
    memset(&nid_, 0, sizeof(nid_));
    nid_.cbSize = sizeof(nid_);
    nid_.hWnd = owner;
    nid_.uID = id;
    nid_.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP;
    nid_.uCallbackMessage = callback_message;
    nid_.hIcon = icon;
    wcsncpy(nid_.szTip, tip, 127);
    nid_.szTip[127] = 0;
    // no tray exists on a private desktop (screenshot harness): that is not an error
    if (!Shell_NotifyIconW(NIM_ADD, &nid_))
        return false;
    added_ = true;
    nid_.uVersion = NOTIFYICON_VERSION_4;
    v4_ = Shell_NotifyIconW(NIM_SETVERSION, &nid_) != FALSE;
    if (v4_) {
        nid_.uFlags = NIF_TIP | NIF_SHOWTIP;      // version-4 tooltips are opt-in
        Shell_NotifyIconW(NIM_MODIFY, &nid_);
    }
    nid_.uVersion = 0;
    return true;
}

void Tray::remove() {
    if (!added_)
        return;
    NOTIFYICONDATAW tmp = nid_;
    Shell_NotifyIconW(NIM_DELETE, &tmp);
    added_ = false;
}

void Tray::set_tip(const wchar_t* tip) {
    if (!added_)
        return;
    NOTIFYICONDATAW tmp = nid_;
    tmp.uFlags = NIF_TIP | NIF_SHOWTIP;
    wcsncpy(tmp.szTip, tip, 127);
    tmp.szTip[127] = 0;
    Shell_NotifyIconW(NIM_MODIFY, &tmp);
}

void Tray::set_icon(HICON icon) {
    if (!added_)
        return;
    NOTIFYICONDATAW tmp = nid_;
    tmp.uFlags = NIF_ICON;
    tmp.hIcon = icon;
    Shell_NotifyIconW(NIM_MODIFY, &tmp);
}

void Tray::balloon(const wchar_t* title, const wchar_t* text, DWORD icon) {
    if (!added_)
        return;
    NOTIFYICONDATAW tmp = nid_;
    tmp.uFlags = NIF_INFO;
    wcsncpy(tmp.szInfo, text, 255);             // the fields' sizes, less the terminator
    tmp.szInfo[255] = 0;
    wcsncpy(tmp.szInfoTitle, title, 63);
    tmp.szInfoTitle[63] = 0;
    tmp.dwInfoFlags = icon;
    Shell_NotifyIconW(NIM_MODIFY, &tmp);
}

}  // namespace app
