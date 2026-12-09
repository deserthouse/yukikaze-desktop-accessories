#include "mailcheck_settings.h"
#include "../app/app.h"
#include "../app/dialog.h"
#include "../app/settings.h"
#include "../app/sound.h"
#include "../res/resource_ids.h"
#include "mailcheck_model.h"
#include "mailcheck_words.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace mailcheck_settings {

namespace {

enum {
    kHost = 1000, kAccount = 1001, kPassword = 1002, kInterval = 1003, kIntervalSpin = 1004, kSound = 1005,
    kSoundTest = 1006, kProtocol = 1007, kPort = 1008, kPortDefault = 1009, kSecurity = 1010, kTest = 1011,
    kStatus = 1012, kAlways = 1013, kHint = 1014,
};

const int kWave[2] = { IDR_WAVE_MAIL0, IDR_WAVE_MAIL1 };
const wchar_t* const kPlaceKeys[4] = { L"x", L"y", L"desktopx", L"desktopy" };    // the original's, in [mailcheck]

struct Ctx {
    Prefs prefs;
    std::wstring password;     // what was typed in the field when OK was said
    bool modal;
    bool password_kept;
    Owner* owner;
    int last_interval;         // what the interval edit last showed in range
    bool testing;
    Ctx() : modal(true), password_kept(false), owner(NULL), last_interval(mailcheck::kIntervalDefault), testing(false) {}
};

std::wstring Trim(const std::wstring& text) {
    size_t from = 0, to = text.size();
    while (from < to && iswspace(text[from]))
        from++;
    while (to > from && iswspace(text[to - 1]))
        to--;
    return text.substr(from, to - from);
}

std::wstring Field(HWND dlg, int id) {
    wchar_t text[520];
    GetDlgItemTextW(dlg, id, text, 520);
    return Trim(text);
}

// A number typed in a field; -1 where it is not one.
int Number(const std::wstring& text) {
    if (text.empty())
        return -1;
    for (size_t i = 0; i < text.size(); i++)
        if (text[i] < L'0' || text[i] > L'9')
            return -1;
    return _wtoi(text.c_str());
}

int Clamp(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

int Selected(HWND dlg, int id) {
    const LRESULT sel = SendDlgItemMessageW(dlg, id, CB_GETCURSEL, 0, 0);
    return sel == CB_ERR ? 0 : static_cast<int>(sel);
}

// The protocol's own port, for the way of connecting the dialog shows.
int DefaultPort(HWND dlg) {
    return mailcheck::Wire::DefaultPort(Selected(dlg, kProtocol), Selected(dlg, kSecurity) + 1);   // the list starts at STARTTLS
}

void ShowDefaultPort(HWND dlg) {
    wchar_t text[16];
    swprintf(text, L"%d", DefaultPort(dlg));
    SetDlgItemTextW(dlg, kPort, text);
}

// "default" ticked: the port field shows the protocol's port and takes no typing.
void PortMode(HWND dlg) {
    const bool standard = IsDlgButtonChecked(dlg, kPortDefault) == BST_CHECKED;
    EnableWindow(GetDlgItem(dlg, kPort), standard ? FALSE : TRUE);
    if (standard)
        ShowDefaultPort(dlg);
}

// The interval edit as it stands: within 1 .. 60, it is what the dialog goes with from now on.
void ReadInterval(HWND dlg, Ctx* ctx) {
    const int value = Number(Field(dlg, kInterval));
    if (mailcheck::IntervalInRange(value))
        ctx->last_interval = value;
}

// Leaving the interval edit with something out of range in it: the original's box, and the last
// value that was in range put back - as the original put it back, as "%2d".
void CheckInterval(HWND dlg, Ctx* ctx) {
    const int value = Number(Field(dlg, kInterval));
    if (mailcheck::IntervalInRange(value))
        return;
    app::Log(L"settings dialog: interval %d is out of range: the box", value);
    app::MessageDlg(dlg, i18n::Tr(i18n::S_mail_err_interval), i18n::Tr(i18n::S_mail_err_interval_title), MB_ICONERROR | MB_OK);
    char text[16];
    mailcheck::IntervalText(ctx->last_interval, text);
    wchar_t wide[16];
    swprintf(wide, L"%S", text);
    SetDlgItemTextW(dlg, kInterval, wide);
}

void Fill(HWND dlg, Ctx* ctx) {
    const Prefs& p = ctx->prefs;
    SendDlgItemMessageW(dlg, kProtocol, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(i18n::Tr(i18n::S_mail_pop3)));
    SendDlgItemMessageW(dlg, kProtocol, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(i18n::Tr(i18n::S_mail_imap)));
    SendDlgItemMessageW(dlg, kProtocol, CB_SETCURSEL, p.protocol == mailcheck::kImap ? 1 : 0, 0);
    SendDlgItemMessageW(dlg, kSecurity, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(i18n::Tr(i18n::S_mail_sec_starttls)));
    SendDlgItemMessageW(dlg, kSecurity, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(i18n::Tr(i18n::S_mail_sec_tls)));
    SendDlgItemMessageW(dlg, kSecurity, CB_SETCURSEL, p.security == mailcheck::kStartTls ? 0 : 1, 0);
    SendDlgItemMessageW(dlg, kSound, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(i18n::Tr(i18n::S_mail_sound0)));
    SendDlgItemMessageW(dlg, kSound, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(i18n::Tr(i18n::S_mail_sound1)));
    SendDlgItemMessageW(dlg, kSound, CB_SETCURSEL, Clamp(p.sound, 0, 1), 0);
    SendDlgItemMessageW(dlg, kHost, EM_LIMITTEXT, 255, 0);
    SendDlgItemMessageW(dlg, kAccount, EM_LIMITTEXT, 127, 0);
    SendDlgItemMessageW(dlg, kPassword, EM_LIMITTEXT, 255, 0);
    SetDlgItemTextW(dlg, kHost, p.host.c_str());
    SetDlgItemTextW(dlg, kAccount, p.account.c_str());
    // (the password kept is never shown: the field starts empty, and says so under itself)
    ShowWindow(GetDlgItem(dlg, kHint), ctx->password_kept ? SW_SHOWNA : SW_HIDE);
    CheckDlgButton(dlg, kPortDefault, p.port > 0 ? BST_UNCHECKED : BST_CHECKED);
    if (p.port > 0)
        SetDlgItemInt(dlg, kPort, static_cast<UINT>(p.port), FALSE);
    PortMode(dlg);
    ctx->last_interval = Clamp(p.interval, mailcheck::kIntervalMin, mailcheck::kIntervalMax);
    SetDlgItemInt(dlg, kInterval, static_cast<UINT>(ctx->last_interval), FALSE);
    // a real spin on the interval edit, wrapping at both ends as the original's did (1 under 1 is 60)
    SendDlgItemMessageW(dlg, kIntervalSpin, UDM_SETBUDDY, reinterpret_cast<WPARAM>(GetDlgItem(dlg, kInterval)), 0);
    SendDlgItemMessageW(dlg, kIntervalSpin, UDM_SETRANGE32, mailcheck::kIntervalMin, mailcheck::kIntervalMax);
    CheckDlgButton(dlg, kAlways, p.always ? BST_CHECKED : BST_UNCHECKED);
}

// Where the dialog opens: where it was closed on this screen (yukikaze.ini, as the original kept it),
// kept whole on the screen; the middle of the screen otherwise.
void Place(HWND dlg) {
    const int screen_w = GetSystemMetrics(SM_CXSCREEN), screen_h = GetSystemMetrics(SM_CYSCREEN);
    RECT rc;
    GetWindowRect(dlg, &rc);
    const int width = rc.right - rc.left, height = rc.bottom - rc.top;
    POINT at = { (screen_w - width) / 2, (screen_h - height) / 2 };
    const int saved_w = settings::GetInt(L"mailcheck", kPlaceKeys[2], 0), saved_h = settings::GetInt(L"mailcheck", kPlaceKeys[3], 0);
    const int saved_x = settings::GetInt(L"mailcheck", kPlaceKeys[0], INT_MIN), saved_y = settings::GetInt(L"mailcheck", kPlaceKeys[1], INT_MIN);
    if (saved_x != INT_MIN && saved_y != INT_MIN && saved_w == screen_w && saved_h == screen_h) {
        at.x = Clamp(saved_x, 0, screen_w - width);
        at.y = Clamp(saved_y, 0, screen_h - height);
    }
    SetWindowPos(dlg, NULL, at.x, at.y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
}

// What closing the dialog writes, as the original's did: where it is and the screen it is on.
void KeepPlace(HWND dlg) {
    RECT rc;
    GetWindowRect(dlg, &rc);
    char out[4][16];
    mailcheck::PositionEntries(rc.left, rc.top, GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN), out);
    for (int i = 0; i < 4; i++)
        settings::SetInt(L"mailcheck", kPlaceKeys[i], atoi(out[i]));
}

// What the dialog shows.  -> false, with `error` saying which field is wanting.
bool Gather(HWND dlg, Ctx* ctx, Prefs* prefs, std::wstring* password, std::wstring* error) {
    *prefs = Prefs();
    prefs->host = Field(dlg, kHost);
    if (prefs->host.empty()) {
        *error = i18n::Tr(i18n::S_mail_err_server);
        return false;
    }
    prefs->account = Field(dlg, kAccount);
    if (prefs->account.empty()) {
        *error = i18n::Tr(i18n::S_mail_err_account);
        return false;
    }
    wchar_t typed[520];
    GetDlgItemTextW(dlg, kPassword, typed, 520);      // not trimmed: a password is what was typed
    *password = typed;
    if (password->empty() && !ctx->password_kept) {
        *error = i18n::Tr(i18n::S_mail_err_password);
        return false;
    }
    prefs->protocol = Selected(dlg, kProtocol) == 1 ? mailcheck::kImap : mailcheck::kPop3;
    prefs->security = Selected(dlg, kSecurity) + 1;
    if (IsDlgButtonChecked(dlg, kPortDefault) == BST_CHECKED) {
        prefs->port = 0;
    } else {
        const int port = Number(Field(dlg, kPort));
        if (port < 1 || port > 65535) {
            *error = i18n::Tr(i18n::S_mail_err_port);
            return false;
        }
        prefs->port = port;
    }
    // the interval as the field stands: in range, it is the dialog's; where it is not - the edit was left
    // without the box catching it, as OK does not take the focus from an edit - the original's box asks
    // for a number again, and the last one in range goes with
    const int interval = Number(Field(dlg, kInterval));
    if (mailcheck::IntervalInRange(interval))
        ctx->last_interval = interval;
    else
        CheckInterval(dlg, ctx);
    prefs->interval = ctx->last_interval;
    prefs->sound = Clamp(Selected(dlg, kSound), 0, 1);
    prefs->always = IsDlgButtonChecked(dlg, kAlways) == BST_CHECKED;
    return true;
}

void Complain(HWND dlg, const std::wstring& error) {
    app::MessageDlg(dlg, error.c_str(), i18n::Tr(i18n::S_mail_box_settings), MB_ICONERROR | MB_OK);
}

INT_PTR CALLBACK Proc(HWND dlg, UINT msg, WPARAM wp, LPARAM lp) {
    Ctx* ctx = reinterpret_cast<Ctx*>(GetWindowLongPtrW(dlg, GWLP_USERDATA));
    switch (msg) {
    case WM_INITDIALOG: {
        ctx = reinterpret_cast<Ctx*>(lp);
        app::Log(L"settings dialog WM_INITDIALOG");
        SetWindowLongPtrW(dlg, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(ctx));
        Fill(dlg, ctx);
        Place(dlg);
        return TRUE;
    }
    case kTestDone:
        if (ctx && ctx->testing) {
            int result = 0;
            std::string detail;
            ctx->testing = false;
            EnableWindow(GetDlgItem(dlg, kTest), TRUE);
            ctx->owner->Told(&result, &detail);
            SetDlgItemTextW(dlg, kStatus,
                            (result >= 0 ? i18n::Fmt(i18n::S_mail_test_ok, result) : mailcheck_words::TextOf(result, detail)).c_str());
            app::Log(L"settings dialog: test result=%d", result);
        }
        return TRUE;
    case WM_COMMAND:
        switch (LOWORD(wp)) {
        case IDOK: {
            Prefs prefs;
            std::wstring password, error;
            if (!ctx)
                return TRUE;
            if (!Gather(dlg, ctx, &prefs, &password, &error)) {
                Complain(dlg, error);
                return TRUE;
            }
            if (!ctx->owner->Save(prefs, password, &error)) {
                Complain(dlg, error);
                return TRUE;
            }
            ctx->prefs = prefs;
            ctx->password = password;
            KeepPlace(dlg);
            if (!ctx->modal) {                        // the harness's copy: kept, and left open to be seen
                app::Log(L"settings dialog: OK kept (modeless)");
                return TRUE;
            }
            EndDialog(dlg, 1);
            return TRUE;
        }
        case IDCANCEL:
            if (ctx)
                KeepPlace(dlg);
            if (ctx && !ctx->modal)
                DestroyWindow(dlg);
            else
                EndDialog(dlg, 2);
            return TRUE;
        case kTest: {
            Prefs prefs;
            std::wstring password, error;
            if (!ctx || ctx->testing)
                return TRUE;
            if (!Gather(dlg, ctx, &prefs, &password, &error)) {
                SetDlgItemTextW(dlg, kStatus, error.c_str());
                return TRUE;
            }
            if (ctx->owner->Test(dlg, kTestDone, prefs, password)) {
                ctx->testing = true;
                EnableWindow(GetDlgItem(dlg, kTest), FALSE);
                SetDlgItemTextW(dlg, kStatus, i18n::Tr(i18n::S_mail_test_running));
            } else {                                // a check is out already: the period's, or another test's
                SetDlgItemTextW(dlg, kStatus, i18n::Tr(i18n::S_mail_test_busy));
            }
            return TRUE;
        }
        case kSoundTest: {
            const int sound = Selected(dlg, kSound);
            // a test run (the screenshot harness) is never heard: no sound out of a private desktop
            if (app::opt().quit_after_ms > 0)
                app::Log(L"sound test not played in a test run: %d", sound);
            else
                app::PlayWave(kWave[sound]);
            return TRUE;
        }
        case kInterval:
            if (ctx) {
                if (HIWORD(wp) == EN_CHANGE)
                    ReadInterval(dlg, ctx);
                else if (HIWORD(wp) == EN_KILLFOCUS)
                    CheckInterval(dlg, ctx);
            }
            return TRUE;
        case kPortDefault:
            if (HIWORD(wp) == BN_CLICKED)
                PortMode(dlg);
            return TRUE;
        case kProtocol:
        case kSecurity:
            if (HIWORD(wp) == CBN_SELCHANGE && IsDlgButtonChecked(dlg, kPortDefault) == BST_CHECKED)
                ShowDefaultPort(dlg);
            return TRUE;
        }
        break;
    }
    return FALSE;
}

// The original's arrangement - names on the left, fields at x = 70 - with the protocol, the port and
// the way of connecting above it, and the test of the connection below.
app::DialogTemplate Build() {
    const wchar_t* face;
    int point_size;
    app::UiFont(&face, &point_size);
    app::DialogTemplate t;
    t.rect(0, 0, 200, 272).title(i18n::Tr(i18n::S_mail_settings_title)).font(point_size, face);
    const DWORD tab = WS_TABSTOP | WS_VISIBLE;
    const DWORD edit = ES_AUTOHSCROLL | tab;
    const DWORD combo = CBS_DROPDOWNLIST | WS_VSCROLL | tab;
    const wchar_t* label = MAKEINTRESOURCEW(app::DC_STATIC);
    const wchar_t* box = MAKEINTRESOURCEW(app::DC_BUTTON);
    t.control(BS_DEFPUSHBUTTON | tab, 0, 98, 254, 46, 15, IDOK, box, i18n::Tr(i18n::S_common_ok));
    t.control(BS_PUSHBUTTON | tab, 0, 148, 254, 46, 15, IDCANCEL, box, i18n::Tr(i18n::S_common_cancel));
    t.control(SS_LEFT | WS_VISIBLE, 0, 7, 11, 58, 10, static_cast<DWORD>(-1), label, i18n::Tr(i18n::S_mail_protocol));
    t.control(combo, 0, 68, 8, 120, 48, kProtocol, MAKEINTRESOURCEW(app::DC_COMBOBOX), L"");
    t.control(SS_LEFT | WS_VISIBLE, 0, 7, 31, 58, 10, static_cast<DWORD>(-1), label, i18n::Tr(i18n::S_mail_server));
    t.control(edit, WS_EX_CLIENTEDGE, 68, 28, 120, 14, kHost, MAKEINTRESOURCEW(app::DC_EDIT), L"");
    t.control(SS_LEFT | WS_VISIBLE, 0, 7, 53, 58, 10, static_cast<DWORD>(-1), label, i18n::Tr(i18n::S_mail_port));
    t.control(edit, WS_EX_CLIENTEDGE, 68, 50, 36, 14, kPort, MAKEINTRESOURCEW(app::DC_EDIT), L"");
    t.control(BS_AUTOCHECKBOX | tab, 0, 110, 52, 60, 12, kPortDefault, box, i18n::Tr(i18n::S_mail_port_default));
    t.control(SS_LEFT | WS_VISIBLE, 0, 7, 75, 58, 10, static_cast<DWORD>(-1), label, i18n::Tr(i18n::S_mail_security));
    t.control(combo, 0, 68, 72, 120, 48, kSecurity, MAKEINTRESOURCEW(app::DC_COMBOBOX), L"");
    t.control(SS_LEFT | WS_VISIBLE, 0, 7, 97, 58, 10, static_cast<DWORD>(-1), label, i18n::Tr(i18n::S_mail_account));
    t.control(edit, WS_EX_CLIENTEDGE, 68, 94, 120, 14, kAccount, MAKEINTRESOURCEW(app::DC_EDIT), L"");
    t.control(SS_LEFT | WS_VISIBLE, 0, 7, 119, 58, 10, static_cast<DWORD>(-1), label, i18n::Tr(i18n::S_mail_password));
    t.control(ES_PASSWORD | edit, WS_EX_CLIENTEDGE, 68, 116, 120, 14, kPassword, MAKEINTRESOURCEW(app::DC_EDIT), L"");
    t.control(SS_LEFT | WS_VISIBLE, 0, 68, 132, 124, 10, kHint, label, i18n::Tr(i18n::S_mail_password_kept));
    t.control(SS_LEFT | WS_VISIBLE, 0, 7, 153, 58, 10, static_cast<DWORD>(-1), label, i18n::Tr(i18n::S_mail_interval));
    t.control(ES_NUMBER | edit, WS_EX_CLIENTEDGE, 68, 150, 36, 14, kInterval, MAKEINTRESOURCEW(app::DC_EDIT), L"");
    t.control(UDS_SETBUDDYINT | UDS_ALIGNRIGHT | UDS_ARROWKEYS | UDS_WRAP | UDS_NOTHOUSANDS | WS_VISIBLE, 0, 104, 149, 9, 15,
              kIntervalSpin, UPDOWN_CLASSW, L"");
    t.control(SS_LEFT | WS_VISIBLE, 0, 108, 153, 40, 10, static_cast<DWORD>(-1), label, i18n::Tr(i18n::S_mail_minutes));
    t.control(SS_LEFT | WS_VISIBLE, 0, 7, 175, 58, 10, static_cast<DWORD>(-1), label, i18n::Tr(i18n::S_mail_sound));
    t.control(combo, 0, 68, 172, 72, 48, kSound, MAKEINTRESOURCEW(app::DC_COMBOBOX), L"");
    t.control(BS_PUSHBUTTON | tab, 0, 146, 172, 44, 14, kSoundTest, box, i18n::Tr(i18n::S_mail_sound_test));
    t.control(BS_AUTOCHECKBOX | tab, 0, 7, 196, 180, 12, kAlways, box, i18n::Tr(i18n::S_mail_notify_always));
    t.control(BS_PUSHBUTTON | tab, 0, 68, 216, 64, 14, kTest, box, i18n::Tr(i18n::S_mail_test));
    t.control(SS_LEFT | WS_VISIBLE, 0, 7, 234, 186, 18, kStatus, label, L"");
    return t;
}

}  // namespace

bool Show(HWND owner, bool modal, Prefs* prefs, bool password_kept, std::wstring* password, Owner* window) {
    if (!modal) {
        // the harness only: the context lives as long as the process
        Ctx* ctx = new Ctx;
        ctx->prefs = *prefs;
        ctx->modal = false;
        ctx->password_kept = password_kept;
        ctx->owner = window;
        app::DialogTemplate t = Build();
        HWND h = app::CreateModeless(t, owner, Proc, reinterpret_cast<LPARAM>(ctx));
        if (h)
            ShowWindow(h, SW_SHOWNOACTIVATE);     // a modeless dialog starts hidden unless WS_VISIBLE
        app::Log(L"settings dialog (modeless): hwnd %p, controls %u", h, static_cast<unsigned>(t.count()));
        return false;
    }
    Ctx ctx;
    ctx.prefs = *prefs;
    ctx.password_kept = password_kept;
    ctx.owner = window;
    app::DialogTemplate t = Build();
    const INT_PTR result = app::RunDialog(t, owner, Proc, reinterpret_cast<LPARAM>(&ctx));
    app::Log(L"settings dialog (modal): result %d", static_cast<int>(result));
    if (result != 1)
        return false;
    *prefs = ctx.prefs;
    *password = ctx.password;
    return true;
}

}  // namespace mailcheck_settings
