// Toolchain feasibility probe: does the local MinGW GCC 4.9.2 (32-bit, tdm-1) + windres 2.24 compile and
// link every API family that Plan B needs?  Not a product file.
// Build+run: tools/build.py --probe   (MinGW must be on PATH through its 8.3 short path).
// Expected output: lines "OK ..." / "FAIL ..." and a final "probe result: 0 failure(s)".
//
// Verified on 2026-12-09 against Windows 10.0.28000 (125 % DPI, UI languages zh-CN/en-US):
//   * 3-language STRINGTABLEs via LANGUAGE + #pragma code_page(65001) + L"\x...." escapes round-trip
//   * BITMAP / ICON / custom "WAVE" type / manifest (PerMonitorV2 -> GetDpiForWindow = 120) all load
//   * SSPI: AcquireCredentialsHandle(SChannel) + first InitializeSecurityContextW -> SEC_I_CONTINUE_NEEDED
//     ONLY when pfContextAttr is non-NULL (NULL = access violation inside sspicli on this build)
#define WIN32_LEAN_AND_MEAN
#define WINVER 0x0A00
#define _WIN32_WINNT 0x0A00
#define _WIN32_IE 0x0700
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <windowsx.h>
#include <objbase.h>          // REFIID for shellapi.h
#include <commctrl.h>
#include <commdlg.h>
#include <shellapi.h>
#include <shlobj.h>
#include <mmsystem.h>
#include <uxtheme.h>
#include <winsock2.h>
#include <ws2tcpip.h>
#include <wincrypt.h>
#include <security.h>
#include <schannel.h>
#include <sspi.h>
#include <stdio.h>

// ---- not shipped by this MinGW: declare what we use ----
extern "C" {
WINGDIAPI BOOL WINAPI AlphaBlend(HDC, int, int, int, int, HDC, int, int, int, int, BLENDFUNCTION);
WINGDIAPI BOOL WINAPI TransparentBlt(HDC, int, int, int, int, HDC, int, int, int, int, UINT);
WINSOCK_API_LINKAGE int WSAAPI GetAddrInfoW(const wchar_t*, const wchar_t*, const struct addrinfo*, struct addrinfo**);
WINSOCK_API_LINKAGE void WSAAPI FreeAddrInfoW(struct addrinfo*);
}
typedef struct _CREDENTIALW { DWORD Flags; DWORD Type; LPWSTR TargetName; LPWSTR Comment; FILETIME LastWritten;
    DWORD CredentialBlobSize; LPBYTE CredentialBlob; DWORD Persist; DWORD AttributeCount; void* Attributes;
    LPWSTR TargetAlias; LPWSTR UserName; } CREDENTIALW, *PCREDENTIALW;
extern "C" {
WINADVAPI BOOL WINAPI CredWriteW(PCREDENTIALW Credential, DWORD Flags);
WINADVAPI BOOL WINAPI CredReadW(LPCWSTR TargetName, DWORD Type, DWORD Flags, PCREDENTIALW* Credential);
WINADVAPI VOID WINAPI CredFree(PCREDENTIALW Credential);
}
#ifndef CRYPTPROTECT_UI_FORBIDDEN
#define CRYPTPROTECT_UI_FORBIDDEN 0x1
#endif
#ifndef ISC_REQ_RENEGOTIATION
#define ISC_REQ_RENEGOTIATION 0x80
#endif
typedef wchar_t* PZZWSTR;
#define MUI_LANGUAGE_NAME 0x4
#define LANG_ZH_CN MAKELANGID(LANG_CHINESE, SUBLANG_CHINESE_SIMPLIFIED)

// ---- dynamically resolved (not in the 2014 import libs / headers) ----
typedef HANDLE (WINAPI *PFN_SetThreadDpiAwarenessContext)(HANDLE);
typedef UINT   (WINAPI *PFN_GetDpiForWindow)(HWND);
typedef int    (WINAPI *PFN_GetSystemMetricsForDpi)(int, UINT);
typedef BOOL   (WINAPI *PFN_AdjustWindowRectExForDpi)(LPRECT, DWORD, BOOL, DWORD, UINT);
typedef HRESULT(WINAPI *PFN_GetDpiForMonitor)(HMONITOR, int, UINT*, UINT*);
typedef BOOL   (WINAPI *PFN_GetUserPreferredUILanguages)(ULONG, ULONG*, PZZWSTR, ULONG*);
typedef LANGID (WINAPI *PFN_SetThreadUILanguage)(LANGID);

static int fails = 0;
#define CHECK(expr) do { if (!(expr)) { printf("FAIL %s (err=%lu)\n", #expr, GetLastError()); fails++; } else printf("OK   %s\n", #expr); } while (0)

static LRESULT CALLBACK WndProc(HWND h, UINT m, WPARAM w, LPARAM l) {
    if (m == WM_PRINTCLIENT) {    // lets the screenshot harness render us on a hidden desktop
        RECT rc; GetClientRect(h, &rc);
        HDC dc = (HDC)w;
        HBRUSH b = CreateSolidBrush(RGB(255, 0, 255));
        FillRect(dc, &rc, b); DeleteObject(b);
        SetBkMode(dc, TRANSPARENT); SetTextColor(dc, RGB(0, 255, 0));
        TextOutW(dc, 8, 8, L"\x65E5\x672C\x8A9E \x4E2D\x6587 English", 15);
        return 0;
    }
    if (m == WM_NCHITTEST) return HTCAPTION;
    return DefWindowProcW(h, m, w, l);
}

int main(void) {
    setvbuf(stdout, NULL, _IONBF, 0);
    HINSTANCE inst = GetModuleHandleW(NULL);
    printf("sizeof(void*)=%d WINVER=0x%04x\n", (int)sizeof(void*), WINVER);

    // ---- resource lookups (strings in 3 languages, bitmap, icon, wave) ----
    wchar_t buf[128];
    CHECK(LoadStringW(inst, 1, buf, 128) > 0);               // ja block (ids 1,2,16)
    CHECK(LoadStringW(inst, 0x301, buf, 128) > 0);           // zh block
    CHECK(LoadStringW(inst, 0x601, buf, 128) > 0);           // en block
    HRSRC r = FindResourceExW(inst, RT_STRING, MAKEINTRESOURCEW(1 + 0x300 / 16), LANG_ZH_CN);
    CHECK(r != NULL);
    HBITMAP bmp = (HBITMAP)LoadImageW(inst, MAKEINTRESOURCEW(101), IMAGE_BITMAP, 0, 0, LR_CREATEDIBSECTION);
    CHECK(bmp != NULL);
    HICON ico = (HICON)LoadImageW(inst, MAKEINTRESOURCEW(1), IMAGE_ICON, 16, 16, 0);
    CHECK(ico != NULL);
    CHECK(FindResourceW(inst, MAKEINTRESOURCEW(1), L"WAVE") != NULL);   // (hModule, lpName, lpType)
    CHECK(PlaySoundW(MAKEINTRESOURCEW(1), inst, SND_RESOURCE | SND_SYNC | SND_NODEFAULT));

    // ---- common controls + window ----
    INITCOMMONCONTROLSEX icc;
    icc.dwSize = sizeof(icc); icc.dwICC = ICC_UPDOWN_CLASS | ICC_BAR_CLASSES;
    CHECK(InitCommonControlsEx(&icc));

    WNDCLASSEXW wc;
    memset(&wc, 0, sizeof(wc)); wc.cbSize = sizeof(wc);
    wc.lpfnWndProc = WndProc; wc.hInstance = inst; wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW);
    wc.hIcon = ico; wc.hIconSm = ico; wc.lpszClassName = L"Probe"; wc.hbrBackground = NULL;
    CHECK(RegisterClassExW(&wc) != 0);

    HWND w = CreateWindowExW(WS_EX_TOOLWINDOW, L"Probe", L"probe", WS_POPUP | WS_MINIMIZE, 40, 40, 200, 100, NULL, NULL, inst, NULL);
    CHECK(w != NULL);
    HWND up = CreateWindowExW(0, UPDOWN_CLASSW, NULL, WS_CHILD | UDS_ALIGNRIGHT | UDS_SETBUDDYINT | UDS_ARROWKEYS, 0, 0, 12, 20, w, (HMENU)100, inst, NULL);
    CHECK(up != NULL);
    SendMessageW(up, UDM_SETRANGE32, 0, 59);
    HWND tip = CreateWindowExW(0, TOOLTIPS_CLASSW, NULL, WS_POPUP | TTS_ALWAYSTIP, 0, 0, 0, 0, w, NULL, inst, NULL);
    CHECK(tip != NULL);
    TOOLINFOW ti;
    memset(&ti, 0, sizeof(ti));
    ti.cbSize = sizeof(ti); ti.uFlags = TTF_SUBCLASS | TTF_IDISHWND; ti.hwnd = w; ti.uId = (UINT_PTR)w;
    CHECK((BOOL)SendMessageW(tip, TTM_ADDTOOLW, 0, (LPARAM)&ti));
    CHECK(SetWindowRgn(w, CreateRectRgn(10, 10, 190, 90), TRUE));
    HDC screen = GetDC(w), mem = CreateCompatibleDC(screen);
    BITMAPINFO bi;
    memset(&bi, 0, sizeof(bi));
    bi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER); bi.bmiHeader.biWidth = 8; bi.bmiHeader.biHeight = -8;
    bi.bmiHeader.biPlanes = 1; bi.bmiHeader.biBitCount = 32; bi.bmiHeader.biCompression = BI_RGB;
    void* bits; HBITMAP dib = CreateDIBSection(mem, &bi, DIB_RGB_COLORS, &bits, NULL, 0);
    CHECK(dib != NULL);
    HGDIOBJ old = SelectObject(mem, dib);
    CHECK(SetStretchBltMode(screen, HALFTONE) != 0);
    BLENDFUNCTION bf = { AC_SRC_OVER, 0, 255, AC_SRC_ALPHA };
    CHECK(AlphaBlend(screen, 0, 0, 80, 80, mem, 0, 0, 8, 8, bf));
    CHECK(TransparentBlt(screen, 0, 0, 8, 8, mem, 0, 0, 8, 8, RGB(255, 0, 255)));
    POINT poly[3] = { {50,50}, {60,10}, {55,50} };
    CHECK(Polygon(screen, poly, 3));
    SelectObject(mem, old); DeleteDC(mem); ReleaseDC(w, screen); DeleteObject(dib);

    // ---- WM_PRINTCLIENT into a DIB (how the screenshot harness captures hidden-desktop windows) ----
    {
        HDC cdc = CreateCompatibleDC(NULL);
        BITMAPINFO bi2 = bi; bi2.bmiHeader.biWidth = 200; bi2.bmiHeader.biHeight = 200; bi2.bmiHeader.biBitCount = 24;
        void* b2; HBITMAP shot = CreateDIBSection(cdc, &bi2, DIB_RGB_COLORS, &b2, NULL, 0);
        HGDIOBJ o2 = SelectObject(cdc, shot);
        memset(b2, 0, 200 * 200 * 3);
        // a never-shown window has an empty client rect: only PrintWindow itself is probed here
        printf("info PrintWindow(never-shown window) -> %d\n", PrintWindow(w, cdc, PW_CLIENTONLY));
        SelectObject(cdc, o2); DeleteObject(shot); DeleteDC(cdc);
    }

    // ---- DPI (dynamic) ----
    HMODULE user = GetModuleHandleW(L"user32");
    PFN_GetDpiForWindow pGetDpi = (PFN_GetDpiForWindow)GetProcAddress(user, "GetDpiForWindow");
    PFN_SetThreadDpiAwarenessContext pSetCtx = (PFN_SetThreadDpiAwarenessContext)GetProcAddress(user, "SetThreadDpiAwarenessContext");
    PFN_GetSystemMetricsForDpi pMetrics = (PFN_GetSystemMetricsForDpi)GetProcAddress(user, "GetSystemMetricsForDpi");
    PFN_AdjustWindowRectExForDpi pAdj = (PFN_AdjustWindowRectExForDpi)GetProcAddress(user, "AdjustWindowRectExForDpi");
    CHECK(pGetDpi && pSetCtx && pMetrics && pAdj);
    printf("     window dpi=%u primary-dpi=%d\n", pGetDpi ? pGetDpi(w) : 0, GetDeviceCaps(GetDC(NULL), LOGPIXELSX));
    HMODULE shcore = LoadLibraryW(L"shcore.dll");
    PFN_GetDpiForMonitor pMon = shcore ? (PFN_GetDpiForMonitor)GetProcAddress(shcore, "GetDpiForMonitor") : NULL;
    CHECK(pMon != NULL);
    UINT dx = 0, dy = 0;
    if (pMon) CHECK(pMon(MonitorFromWindow(w, MONITOR_DEFAULTTONEAREST), 0, &dx, &dy) == S_OK);

    // ---- UI language ----
    PFN_GetUserPreferredUILanguages pPref = (PFN_GetUserPreferredUILanguages)GetProcAddress(GetModuleHandleW(L"kernel32"), "GetUserPreferredUILanguages");
    CHECK(pPref != NULL);
    ULONG num = 0, size = 0;
    CHECK(pPref(MUI_LANGUAGE_NAME, &num, NULL, &size) || GetLastError() == ERROR_INSUFFICIENT_BUFFER);
    wchar_t langs[64];
    memset(langs, 0, sizeof(langs));
    CHECK(pPref(MUI_LANGUAGE_NAME, &num, langs, &size) && num >= 1);
    printf("     preferred UI languages (%lu): %ls\n", num, langs);
    PFN_SetThreadUILanguage pSetUi = (PFN_SetThreadUILanguage)GetProcAddress(GetModuleHandleW(L"kernel32"), "SetThreadUILanguage");
    CHECK(pSetUi != NULL);

    // ---- tray / shell (icon is always removed again so no ghost is left behind) ----
    NOTIFYICONDATAW nid;
    memset(&nid, 0, sizeof(nid));
    nid.cbSize = sizeof(nid); nid.hWnd = w; nid.uID = 1; nid.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP;
    nid.uCallbackMessage = WM_APP + 100; nid.hIcon = ico; wcscpy(nid.szTip, L"probe");
    printf("info NIM_ADD on this desktop -> %d\n", Shell_NotifyIconW(NIM_ADD, &nid));
    CHECK(Shell_NotifyIconW(NIM_DELETE, &nid));
    CHECK(SHGetFolderPathW(NULL, CSIDL_APPDATA, NULL, 0, buf) == S_OK);
    CHECK(SetWindowTheme(w, L" ", L" ") == S_OK);

    // ---- persistence: INI + DPAPI ----
    wchar_t ini[MAX_PATH]; GetTempPathW(MAX_PATH, ini); wcscat(ini, L"yukikaze_probe.ini");
    CHECK(WritePrivateProfileStringW(L"sec", L"key", L"\x503C\x65E5", ini));
    CHECK(GetPrivateProfileStringW(L"sec", L"key", L"", buf, 128, ini) == 2 && buf[0] == 0x503C);   // U+503C U+65E5
    DATA_BLOB in = { 5, (BYTE*)"hello" }, out = { 0 };
    CHECK(CryptProtectData(&in, L"probe", NULL, NULL, NULL, CRYPTPROTECT_UI_FORBIDDEN, &out) && out.cbData > 0);
    DATA_BLOB back = { 0 };
    CHECK(CryptUnprotectData(&out, NULL, NULL, NULL, NULL, CRYPTPROTECT_UI_FORBIDDEN, &back) && back.cbData == 5 && !memcmp(back.pbData, "hello", 5));
    LocalFree(out.pbData); LocalFree(back.pbData);
    DeleteFileW(ini);

    // ---- TLS building blocks: sockets + SSPI/SChannel handshake machinery + cert policy ----
    WSADATA wsa; CHECK(WSAStartup(MAKEWORD(2, 2), &wsa) == 0);
    struct addrinfo* ai = NULL;
    CHECK(GetAddrInfoW(L"127.0.0.1", L"9", NULL, &ai) == 0 && ai != NULL);
    SOCKET s = socket(ai->ai_family, SOCK_STREAM, IPPROTO_TCP);
    CHECK(s != INVALID_SOCKET);
    DWORD timeout = 5000;
    CHECK(setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char*)&timeout, sizeof(timeout)) == 0);
    closesocket(s);
    FreeAddrInfoW(ai);
    CredHandle cred; CtxtHandle ctx; TimeStamp exp;
    SCHANNEL_CRED sc;
    memset(&sc, 0, sizeof(sc));
    sc.dwVersion = SCHANNEL_CRED_VERSION;
    CHECK(AcquireCredentialsHandleW(NULL, (SEC_WCHAR*)UNISP_NAME_W, SECPKG_CRED_OUTBOUND, NULL, &sc, NULL, NULL, &cred, &exp) == SEC_E_OK);
    SecBufferDesc outb;
    SecBuffer ob = { 0, SECBUFFER_TOKEN, NULL };
    outb.ulVersion = SECBUFFER_VERSION; outb.cBuffers = 1; outb.pBuffers = &ob;
    ULONG attrs = 0;   // pfContextAttr must not be NULL on this OS build
    SECURITY_STATUS ss0 = InitializeSecurityContextW(&cred, NULL, (SEC_WCHAR*)L"localhost",
        ISC_REQ_RENEGOTIATION | ISC_REQ_STREAM | ISC_REQ_ALLOCATE_MEMORY | ISC_REQ_MANUAL_CRED_VALIDATION,
        0, 0, NULL, 0, &ctx, &outb, &attrs, &exp);
    CHECK(ss0 == SEC_I_CONTINUE_NEEDED && ob.pvBuffer != NULL);
    // (SECPKG_ATTR_STREAM_SIZES only becomes queryable once the handshake is complete -> not probed here)
    CHECK(DeleteSecurityContext(&ctx) == SEC_E_OK);
    CHECK(FreeContextBuffer(ob.pvBuffer) == SEC_E_OK);
    CHECK(FreeCredentialsHandle(&cred) == SEC_E_OK);
    // certificate policy check needs a real chain (exercised in the TLS module's own test): link + store access only
    SSL_EXTRA_CERT_CHAIN_POLICY_PARA sp;
    memset(&sp, 0, sizeof(sp));
    sp.cbStruct = sizeof(sp); sp.pwszServerName = (wchar_t*)L"mail.example.com";   // LPWSTR (non-const) in this header
    (void)sp;
    HCERTSTORE root = CertOpenSystemStoreW(NULL, L"ROOT");
    CHECK(root != NULL);
    if (root) CHECK(CertCloseStore(root, 0));

    DestroyWindow(w);
    printf("probe result: %d failure(s)\n", fails);
    return fails ? 1 : 0;
}
