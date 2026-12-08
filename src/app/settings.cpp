#include "settings.h"

namespace settings {

namespace {
std::wstring g_dir;
bool g_ready = false;

bool file_exists(const std::wstring& path) {
    return GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES;
}

void ensure_unicode_ini(const std::wstring& path) {
    // WritePrivateProfileStringW keeps a file's Unicode-ness: make sure ours starts life as UTF-16 LE
    // with a BOM; a legacy ANSI INI (e.g. hand-written) is converted once.
    bool need_bom = true;
    if (file_exists(path)) {
        HANDLE h = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                               OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        if (h != INVALID_HANDLE_VALUE) {
            BYTE head[2] = { 0, 0 };
            DWORD got = 0;
            ReadFile(h, head, 2, &got, NULL);
            CloseHandle(h);
            if (got == 2 && head[0] == 0xFF && head[1] == 0xFE)
                need_bom = false;
            else
                need_bom = true;       // ANSI file: fall through to the rewrite below
            if (!need_bom)
                return;
            // convert: read whole file as the ANSI code page, write back as UTF-16
            std::string raw;
            HANDLE hr = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
            if (hr != INVALID_HANDLE_VALUE) {
                char chunk[4096];
                DWORD n = 0;
                while (ReadFile(hr, chunk, sizeof(chunk), &n, NULL) && n)
                    raw.append(chunk, n);
                CloseHandle(hr);
            }
            int wide_len = MultiByteToWideChar(CP_ACP, 0, raw.data(), static_cast<int>(raw.size()), NULL, 0);
            std::wstring wide(wide_len > 0 ? wide_len : 0, L'\0');
            if (wide_len > 0)
                MultiByteToWideChar(CP_ACP, 0, raw.data(), static_cast<int>(raw.size()), &wide[0], wide_len);
            HANDLE hw = CreateFileW(path.c_str(), GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                                    FILE_ATTRIBUTE_NORMAL, NULL);
            if (hw != INVALID_HANDLE_VALUE) {
                DWORD wrote = 0;
                WriteFile(hw, "\xFF\xFE", 2, &wrote, NULL);
                WriteFile(hw, wide.data(), static_cast<DWORD>(wide.size() * 2), &wrote, NULL);
                CloseHandle(hw);
            }
            return;
        }
    }
    HANDLE h = CreateFileW(path.c_str(), GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h != INVALID_HANDLE_VALUE) {
        DWORD wrote = 0;
        WriteFile(h, "\xFF\xFE", 2, &wrote, NULL);
        CloseHandle(h);
    }
}

}  // namespace

void Init(const std::wstring& exe_dir, const std::wstring& override_dir) {
    if (!override_dir.empty()) {
        g_dir = override_dir;
    } else if (file_exists(exe_dir + L"\\yukikaze.ini")) {
        g_dir = exe_dir;
    } else {
        wchar_t appdata[MAX_PATH] = L"";
        if (SUCCEEDED(SHGetFolderPathW(NULL, CSIDL_APPDATA | CSIDL_FLAG_CREATE, NULL, 0, appdata))) {
            g_dir = appdata;
            g_dir += L"\\YukikazeDesktop";
        } else {
            g_dir = exe_dir;
        }
    }
    CreateDirectoryW(g_dir.c_str(), NULL);
    g_ready = true;
    ensure_unicode_ini(path());
}

const std::wstring& dir() {
    return g_dir;
}

std::wstring path() {
    return g_dir + L"\\yukikaze.ini";
}

int GetInt(const wchar_t* section, const wchar_t* key, int def) {
    return GetPrivateProfileIntW(section, key, def, path().c_str());
}

std::wstring GetStr(const wchar_t* section, const wchar_t* key, const wchar_t* def) {
    wchar_t buf[1024];
    GetPrivateProfileStringW(section, key, def ? def : L"", buf, 1024, path().c_str());
    return std::wstring(buf);
}

void SetInt(const wchar_t* section, const wchar_t* key, int value) {
    wchar_t buf[32];
    _snwprintf(buf, 32, L"%d", value);
    buf[31] = 0;
    WritePrivateProfileStringW(section, key, buf, path().c_str());
}

void SetStr(const wchar_t* section, const wchar_t* key, const std::wstring& value) {
    WritePrivateProfileStringW(section, key, value.c_str(), path().c_str());
}

void DeleteKey(const wchar_t* section, const wchar_t* key) {
    WritePrivateProfileStringW(section, key, NULL, path().c_str());
}

}  // namespace settings
