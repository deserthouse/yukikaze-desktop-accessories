// Compatibility shims for the MinGW-w64 headers bundled with CodeBlocks MinGW GCC 4.9.2 (tdm-1, 2014),
// the only native compiler on the development machine.  Every workaround below was established
// empirically by tests/toolchain_probe.cpp (run: tools/build.py --probe).
#pragma once

#ifndef WINVER
#define WINVER 0x0A00
#endif
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0A00
#endif
#ifndef _WIN32_IE
#define _WIN32_IE 0x0700        // without it these headers hide InitCommonControlsEx, UDM_SETRANGE32, ...
#endif
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX

#include <windows.h>
#include <windowsx.h>
#include <objbase.h>            // REFIID: shellapi.h needs it and does not pull it in itself
#include <commctrl.h>
#include <commdlg.h>
#include <shellapi.h>
#include <shlobj.h>
#include <mmsystem.h>
#include <uxtheme.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <string>
#include <vector>
#include <memory>
#include <algorithm>

// msimg32.h is not shipped: declare what we call
extern "C" {
WINGDIAPI BOOL WINAPI AlphaBlend(HDC, int, int, int, int, HDC, int, int, int, int, BLENDFUNCTION);
WINGDIAPI BOOL WINAPI TransparentBlt(HDC, int, int, int, int, HDC, int, int, int, int, UINT);
}

#ifndef CRYPTPROTECT_UI_FORBIDDEN
#define CRYPTPROTECT_UI_FORBIDDEN 0x1
#endif

// ---- constants absent from the 2014 headers ----
#ifndef WM_DPICHANGED
#define WM_DPICHANGED 0x02E0
#endif
#ifndef SS_EDITCONTROL
#define SS_EDITCONTROL 0x2000L                       // a static that wraps its text like an edit control
#endif
#ifndef NIF_SHOWTIP
#define NIF_SHOWTIP 0x80
#endif
#ifndef NIN_SELECT
#define NIN_SELECT (WM_USER + 0)
#define NIN_KEYSELECT (WM_USER + 1)
#define NIN_BALLOONSHOW (WM_USER + 2)
#define NIN_BALLOONHIDE (WM_USER + 3)
#define NIN_BALLOONTIMEOUT (WM_USER + 4)
#endif
#ifndef MUI_LANGUAGE_NAME
// GetUserPreferredUILanguages output formats.  0x4 is the ID format ("0409"): with it the function
// answers "0409\00804\0" where the caller expects "en-US\0zh-CN\0".
#define MUI_LANGUAGE_ID 0x4
#define MUI_LANGUAGE_NAME 0x8
#endif
typedef wchar_t* PZZWSTR;
#ifndef LANG_ZH_CN
#define LANG_ZH_CN MAKELANGID(LANG_CHINESE, SUBLANG_CHINESE_SIMPLIFIED)
#endif

// ---- APIs newer than the 2014 import libraries: resolved at run time (win_compat.cpp) ----
typedef UINT (WINAPI *PFN_GetDpiForWindow)(HWND);
typedef int  (WINAPI *PFN_GetSystemMetricsForDpi)(int, UINT);

inline UINT DpiForWindow(HWND hwnd) {
    static PFN_GetDpiForWindow fn = (PFN_GetDpiForWindow)GetProcAddress(GetModuleHandleW(L"user32"), "GetDpiForWindow");
    if (fn && hwnd)
        return fn(hwnd);
    HDC dc = GetDC(NULL);
    UINT dpi = dc ? (UINT)GetDeviceCaps(dc, LOGPIXELSX) : 96;
    if (dc)
        ReleaseDC(NULL, dc);
    return dpi;
}

inline int SystemMetricsForDpi(int index, UINT dpi) {
    static PFN_GetSystemMetricsForDpi fn = (PFN_GetSystemMetricsForDpi)GetProcAddress(GetModuleHandleW(L"user32"), "GetSystemMetricsForDpi");
    return fn ? fn(index, dpi) : GetSystemMetrics(index);
}

namespace compat {
BOOL GetUserPreferredUILanguages(ULONG flags, ULONG* count, PZZWSTR languages, ULONG* size);
LANGID SetThreadUILanguage(LANGID lang_id);
uint64_t TickCount64();
}
