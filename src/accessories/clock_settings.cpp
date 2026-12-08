#include "clock_settings.h"
#include "../app/app.h"
#include "../app/dialog.h"
#include "../res/resource_ids.h"

namespace clock_settings {

namespace {

enum {
    kTopmost = 1000, kAlarm = 1001, kHourEdit = 1002, kMinuteEdit = 1003, kTest = 1006,
    kSoundCombo = 1005, kHourSpin = 1008, kMinuteSpin = 1009,
};

const int kWave[2] = { IDR_WAVE_CLOCK00, IDR_WAVE_CLOCK01 };

struct Ctx {
    Prefs prefs;
    bool modal;
    int last_hour, last_minute;     // last valid edit contents, restored after an error message
};

int Clamp(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }

int EditValue(HWND dlg, int id) {
    wchar_t text[16];
    GetDlgItemTextW(dlg, id, text, 16);
    if (!text[0])
        return -1;                              // empty is not a number
    for (const wchar_t* p = text; *p; p++)
        if (*p < L'0' || *p > L'9')
            return -1;
    return _wtoi(text);
}

// Validates one time field when it loses the focus; an invalid value is reported and the previous
// valid one put back, exactly as the original did on EN_KILLFOCUS.
bool ValidateTime(HWND dlg, int id, int lo, int hi, int* last, i18n::StrId error) {
    const int v = EditValue(dlg, id);
    if (v >= lo && v <= hi) {
        *last = v;
        return true;
    }
    app::MsgBox(dlg, error, i18n::S_clock_err_title, MB_ICONERROR | MB_OK);
    SetDlgItemInt(dlg, id, static_cast<UINT>(*last), FALSE);
    return false;
}

INT_PTR CALLBACK Proc(HWND dlg, UINT msg, WPARAM wp, LPARAM lp) {
    Ctx* ctx = reinterpret_cast<Ctx*>(GetWindowLongPtrW(dlg, GWLP_USERDATA));
    switch (msg) {
    case WM_INITDIALOG: {
        ctx = reinterpret_cast<Ctx*>(lp);
        app::Log(L"settings dialog WM_INITDIALOG");
        SetWindowLongPtrW(dlg, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(ctx));
        ctx->last_hour = Clamp(ctx->prefs.hour, 0, 23);
        ctx->last_minute = Clamp(ctx->prefs.minute, 0, 59);
        SendDlgItemMessageW(dlg, kSoundCombo, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(i18n::Tr(i18n::S_clock_sound1)));
        SendDlgItemMessageW(dlg, kSoundCombo, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(i18n::Tr(i18n::S_clock_sound2)));
        SendDlgItemMessageW(dlg, kSoundCombo, CB_SETCURSEL, Clamp(ctx->prefs.sound, 0, 1), 0);
        CheckDlgButton(dlg, kTopmost, ctx->prefs.topmost ? BST_CHECKED : BST_UNCHECKED);
        CheckDlgButton(dlg, kAlarm, ctx->prefs.alarm ? BST_CHECKED : BST_UNCHECKED);
        SendDlgItemMessageW(dlg, kHourEdit, EM_LIMITTEXT, 2, 0);
        SendDlgItemMessageW(dlg, kMinuteEdit, EM_LIMITTEXT, 2, 0);
        SetDlgItemInt(dlg, kHourEdit, static_cast<UINT>(ctx->last_hour), FALSE);
        SetDlgItemInt(dlg, kMinuteEdit, static_cast<UINT>(ctx->last_minute), FALSE);
        // real spin controls (the original drew the arrows but never wired them up)
        SendDlgItemMessageW(dlg, kHourSpin, UDM_SETBUDDY, reinterpret_cast<WPARAM>(GetDlgItem(dlg, kHourEdit)), 0);
        SendDlgItemMessageW(dlg, kHourSpin, UDM_SETRANGE32, 0, 23);
        SendDlgItemMessageW(dlg, kMinuteSpin, UDM_SETBUDDY, reinterpret_cast<WPARAM>(GetDlgItem(dlg, kMinuteEdit)), 0);
        SendDlgItemMessageW(dlg, kMinuteSpin, UDM_SETRANGE32, 0, 59);
        return TRUE;
    }
    case WM_COMMAND:
        switch (LOWORD(wp)) {
        case IDOK: {
            if (ctx) {
                ctx->prefs.topmost = IsDlgButtonChecked(dlg, kTopmost) == BST_CHECKED;
                ctx->prefs.alarm = IsDlgButtonChecked(dlg, kAlarm) == BST_CHECKED;
                ctx->prefs.sound = static_cast<int>(SendDlgItemMessageW(dlg, kSoundCombo, CB_GETCURSEL, 0, 0));
                const int hour = EditValue(dlg, kHourEdit), minute = EditValue(dlg, kMinuteEdit);
                ctx->prefs.hour = hour >= 0 && hour <= 23 ? hour : ctx->last_hour;
                ctx->prefs.minute = minute >= 0 && minute <= 59 ? minute : ctx->last_minute;
            }
            if (ctx && !ctx->modal)
                DestroyWindow(dlg);
            else
                EndDialog(dlg, 1);
            return TRUE;
        }
        case IDCANCEL:
            if (ctx && !ctx->modal)
                DestroyWindow(dlg);
            else
                EndDialog(dlg, 2);
            return TRUE;
        case kTest:
            Play(static_cast<int>(SendDlgItemMessageW(dlg, kSoundCombo, CB_GETCURSEL, 0, 0)));
            return TRUE;
        case kHourEdit:
            if (HIWORD(wp) == EN_KILLFOCUS && ctx)
                ValidateTime(dlg, kHourEdit, 0, 23, &ctx->last_hour, i18n::S_clock_err_hours);
            return TRUE;
        case kMinuteEdit:
            if (HIWORD(wp) == EN_KILLFOCUS && ctx)
                ValidateTime(dlg, kMinuteEdit, 0, 59, &ctx->last_minute, i18n::S_clock_err_minutes);
            return TRUE;
        }
        break;
    }
    return FALSE;
}

app::DialogTemplate Build() {
    // The original was 143 dialog units wide, tuned for Japanese; English labels need more room, so
    // the same arrangement is spread over 164 units (one unit scales with the font of the language).
    const wchar_t* face;
    int point_size;
    app::UiFont(&face, &point_size);
    app::DialogTemplate t;
    t.rect(0, 0, 164, 170).title(i18n::Tr(i18n::S_common_settings)).font(point_size, face);
    const DWORD tab = WS_TABSTOP | WS_VISIBLE;
    const DWORD spin = UDS_SETBUDDYINT | UDS_ALIGNRIGHT | UDS_ARROWKEYS | UDS_NOTHOUSANDS | WS_VISIBLE;
    t.control(BS_DEFPUSHBUTTON | tab, 0, 52, 150, 46, 15, IDOK, MAKEINTRESOURCEW(app::DC_BUTTON), i18n::Tr(i18n::S_common_ok));
    t.control(BS_PUSHBUTTON | tab, 0, 110, 150, 46, 15, IDCANCEL, MAKEINTRESOURCEW(app::DC_BUTTON), i18n::Tr(i18n::S_common_cancel));
    t.control(BS_AUTOCHECKBOX | tab, 0, 13, 7, 120, 10, kTopmost, MAKEINTRESOURCEW(app::DC_BUTTON), i18n::Tr(i18n::S_clock_always_on_top));
    t.control(BS_GROUPBOX | WS_VISIBLE, 0, 7, 29, 150, 112, static_cast<DWORD>(-1), MAKEINTRESOURCEW(app::DC_BUTTON), L"");
    t.control(BS_AUTOCHECKBOX | tab, 0, 13, 34, 120, 10, kAlarm, MAKEINTRESOURCEW(app::DC_BUTTON), i18n::Tr(i18n::S_clock_alarm_on));
    t.control(SS_LEFT | WS_VISIBLE, 0, 13, 57, 44, 12, static_cast<DWORD>(-1), MAKEINTRESOURCEW(app::DC_STATIC), i18n::Tr(i18n::S_clock_alarm_time));
    t.control(ES_AUTOHSCROLL | ES_NUMBER | tab, WS_EX_CLIENTEDGE, 59, 56, 21, 14, kHourEdit, MAKEINTRESOURCEW(app::DC_EDIT), L"");
    t.control(spin, 0, 77, 56, 9, 14, kHourSpin, UPDOWN_CLASSW, L"");
    t.control(SS_CENTER | SS_CENTERIMAGE | WS_VISIBLE, 0, 82, 56, 7, 14, static_cast<DWORD>(-1), MAKEINTRESOURCEW(app::DC_STATIC), i18n::Tr(i18n::S_clock_time_sep));
    t.control(ES_AUTOHSCROLL | ES_NUMBER | tab, WS_EX_CLIENTEDGE, 91, 56, 21, 14, kMinuteEdit, MAKEINTRESOURCEW(app::DC_EDIT), L"");
    t.control(spin, 0, 109, 56, 9, 14, kMinuteSpin, UPDOWN_CLASSW, L"");
    t.control(SS_LEFT | WS_VISIBLE, 0, 13, 85, 44, 12, static_cast<DWORD>(-1), MAKEINTRESOURCEW(app::DC_STATIC), i18n::Tr(i18n::S_clock_sound));
    t.control(CBS_DROPDOWNLIST | WS_VSCROLL | tab, 0, 59, 85, 94, 82, kSoundCombo, MAKEINTRESOURCEW(app::DC_COMBOBOX), L"");
    t.control(BS_PUSHBUTTON | tab, 0, 93, 110, 56, 14, kTest, MAKEINTRESOURCEW(app::DC_BUTTON), i18n::Tr(i18n::S_clock_sound_test));
    return t;
}

}  // namespace

void Play(int sound) {
    if (sound < 0 || sound > 1)
        return;
    PlaySoundW(MAKEINTRESOURCEW(kWave[sound]), app::inst(), SND_ASYNC | SND_RESOURCE | SND_NODEFAULT);
}

bool Show(HWND owner, bool modal, Prefs* prefs) {
    if (!modal) {
        // harness only: the context lives as long as the process
        Ctx* ctx = new Ctx;
        ctx->prefs = *prefs;
        ctx->modal = false;
        ctx->last_hour = ctx->last_minute = 0;
        app::DialogTemplate t = Build();
        HWND h = CreateModeless(t, owner, Proc, reinterpret_cast<LPARAM>(ctx));
        if (h)
            ShowWindow(h, SW_SHOWNOACTIVATE);     // a modeless dialog starts hidden unless WS_VISIBLE
        app::Log(L"settings dialog (modeless): hwnd %p, error %lu, controls %u", h, GetLastError(), static_cast<unsigned>(t.count()));
        return false;
    }
    Ctx ctx;
    ctx.prefs = *prefs;
    ctx.modal = true;
    ctx.last_hour = ctx.last_minute = 0;
    app::DialogTemplate t = Build();
    const INT_PTR result = app::RunDialog(t, owner, Proc, reinterpret_cast<LPARAM>(&ctx));
    app::Log(L"settings dialog (modal): result %d, error %lu", static_cast<int>(result), GetLastError());
    if (result != 1)
        return false;
    *prefs = ctx.prefs;
    return true;
}

}  // namespace clock_settings
