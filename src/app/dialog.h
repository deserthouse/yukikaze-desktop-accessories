// In-memory dialog templates (DLGTEMPLATEEX).  Dialogs are built from code so that every caption
// comes from the i18n string table (language switch at run time, no per-language .rc files), while
// the dialog manager still does the laying out in dialog units -> automatic DPI scaling.
#pragma once
#include "../win_compat.h"

namespace app {

class DialogTemplate {
public:
    DialogTemplate();
    DialogTemplate& style(DWORD s);
    DialogTemplate& ex_style(DWORD s);
    DialogTemplate& rect(int x, int y, int cx, int cy);            // dialog units
    DialogTemplate& title(const wchar_t* text);
    DialogTemplate& font(int point_size, const wchar_t* face, WORD weight = 0, BYTE italic = 0, BYTE charset = 1);
    // cls: class name (L"BUTTON", L"msctls_updown32") or MAKEINTRESOURCE(ordinal) for the 6 system classes
    DialogTemplate& control(DWORD style, DWORD ex_style, int x, int y, int cx, int cy, DWORD id,
                             const wchar_t* cls, const wchar_t* text, const void* extra = NULL, size_t extra_bytes = 0);
    const DLGTEMPLATE* build() const;                               // valid until the next change/build
    size_t count() const { return (size_t)controls_; }

private:
    void put16(WORD v) const;
    void put32(DWORD v) const;
    void align2() const;
    void align4() const;
    void put_sz_or_ord(const wchar_t* p) const;

    mutable std::vector<BYTE> buf_;
    DWORD style_, ex_style_;
    int x_, y_, cx_, cy_, controls_;
    int point_size_;
    WORD weight_;
    BYTE italic_, charset_;
    std::wstring title_, face_;
};

// Runs a modal dialog described by `tpl` on behalf of `owner`.
INT_PTR RunDialog(const DialogTemplate& tpl, HWND owner, DLGPROC proc, LPARAM param);
// Creates a modeless one.
HWND CreateModeless(const DialogTemplate& tpl, HWND owner, DLGPROC proc, LPARAM param);

// The app's own message box.  (On current Windows the system MessageBox keeps its button captions in
// the system's language whatever the thread's UI language is - a Japanese or English UI would show
// Chinese buttons - so messages are dialogs of our own, laid out from their text.)  `kind` takes the
// MessageBox constants: one of MB_ICONERROR / MB_ICONWARNING / MB_ICONQUESTION / MB_ICONINFORMATION,
// one of MB_OK / MB_OKCANCEL / MB_YESNO, and MB_DEFBUTTON2.  -> IDOK, IDCANCEL, IDYES or IDNO.
int MessageDlg(HWND owner, const wchar_t* text, const wchar_t* caption, UINT kind);

// Localized UI font for the current language (first installed face of a per-language preference list).
void UiFont(const wchar_t** face, int* point_size);
bool FontInstalled(const wchar_t* face);

// Standard control ordinals
enum { DC_BUTTON = 0x80, DC_EDIT = 0x81, DC_STATIC = 0x82, DC_LISTBOX = 0x83, DC_SCROLLBAR = 0x84, DC_COMBOBOX = 0x85 };

}  // namespace app
