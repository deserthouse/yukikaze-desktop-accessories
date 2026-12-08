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

}  // namespace app
