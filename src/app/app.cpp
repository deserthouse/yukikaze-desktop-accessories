#include "app.h"
#include "dialog.h"
#include "settings.h"
#include <stdarg.h>

namespace {

HINSTANCE g_inst = NULL;
app::Options g_opt;
Scale g_scale = { 1, 1 };
HANDLE g_mutex = NULL;
FILE* g_log = NULL;

int gcd(int a, int b) {
    while (b) { int t = a % b; a = b; b = t; }
    return a;
}

bool digits(const wchar_t*& p, int count, int min, int max, WORD& field) {
    int out = 0;
    int v = 0;
    for (int i = 0; i < count; i++) {
        if (*p < L'0' || *p > L'9')
            return false;
        v = v * 10 + (*p++ - L'0');
    }
    if (v < min || v > max)
        return false;
    field = static_cast<WORD>(v);
    return true;
}

// --time YYYY-MM-DDThh:mm:ss (the separator may be 'T', ' ' or '_')
bool parse_time(const wchar_t* s, SYSTEMTIME& st) {
    memset(&st, 0, sizeof(st));
    if (!digits(s, 4, 1601, 9999, st.wYear)) return false;
    if (*s++ != L'-') return false;
    if (!digits(s, 2, 1, 12, st.wMonth)) return false;
    if (*s++ != L'-') return false;
    if (!digits(s, 2, 1, 31, st.wDay)) return false;
    if (*s != L'T' && *s != L' ' && *s != L'_')
        return *s == 0;
    s++;
    if (!digits(s, 2, 0, 23, st.wHour)) return false;
    if (*s++ != L':') return false;
    if (!digits(s, 2, 0, 59, st.wMinute)) return false;
    if (*s++ != L':') return false;
    if (!digits(s, 2, 0, 59, st.wSecond)) return false;
    return *s == 0;
}

bool parse_scale(const wchar_t* s, Scale& out) {
    const wchar_t* slash = wcschr(s, L'/');
    if (slash) {
        int num = _wtoi(s), den = _wtoi(slash + 1);
        if (num <= 0 || den <= 0) return false;
        int g = gcd(num, den);
        out.num = num / g; out.den = den / g;
        return true;
    }
    double v = _wtof(s);
    if (v <= 0.1 || v > 8.0) return false;
    int num = static_cast<int>(v * 1000 + 0.5), den = 1000;
    int g = gcd(num, den);
    out.num = num / g; out.den = den / g;
    return true;
}

std::wstring dir_of(const std::wstring& path) {
    size_t slash = path.find_last_of(L"\\/");
    return slash == std::wstring::npos ? std::wstring(L".") : path.substr(0, slash);
}

std::wstring class_for(const std::wstring& accessory) {
    return L"Yukikaze." + accessory;
}

}  // namespace

namespace app {

void JoinDesktop() {
    int argc = 0;
    LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv)
        return;
    for (int i = 1; i < argc - 1; i++) {
        if (wcscmp(argv[i], L"--desktop") != 0)
            continue;
        // CREATEMENU matters: without it every popup menu fails with ERROR_ACCESS_DENIED
        HDESK desk = OpenDesktopW(argv[i + 1], 0, FALSE,
                                  DESKTOP_CREATEWINDOW | DESKTOP_CREATEMENU | DESKTOP_READOBJECTS | DESKTOP_WRITEOBJECTS
                                      | DESKTOP_ENUMERATE);
        if (desk)
            SetThreadDesktop(desk);
        HDESK now = GetThreadDesktop(GetCurrentThreadId());
        wchar_t name[128] = { 0 };
        DWORD needed = 0;
        GetUserObjectInformationW(now, UOI_NAME, name, sizeof(name), &needed);
        if (!desk || wcscmp(name, argv[i + 1]) != 0)
            ExitProcess(4);            // never fall back to the user's desktop
        break;
    }
    LocalFree(argv);
}

AppInit Init(HINSTANCE inst, Options* opt) {
    g_inst = inst;
    Options o;
    int argc = 0;
    LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    for (int i = 1; i < argc; i++) {
        std::wstring arg = argv[i];
        auto next = [&](const wchar_t* what) -> std::wstring {
            if (i + 1 >= argc) {
                MessageBoxW(NULL, what, L"Yukikaze", MB_ICONERROR | MB_OK);
                ExitProcess(AppInitBadArgs);
            }
            return argv[++i];
        };
        if (arg == L"--accessory") o.accessory = next(L"--accessory needs a name");
        else if (arg == L"--lang") o.lang = next(L"--lang needs ja/zh/en");
        else if (arg == L"--scale") {
            if (!parse_scale(next(L"--scale needs a ratio like 5/4").c_str(), o.scale)) {
                MessageBoxW(NULL, L"--scale needs a ratio like 5/4 or 1.25", L"Yukikaze", MB_ICONERROR | MB_OK);
                return AppInitBadArgs;
            }
        }
        else if (arg == L"--settings-dir") o.settings_dir = next(L"--settings-dir needs a folder");
        else if (arg == L"--time") {
            if (!parse_time(next(L"--time needs YYYY-MM-DDThh:mm:ss").c_str(), o.time_value)) {
                MessageBoxW(NULL, L"--time needs YYYY-MM-DDThh:mm:ss", L"Yukikaze", MB_ICONERROR | MB_OK);
                return AppInitBadArgs;
            }
            o.fixed_time = true;
        }
        else if (arg == L"--frame") o.fixed_frame = _wtoi(next(L"--frame needs a number").c_str());
        else if (arg == L"--pos") {
            std::wstring v = next(L"--pos needs x,y");
            wchar_t* end = NULL;
            o.pos_x = wcstol(v.c_str(), &end, 10);
            o.pos_y = (end && *end == L',') ? wcstol(end + 1, NULL, 10) : o.pos_x;
        }
        else if (arg == L"--show") o.show = next(L"--show needs a state name");
        else if (arg == L"--quit-after") o.quit_after_ms = _wtoi(next(L"--quit-after needs milliseconds").c_str());
        else if (arg == L"--log") o.log = true;
        else if (arg == L"--desktop") o.desktop = next(L"--desktop needs a name");
        else if (arg == L"--tray") o.tray = true;
        else if (arg == L"--dump") o.dump = next(L"--dump needs a file name");
        else if (arg == L"--help" || arg == L"-h" || arg == L"/?") {
            MessageBoxW(NULL, L"--accessory NAME [--lang ja|zh|en] [--scale N/D] [--time ...] ...\n"
                               L"accessories: launcher analog0..3 digital0..3 calendar1/2 calculator1/2 photostand1/2 mascot mailcheck",
                        L"Yukikaze", MB_ICONINFORMATION | MB_OK);
            LocalFree(argv);
            ExitProcess(0);
        }
        else if (arg.size() > 2 && arg[0] == L'-') {
            std::wstring msg = L"unknown option: " + arg;
            MessageBoxW(NULL, msg.c_str(), L"Yukikaze", MB_ICONERROR | MB_OK);
            LocalFree(argv);
            return AppInitBadArgs;
        }
        else o.accessory = arg;             // bare positional: Yukikaze.exe analog0
    }
    LocalFree(argv);
    if (o.accessory.empty())
        o.accessory = L"launcher";
    *opt = o;
    g_opt = o;

    // one instance per accessory; a second launch just raises the running one
    std::wstring mutex_name = L"Local\\Yukikaze.Desktop." + o.accessory;
    g_mutex = CreateMutexW(NULL, TRUE, mutex_name.c_str());
    if (g_mutex && GetLastError() == ERROR_ALREADY_EXISTS) {
        HWND existing = FindWindowW(class_for(o.accessory).c_str(), NULL);
        if (existing) {
            ShowWindow(existing, SW_RESTORE);
            SetForegroundWindow(existing);
        }
        CloseHandle(g_mutex);
        g_mutex = NULL;
        return AppInitAlreadyRunning;
    }

    INITCOMMONCONTROLSEX icc;
    icc.dwSize = sizeof(icc);
    icc.dwICC = ICC_UPDOWN_CLASS | ICC_STANDARD_CLASSES | ICC_BAR_CLASSES;
    InitCommonControlsEx(&icc);

    settings::Init(exe_dir(), o.settings_dir);
    app::Log(L"settings dir: %s", settings::dir().c_str());
    std::wstring lang = o.lang.empty() ? settings::GetStr(L"general", L"lang", L"") : o.lang;
    i18n::SetCurrent(i18n::Detect(lang));

    if (o.scale.num > 0)
        g_scale = o.scale;
    else
        g_scale = ScaleFromDpi(DpiForWindow(NULL));

    if (o.log) {
        std::wstring log_path = settings::dir() + L"\\log-" + o.accessory + L".txt";
        g_log = _wfopen(log_path.c_str(), L"w,ccs=UTF-8");   // Japanese text must survive the ANSI code page
    }
    return AppInitOk;
}

HINSTANCE inst() { return g_inst; }
const Options& opt() { return g_opt; }

const Scale& scale() { return g_scale; }
void set_scale(const Scale& s) { if (s.num > 0 && s.den > 0) g_scale = s; }
Scale ScaleFromDpi(UINT dpi) {
    Scale s = { dpi > 0 ? static_cast<int>(dpi) : 96, 96 };
    int g = gcd(s.num, s.den);
    s.num /= g;
    s.den /= g;
    return s;
}
int S(int v) { return MulDiv(v, g_scale.num, g_scale.den); }
POINT ToLogical(POINT p) {
    POINT r = { static_cast<int>(static_cast<int64_t>(p.x) * g_scale.den / g_scale.num),
                static_cast<int>(static_cast<int64_t>(p.y) * g_scale.den / g_scale.num) };
    return r;
}

SYSTEMTIME now() {
    if (g_opt.fixed_time)
        return g_opt.time_value;
    SYSTEMTIME st;
    GetLocalTime(&st);
    return st;
}

uint64_t millis() {
    return compat::TickCount64();
}

bool clock_fixed() { return g_opt.fixed_time; }

void AddSeconds(SYSTEMTIME* t, int seconds) {
    FILETIME ft;
    SystemTimeToFileTime(t, &ft);
    ULARGE_INTEGER value;
    value.LowPart = ft.dwLowDateTime;
    value.HighPart = ft.dwHighDateTime;
    value.QuadPart = static_cast<ULONGLONG>(static_cast<LONGLONG>(value.QuadPart) + seconds * 10000000LL);
    ft.dwLowDateTime = value.LowPart;
    ft.dwHighDateTime = value.HighPart;
    FileTimeToSystemTime(&ft, t);
}

std::wstring exe_dir() {
    wchar_t path[MAX_PATH * 2];
    DWORD n = GetModuleFileNameW(NULL, path, MAX_PATH * 2);
    if (n == 0 || n >= MAX_PATH * 2)
        return L".";
    return dir_of(std::wstring(path, n));
}

void Log(const wchar_t* fmt, ...) {
    if (!g_log)
        return;
    SYSTEMTIME st;
    GetLocalTime(&st);
    fwprintf(g_log, L"%02d:%02d:%02d.%03d ", st.wHour, st.wMinute, st.wSecond, st.wMilliseconds);
    va_list ap;
    va_start(ap, fmt);
    vfwprintf(g_log, fmt, ap);
    va_end(ap);
    fputwc(L'\n', g_log);
    fflush(g_log);
}

int MsgBox(HWND owner, i18n::StrId text, i18n::StrId caption, UINT type) {
    return MessageDlg(owner, i18n::Tr(text), i18n::Tr(caption), type);
}

}  // namespace app
