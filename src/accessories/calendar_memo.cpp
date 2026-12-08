#include "calendar_memo.h"
#include <stdio.h>

namespace calendar_memo {

namespace {

const size_t npos = std::wstring::npos;

std::string Utf8(const std::wstring& s) {
    std::string out;
    if (s.empty())
        return out;
    const int n = WideCharToMultiByte(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), NULL, 0, NULL, NULL);
    out.resize(n > 0 ? static_cast<size_t>(n) : 0);
    if (n > 0)
        WideCharToMultiByte(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), &out[0], n, NULL, NULL);
    return out;
}

bool FromUtf8(const std::string& s, std::wstring* out) {
    out->clear();
    if (s.empty())
        return true;
    const int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s.data(), static_cast<int>(s.size()), NULL, 0);
    if (n <= 0)
        return false;
    out->assign(static_cast<size_t>(n), L'\0');
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s.data(), static_cast<int>(s.size()), &(*out)[0], n);
    return true;
}

bool Digits(const char* s, int* value) {
    if (!*s)
        return false;
    int v = 0;
    for (; *s; s++) {
        if (*s < '0' || *s > '9')
            return false;
        v = v * 10 + (*s - '0');
    }
    *value = v;
    return true;
}

bool Digits(const wchar_t* s, int* value) {
    if (!*s)
        return false;
    int v = 0;
    for (; *s; s++) {
        if (*s < L'0' || *s > L'9')
            return false;
        v = v * 10 + static_cast<int>(*s - L'0');
    }
    *value = v;
    return true;
}

std::wstring MonthPath(const std::wstring& dir, int year, int month) {
    wchar_t name[32];
    swprintf(name, L"\\%04d%02d.txt", year, month);
    return dir + L"\\memo" + name;
}

bool ReadBytes(const std::wstring& path, std::string* out, bool* exists) {
    out->clear();
    *exists = true;
    // The other calendar may have the month's file open, or be replacing it, for a moment: that is not
    // a file that cannot be read.  (Sharing the file for deletion lets its replacement go through.)
    HANDLE h = INVALID_HANDLE_VALUE;
    for (int attempt = 0; ; attempt++) {
        h = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                        OPEN_EXISTING, 0, NULL);
        if (h != INVALID_HANDLE_VALUE)
            break;
        const DWORD error = GetLastError();
        if ((error != ERROR_SHARING_VIOLATION && error != ERROR_LOCK_VIOLATION) || attempt >= 10) {
            *exists = error != ERROR_FILE_NOT_FOUND && error != ERROR_PATH_NOT_FOUND;
            return !*exists;
        }
        Sleep(20);
    }
    char chunk[4096];
    DWORD got = 0;
    bool ok = true;
    for (;;) {
        if (!ReadFile(h, chunk, sizeof(chunk), &got, NULL)) {
            ok = false;
            break;
        }
        if (!got)
            break;
        out->append(chunk, got);
    }
    CloseHandle(h);
    return ok;
}

// The month's memos; `exists` tells whether its file does.  -> false when it cannot be read or understood.
bool ReadMonth(const std::wstring& dir, int year, int month, std::wstring days[kDays], bool* exists) {
    for (int d = 0; d < kDays; d++)
        days[d].clear();
    std::string bytes;
    if (!ReadBytes(MonthPath(dir, year, month), &bytes, exists))
        return false;
    return !*exists || Parse(bytes, days);
}

bool AnyMemo(const std::wstring days[kDays]) {
    for (int d = 1; d < kDays; d++)
        if (!days[d].empty())
            return true;
    return false;
}

bool WriteMonth(const std::wstring& dir, int year, int month, const std::wstring days[kDays]) {
    const std::wstring path = MonthPath(dir, year, month);
    if (!AnyMemo(days))
        return DeleteFileW(path.c_str()) || GetLastError() == ERROR_FILE_NOT_FOUND;
    const std::string bytes = Serialize(year, month, days);
    const std::wstring part = path + L".part";
    HANDLE h = CreateFileW(part.c_str(), GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE)
        return false;
    DWORD wrote = 0;
    const bool ok = WriteFile(h, bytes.data(), static_cast<DWORD>(bytes.size()), &wrote, NULL) && wrote == bytes.size();
    const bool flushed = ok && FlushFileBuffers(h);
    CloseHandle(h);
    // the temporary copy replaces the file in one step: a reader never sees half a memo file
    return flushed && MoveFileExW(part.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
}

}  // namespace

std::string LegacyFileName(int year, int month) {
    char name[32];
    snprintf(name, sizeof(name), "%d%.2d.dat", year, month);
    return name;
}

std::string Serialize(int year, int month, const std::wstring days[kDays]) {
    char head[64];
    snprintf(head, sizeof(head), "# Yukikaze calendar memo %d-%02d\n", year, month);
    std::string out = head;
    for (int d = 1; d < kDays; d++) {
        if (days[d].empty())
            continue;
        char marker[16];
        snprintf(marker, sizeof(marker), ":%d\n", d);
        out += marker;
        size_t start = 0;
        for (;;) {
            const size_t end = days[d].find(L'\n', start);
            std::wstring line = days[d].substr(start, end == npos ? npos : end - start);
            // A CR in front of the LF is half of the line break; Parse puts the whole break back when
            // it joins the lines (a CR that is content keeps its place in front of it).
            if (end != npos && !line.empty() && line[line.size() - 1] == L'\r')
                line.erase(line.size() - 1);
            out += '\t';
            out += Utf8(line);
            out += '\n';
            if (end == npos)
                break;
            start = end + 1;
        }
    }
    return out;
}

bool Parse(const std::string& bytes, std::wstring days[kDays]) {
    bool seen[kDays];
    for (int d = 0; d < kDays; d++) {
        days[d].clear();
        seen[d] = false;
    }
    // These files are written with LF.  One that an editor turned into CRLF throughout is read as the
    // same file: there the CR belongs to every line break and to no line of a memo.
    bool crlf = bytes.find('\n') != std::string::npos;
    for (size_t i = 0; i < bytes.size() && crlf; i++)
        if (bytes[i] == '\n')
            crlf = i > 0 && bytes[i - 1] == '\r';
    std::string flat;
    flat.reserve(bytes.size());
    for (size_t i = 0; i < bytes.size(); i++) {
        if (crlf && bytes[i] == '\r' && i + 1 < bytes.size() && bytes[i + 1] == '\n')
            continue;
        flat += bytes[i];
    }
    int current = 0;                                   // the memo being read; 0 = none
    bool first_line = true;
    size_t pos = 0;
    while (pos < flat.size()) {
        const size_t eol = flat.find('\n', pos);
        const std::string line = flat.substr(pos, (eol == npos ? flat.size() : eol) - pos);
        pos = eol == npos ? flat.size() : eol + 1;
        if (line.empty() || line == "\r" || line[0] == '#')
            continue;                                  // between memos: a blank or title line
        if (line[0] == ':') {
            int d = 0;
            if (!Digits(line.c_str() + 1, &d) || d < 1 || d >= kDays || seen[d])
                return false;
            current = d;
            seen[d] = true;
            first_line = true;
            continue;
        }
        if (line[0] != '\t' || !current)
            return false;
        std::wstring text;
        if (!FromUtf8(line.substr(1), &text))
            return false;
        if (!first_line)
            days[current] += L"\r\n";
        first_line = false;
        days[current] += text;
    }
    return true;
}

bool ParseLegacy(const unsigned char* data, size_t size, std::wstring days[kDays]) {
    for (int d = 0; d < kDays; d++)
        days[d].clear();
    if (size != kLegacyTotal)
        return false;
    for (int d = 1; d <= kLegacyDays; d++) {
        const unsigned char* record = data + kLegacyRecord * (d - 1);
        size_t n = 0;
        while (n < kLegacyLimit && record[n])
            n++;                                      // the edit never put more than the limit into a record
        if (!n)
            continue;
        wchar_t text[kLegacyLimit * 2 + 1];
        const int w = MultiByteToWideChar(932, 0, reinterpret_cast<const char*>(record), static_cast<int>(n), text,
                                          sizeof(text) / sizeof(text[0]));
        if (w > 0)
            days[d].assign(text, static_cast<size_t>(w));
    }
    return true;
}

bool Read(const std::wstring& dir, int year, int month, int day, std::wstring* text) {
    if (month < 1 || month > 12 || day < 1 || day >= kDays)
        return false;
    std::wstring days[kDays];
    bool exists = false;
    if (!ReadMonth(dir, year, month, days, &exists))
        return false;
    *text = days[day];
    return true;
}

bool Write(const std::wstring& dir, int year, int month, int day, const std::wstring& text) {
    if (month < 1 || month > 12 || day < 1 || day >= kDays)
        return false;
    std::wstring days[kDays];
    bool exists = false;
    if (!ReadMonth(dir, year, month, days, &exists))
        return false;                                 // never write over a file that was not understood
    days[day] = text;
    if (!exists && text.empty())
        return true;                                  // nothing there, nothing to remove
    if (!AnyMemo(days))
        return DeleteFileW(MonthPath(dir, year, month).c_str()) || GetLastError() == ERROR_FILE_NOT_FOUND;
    CreateDirectoryW((dir + L"\\memo").c_str(), NULL);
    return WriteMonth(dir, year, month, days);
}

int ImportLegacyFolder(const std::wstring& from, const std::wstring& dir) {
    WIN32_FIND_DATAW found;
    const HANDLE search = FindFirstFileW((from + L"\\*.dat").c_str(), &found);
    if (search == INVALID_HANDLE_VALUE)
        return -1;
    int imported = 0;
    do {
        const std::wstring name = found.cFileName;
        if (name.size() != 10 || name.compare(6, 4, L".dat") != 0)
            continue;
        int year = 0, month = 0;
        const wchar_t year_digits[5] = { name[0], name[1], name[2], name[3], 0 };
        const wchar_t month_digits[3] = { name[4], name[5], 0 };
        if (!Digits(year_digits, &year) || !Digits(month_digits, &month) || month < 1 || month > 12)
            continue;                                 // not a <yyyy><mm>.dat: some other program's file
        std::string bytes;
        bool exists = false;
        if (!ReadBytes(from + L"\\" + name, &bytes, &exists) || !exists)
            continue;
        std::wstring legacy[kDays], days[kDays];
        if (!ParseLegacy(reinterpret_cast<const unsigned char*>(bytes.data()), bytes.size(), legacy))
            continue;
        if (!ReadMonth(dir, year, month, days, &exists))
            continue;                                 // that month is not understood here: leave it alone
        bool changed = false;
        for (int d = 1; d < kDays; d++) {
            if (!legacy[d].empty() && days[d].empty()) {
                days[d] = legacy[d];
                changed = true;
                imported++;
            }
        }
        if (changed) {
            CreateDirectoryW((dir + L"\\memo").c_str(), NULL);
            if (!WriteMonth(dir, year, month, days))
                return -1;
        }
    } while (FindNextFileW(search, &found));
    FindClose(search);
    return imported;
}

}  // namespace calendar_memo
