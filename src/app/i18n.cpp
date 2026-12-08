#include "i18n.h"
#include <stdarg.h>

namespace i18n {

namespace {

Lang g_lang = English;

typedef wchar_t* PZZWSTR_;
typedef BOOL (WINAPI *PFN_GetUserPreferredUILanguages)(ULONG, ULONG*, PZZWSTR_, ULONG*);
typedef LANGID (WINAPI *PFN_SetThreadUILanguage)(LANGID);

bool starts_with(const wchar_t* s, const wchar_t* prefix) {
    while (*prefix) {
        if (*s++ != *prefix++)
            return false;
    }
    return true;
}

// ja / zh / en from a BCP-47 tag such as "zh-Hans-CN" or "en-US"; kStrNone-like -1 when unsupported.
int MatchTag(const wchar_t* tag) {
    if (starts_with(tag, L"ja")) return Japanese;
    if (starts_with(tag, L"zh")) return SimplifiedChinese;   // Traditional users get Simplified for now
    if (starts_with(tag, L"en")) return English;
    return -1;
}

}  // namespace

Lang Detect(const std::wstring& override_lang) {
    if (!override_lang.empty()) {
        int m = MatchTag(override_lang.c_str());
        if (m >= 0)
            return static_cast<Lang>(m);
    }
    static PFN_GetUserPreferredUILanguages pref = NULL;
    static bool resolved = false;
    if (!resolved) {
        pref = (PFN_GetUserPreferredUILanguages)GetProcAddress(GetModuleHandleW(L"kernel32"), "GetUserPreferredUILanguages");
        resolved = true;
    }
    if (pref) {
        ULONG num = 0, size = 0;
        if (pref(MUI_LANGUAGE_NAME, &num, NULL, &size) || GetLastError() == ERROR_INSUFFICIENT_BUFFER) {
            // The documented unit of `size` is bytes, but Windows 10/11 fills in the CHARACTER count
            // ("zh-CN\0en-US\0\0" = 13) while writing UTF-16 (26 bytes).  Size the buffer for
            // either convention: half of it once wrote ten bytes past a 16-byte heap block on every
            // start without --lang.
            std::vector<wchar_t> buf(size + 2, 0);
            if (pref(MUI_LANGUAGE_NAME, &num, &buf[0], &size)) {
                const wchar_t* p = &buf[0];
                for (ULONG i = 0; i < num && *p; i++) {
                    int m = MatchTag(p);
                    if (m >= 0)
                        return static_cast<Lang>(m);
                    p += wcslen(p) + 1;
                }
            }
        }
    }
    LANGID id = GetUserDefaultUILanguage();
    if (PRIMARYLANGID(id) == LANG_JAPANESE) return Japanese;
    if (PRIMARYLANGID(id) == LANG_CHINESE) return SimplifiedChinese;
    return English;
}

void SetCurrent(Lang lang) {
    g_lang = (lang >= 0 && lang < LangCount) ? lang : English;
    // let system-authored texts (message-box buttons, common dialogs) follow the same language
    static PFN_SetThreadUILanguage set_ui = NULL;
    static bool resolved = false;
    if (!resolved) {
        set_ui = (PFN_SetThreadUILanguage)GetProcAddress(GetModuleHandleW(L"kernel32"), "SetThreadUILanguage");
        resolved = true;
    }
    if (set_ui) {
        LANGID id = MAKELANGID(LANG_ENGLISH, SUBLANG_ENGLISH_US);
        if (g_lang == Japanese)
            id = MAKELANGID(LANG_JAPANESE, SUBLANG_DEFAULT);
        else if (g_lang == SimplifiedChinese)
            id = MAKELANGID(LANG_CHINESE, SUBLANG_CHINESE_SIMPLIFIED);
        (void)set_ui(id);
    }
}

Lang Current() { return g_lang; }

const wchar_t* Tr(StrId id) {
    if (id <= kStrNone || id >= kStrCount)
        return L"";
    const wchar_t* s = kStrings[g_lang][id];
    if (!s)
        s = kStrings[Japanese][id];
    return s ? s : L"";
}

std::wstring Fmt(StrId id, ...) {
    const wchar_t* fmt = Tr(id);
    wchar_t buf[1024];
    va_list ap;
    va_start(ap, id);
    _vsnwprintf(buf, 1024, fmt, ap);
    va_end(ap);
    buf[1023] = 0;
    return std::wstring(buf);
}

const wchar_t* LangCode(Lang lang) {
    switch (lang) {
        case Japanese: return L"ja";
        case SimplifiedChinese: return L"zh";
        default: return L"en";
    }
}

}  // namespace i18n
