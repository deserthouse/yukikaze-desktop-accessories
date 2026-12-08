#include "dialog.h"
#include "app.h"

namespace app {

DialogTemplate::DialogTemplate()
    : style_(WS_POPUP | WS_CAPTION | WS_SYSMENU | DS_MODALFRAME | DS_SETFONT), ex_style_(0),
      x_(0), y_(0), cx_(0), cy_(0), controls_(0), point_size_(9), weight_(0), italic_(0), charset_(1) {
}

DialogTemplate& DialogTemplate::style(DWORD s) { style_ = s | DS_SETFONT; return *this; }
DialogTemplate& DialogTemplate::ex_style(DWORD s) { ex_style_ = s; return *this; }
DialogTemplate& DialogTemplate::rect(int x, int y, int cx, int cy) { x_ = x; y_ = y; cx_ = cx; cy_ = cy; return *this; }
DialogTemplate& DialogTemplate::title(const wchar_t* text) { title_ = text ? text : L""; return *this; }
DialogTemplate& DialogTemplate::font(int point_size, const wchar_t* face, WORD weight, BYTE italic, BYTE charset) {
    point_size_ = point_size;
    face_ = face ? face : L"";
    weight_ = weight;
    italic_ = italic;
    charset_ = charset;
    return *this;
}

void DialogTemplate::put16(WORD v) const {
    buf_.push_back(static_cast<BYTE>(v & 0xFF));
    buf_.push_back(static_cast<BYTE>(v >> 8));
}
void DialogTemplate::put32(DWORD v) const { put16(static_cast<WORD>(v & 0xFFFF)); put16(static_cast<WORD>(v >> 16)); }
void DialogTemplate::align2() const { if (buf_.size() & 1) buf_.push_back(0); }
void DialogTemplate::align4() const { while (buf_.size() & 3) buf_.push_back(0); }

void DialogTemplate::put_sz_or_ord(const wchar_t* p) const {
    if (p == NULL) {                            // "none" (no menu / default class) is a lone 0x0000
        put16(0);
        return;
    }
    if (IS_INTRESOURCE(p)) {
        put16(0xFFFF);
        put16(static_cast<WORD>(reinterpret_cast<ULONG_PTR>(p)));
    } else {
        for (const wchar_t* s = p; *s; s++)
            put16(*s);
        put16(0);
    }
}

DialogTemplate& DialogTemplate::control(DWORD style, DWORD ex_style, int x, int y, int cx, int cy, DWORD id,
                                        const wchar_t* cls, const wchar_t* text, const void* extra, size_t extra_bytes) {
    controls_++;
    align4();
    put32(0);                                   // helpID
    put32(ex_style);
    put32(style);
    put16(static_cast<WORD>(x)); put16(static_cast<WORD>(y));
    put16(static_cast<WORD>(cx)); put16(static_cast<WORD>(cy));
    put32(id);
    put_sz_or_ord(cls);
    put_sz_or_ord(text);
    align2();
    put16(static_cast<WORD>(extra_bytes));
    if (extra_bytes) {
        const BYTE* e = static_cast<const BYTE*>(extra);
        buf_.insert(buf_.end(), e, e + extra_bytes);
    }
    return *this;
}

const DLGTEMPLATE* DialogTemplate::build() const {
    std::vector<BYTE> head;
    buf_.swap(head);
    put16(1);                                   // dlgVer
    put16(0xFFFF);                              // signature: DLGTEMPLATEEX
    put32(0);                                   // helpID
    put32(ex_style_);
    put32(style_);
    put16(static_cast<WORD>(controls_));
    put16(static_cast<WORD>(x_)); put16(static_cast<WORD>(y_));
    put16(static_cast<WORD>(cx_)); put16(static_cast<WORD>(cy_));
    put_sz_or_ord(NULL);                        // no menu
    put_sz_or_ord(NULL);                        // no window class (default)
    put_sz_or_ord(title_.c_str());
    put16(static_cast<WORD>(point_size_));
    put16(weight_);
    buf_.push_back(italic_);
    buf_.push_back(charset_);
    put_sz_or_ord(face_.c_str());
    align4();
    buf_.insert(buf_.end(), head.begin(), head.end());
    // std::vector<BYTE> data is at least pointer aligned, which satisfies the DWORD alignment requirement
    return reinterpret_cast<const DLGTEMPLATE*>(&buf_[0]);
}

INT_PTR RunDialog(const DialogTemplate& tpl, HWND owner, DLGPROC proc, LPARAM param) {
    return DialogBoxIndirectParamW(app::inst(), tpl.build(), owner, proc, param);
}

HWND CreateModeless(const DialogTemplate& tpl, HWND owner, DLGPROC proc, LPARAM param) {
    return CreateDialogIndirectParamW(app::inst(), tpl.build(), owner, proc, param);
}

namespace {

struct EnumCtx {
    std::wstring want;
    bool found;
};

int CALLBACK enum_proc(const LOGFONTW* lf, const TEXTMETRICW*, DWORD, LPARAM lp) {
    EnumCtx* ctx = reinterpret_cast<EnumCtx*>(lp);
    if (_wcsicmp(lf->lfFaceName, ctx->want.c_str()) == 0) {
        ctx->found = true;
        return 0;
    }
    return 1;
}

}  // namespace

bool FontInstalled(const wchar_t* face) {
    LOGFONTW lf;
    memset(&lf, 0, sizeof(lf));
    lf.lfCharSet = DEFAULT_CHARSET;
    EnumCtx ctx;
    ctx.found = false;
    ctx.want = face;
    HDC dc = GetDC(NULL);
    EnumFontFamiliesExW(dc, &lf, enum_proc, reinterpret_cast<LPARAM>(&ctx), 0);
    ReleaseDC(NULL, dc);
    return ctx.found;
}

void UiFont(const wchar_t** face, int* point_size) {
    // the original used 9 pt "ＭＳ Ｐゴシック" everywhere
    static const wchar_t* const kJapanese[] = { L"Yu Gothic UI", L"Meiryo", L"\xFF2D\xFF33\xFF30\x30B4\x30B7\x30C3\x30AF", L"MS PGothic", NULL };
    static const wchar_t* const kChinese[] = { L"Microsoft YaHei UI", L"Microsoft YaHei", L"SimSun", NULL };
    static const wchar_t* const kEnglish[] = { L"Segoe UI", L"Tahoma", L"MS Shell Dlg", NULL };
    const wchar_t* const* list = kEnglish;
    if (i18n::Current() == i18n::Japanese) list = kJapanese;
    else if (i18n::Current() == i18n::SimplifiedChinese) list = kChinese;
    for (int i = 0; list[i]; i++) {
        if (FontInstalled(list[i])) {
            *face = list[i];
            *point_size = 9;
            return;
        }
    }
    *face = L"MS Shell Dlg";
    *point_size = 9;
}

namespace {

enum { kMessageIcon = 1000, kMessageText = 1001 };

struct MessageCtx {
    const wchar_t* text;
    UINT kind;
    int ids[2];                                   // the buttons' command ids, left to right
    int count;
};

int TextWidth(HDC dc, const wchar_t* s) {
    SIZE size = { 0, 0 };
    GetTextExtentPoint32W(dc, s, static_cast<int>(wcslen(s)), &size);
    return size.cx;
}

// Sizes the dialog to its message and puts everything in place, with the fonts and the scale the
// dialog really has (the template's rectangles are nominal).
void LayoutMessage(HWND dlg, const MessageCtx& ctx) {
    const HWND item = GetDlgItem(dlg, kMessageText);
    HDC dc = GetDC(item);
    const HGDIOBJ old = SelectObject(dc, reinterpret_cast<HGDIOBJ>(SendMessageW(item, WM_GETFONT, 0, 0)));
    RECT rc = { 0, 0, 0, 0 };
    DrawTextW(dc, ctx.text, -1, &rc, DT_CALCRECT | DT_NOPREFIX);            // as wide as the longest line
    const int most = app::S(440);
    if (rc.right > most) {                                                   // too wide for comfort: wrap it
        rc.right = most;
        rc.bottom = 0;
        DrawTextW(dc, ctx.text, -1, &rc, DT_CALCRECT | DT_NOPREFIX | DT_WORDBREAK);
    }
    const int text_w = rc.right, text_h = rc.bottom + app::S(2);
    int button_w[2] = { 0, 0 }, row_w = 0;                                   // wide enough for their captions
    for (int i = 0; i < ctx.count; i++) {
        wchar_t caption[64];
        GetDlgItemTextW(dlg, ctx.ids[i], caption, 64);
        button_w[i] = std::max(app::S(80), TextWidth(dc, caption) + app::S(24));
        row_w += button_w[i] + (i ? app::S(6) : 0);
    }
    SelectObject(dc, old);
    ReleaseDC(item, dc);

    const int margin = app::S(11), gap = app::S(10), icon = app::S(32), button_h = app::S(23);
    const int text_x = margin + icon + gap;
    const int client_w = std::max(text_x + text_w, margin + row_w) + margin;
    const int row_y = margin + std::max(text_h, icon) + gap;
    const int client_h = row_y + button_h + margin;
    RECT win, client;
    GetWindowRect(dlg, &win);
    GetClientRect(dlg, &client);
    const int outer_w = client_w + (win.right - win.left) - client.right;
    const int outer_h = client_h + (win.bottom - win.top) - client.bottom;
    // centred on the owner, and kept on its monitor's work area
    int x = (GetSystemMetrics(SM_CXSCREEN) - outer_w) / 2, y = (GetSystemMetrics(SM_CYSCREEN) - outer_h) / 2;
    const HWND owner = GetWindow(dlg, GW_OWNER);
    RECT of = { 0, 0, 0, 0 };
    if (owner && GetWindowRect(owner, &of)) {
        x = of.left + ((of.right - of.left) - outer_w) / 2;
        y = of.top + ((of.bottom - of.top) - outer_h) / 2;
    }
    MONITORINFO mi;
    memset(&mi, 0, sizeof(mi));
    mi.cbSize = sizeof(mi);
    RECT work = { 0, 0, GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN) };
    if (GetMonitorInfoW(MonitorFromWindow(owner ? owner : dlg, MONITOR_DEFAULTTONEAREST), &mi))
        work = mi.rcWork;
    const int left = static_cast<int>(work.left), top = static_cast<int>(work.top);
    x = std::max(left, std::min(x, static_cast<int>(work.right) - outer_w));
    y = std::max(top, std::min(y, static_cast<int>(work.bottom) - outer_h));
    SetWindowPos(dlg, NULL, x, y, outer_w, outer_h, SWP_NOZORDER | SWP_NOACTIVATE);
    MoveWindow(GetDlgItem(dlg, kMessageIcon), margin, margin, icon, icon, FALSE);
    MoveWindow(item, text_x, margin, text_w, text_h, FALSE);
    int bx = client_w - margin;                                   // the buttons end at the right margin
    for (int i = ctx.count - 1; i >= 0; i--) {
        bx -= button_w[i];
        MoveWindow(GetDlgItem(dlg, ctx.ids[i]), bx, row_y, button_w[i], button_h, TRUE);
        bx -= app::S(6);
    }
    const UINT face = ctx.kind & 0xF0;
    const wchar_t* icon_id = face == MB_ICONERROR ? IDI_HAND : face == MB_ICONWARNING ? IDI_EXCLAMATION
                        : face == MB_ICONQUESTION ? IDI_QUESTION : IDI_ASTERISK;
    const HICON big = static_cast<HICON>(LoadImageW(NULL, icon_id, IMAGE_ICON, icon, icon, LR_SHARED));
    SendDlgItemMessageW(dlg, kMessageIcon, STM_SETICON, reinterpret_cast<WPARAM>(big), 0);
}

INT_PTR CALLBACK MessageProc(HWND dlg, UINT msg, WPARAM wp, LPARAM lp) {
    MessageCtx* ctx = reinterpret_cast<MessageCtx*>(GetWindowLongPtrW(dlg, GWLP_USERDATA));
    switch (msg) {
    case WM_INITDIALOG: {
        ctx = reinterpret_cast<MessageCtx*>(lp);
        SetWindowLongPtrW(dlg, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(ctx));
        LayoutMessage(dlg, *ctx);
        if ((ctx->kind & MB_DEFBUTTON2) && ctx->count == 2) {
            SendDlgItemMessageW(dlg, ctx->ids[0], BM_SETSTYLE, BS_PUSHBUTTON, MAKELPARAM(TRUE, 0));
            SendDlgItemMessageW(dlg, ctx->ids[1], BM_SETSTYLE, BS_DEFPUSHBUTTON, MAKELPARAM(TRUE, 0));
            SetFocus(GetDlgItem(dlg, ctx->ids[1]));
            return FALSE;                      // the focus is where this procedure put it
        }
        break;
    }
    case WM_COMMAND:
        if (ctx) {
            for (int i = 0; i < ctx->count; i++) {
                if (LOWORD(wp) == static_cast<WORD>(ctx->ids[i])) {
                    EndDialog(dlg, ctx->ids[i]);
                    return TRUE;
                }
            }
            if (LOWORD(wp) == IDCANCEL) {      // Esc, or the close button: as the last button
                EndDialog(dlg, ctx->ids[ctx->count - 1]);
                return TRUE;
            }
        }
        break;
    }
    return FALSE;
}

}  // namespace

int MessageDlg(HWND owner, const wchar_t* text, const wchar_t* caption, UINT kind) {
    const UINT buttons = kind & 0x0F;
    const bool yes = buttons == MB_YESNO, both = yes || buttons == MB_OKCANCEL;
    MessageCtx ctx;
    ctx.text = text ? text : L"";
    ctx.kind = kind;
    ctx.count = both ? 2 : 1;
    ctx.ids[0] = yes ? IDYES : IDOK;
    ctx.ids[1] = yes ? IDNO : IDCANCEL;
    const wchar_t* face;
    int point_size;
    UiFont(&face, &point_size);
    const DWORD tab = WS_TABSTOP | WS_VISIBLE;
    DialogTemplate t;
    t.rect(0, 0, 220, 70).title(caption ? caption : L"").font(point_size, face);
    t.control(WS_VISIBLE | SS_ICON, 0, 0, 0, 0, 0, kMessageIcon, MAKEINTRESOURCEW(DC_STATIC), NULL);
    t.control(WS_VISIBLE | SS_LEFT | SS_EDITCONTROL | SS_NOPREFIX, 0, 0, 0, 0, 0, kMessageText, MAKEINTRESOURCEW(DC_STATIC), ctx.text);
    for (int i = 0; i < ctx.count; i++) {
        const i18n::StrId label = i == 0 ? (yes ? i18n::S_common_yes : i18n::S_common_ok)
                                         : (yes ? i18n::S_common_no : i18n::S_common_cancel);
        t.control((i == 0 ? BS_DEFPUSHBUTTON : BS_PUSHBUTTON) | tab, 0, 0, 0, 0, 0, static_cast<DWORD>(ctx.ids[i]),
                  MAKEINTRESOURCEW(DC_BUTTON), i18n::Tr(label));
    }
    return static_cast<int>(RunDialog(t, owner, MessageProc, reinterpret_cast<LPARAM>(&ctx)));
}

}  // namespace app
