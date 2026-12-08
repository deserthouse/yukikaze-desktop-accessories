#include "win_compat.h"

namespace compat {

BOOL GetUserPreferredUILanguages(ULONG flags, ULONG* count, PZZWSTR languages, ULONG* size) {
    typedef BOOL (WINAPI *Fn)(ULONG, ULONG*, PZZWSTR, ULONG*);
    static Fn fn = (Fn)GetProcAddress(GetModuleHandleW(L"kernel32"), "GetUserPreferredUILanguages");
    return fn ? fn(flags, count, languages, size) : FALSE;
}

LANGID SetThreadUILanguage(LANGID lang_id) {
    typedef LANGID (WINAPI *Fn)(LANGID);
    static Fn fn = (Fn)GetProcAddress(GetModuleHandleW(L"kernel32"), "SetThreadUILanguage");
    return fn ? fn(lang_id) : 0;
}

uint64_t TickCount64() {
    typedef ULONGLONG (WINAPI *Fn)(void);
    static Fn fn = (Fn)GetProcAddress(GetModuleHandleW(L"kernel32"), "GetTickCount64");
    return fn ? static_cast<uint64_t>(fn()) : static_cast<uint64_t>(GetTickCount());
}

}  // namespace compat
