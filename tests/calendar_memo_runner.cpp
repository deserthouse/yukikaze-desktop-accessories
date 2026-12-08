// calendar_memo: the memo file format round trip, the import of the original's memo files, and what
// the emulator recorded of the original's own file handling (the R / W lines of calendar_grids.txt).
// Exit code = number of failed checks.
//     calendar_memo_runner.exe tests/golden/calendar_grids.txt
#include "../src/accessories/calendar_memo.h"
#include <stdio.h>
#include <string>
#include <vector>

using namespace calendar_memo;

namespace {

int bad = 0;

void check(bool ok, const char* what) {
    if (!ok) {
        if (bad < 40)
            printf("FAIL %s\n", what);
        bad++;
    }
}

std::string Cp932(const std::wstring& s) {
    char out[2048];
    const int n = WideCharToMultiByte(932, 0, s.data(), static_cast<int>(s.size()), out, sizeof(out), NULL, NULL);
    return std::string(out, n > 0 ? static_cast<size_t>(n) : 0);
}

bool Same(const std::wstring a[kDays], const std::wstring b[kDays]) {
    for (int d = 0; d < kDays; d++)
        if (a[d] != b[d])
            return false;
    return true;
}

std::wstring W(const char* s) {
    return std::wstring(s, s + strlen(s));
}

void Format() {
    // every awkward shape a memo can have: empty lines first, last and in a row, tabs, a line that
    // looks like a marker, text beyond ASCII, a lone carriage return
    std::wstring days[kDays];
    days[1] = L"\r\nfirst line\r\n\r\n:last one\r\n";
    days[2] = W("\t tab\t\r\n:5\r\n--- day 3\r\n# not a title\r\n");
    days[15] = L"\u65E5\u672C\u8A9E\u306E\u30E1\u30E2\u3001\u7B80\u4F53\u5B57\u5907\u5FD8\u3001English too \u2014\r\nsecond line";
    days[16] = W("\r\r\n\r\n");                       // a carriage return that is content, then breaks
    days[31] = W("x\r");
    const std::string bytes = Serialize(2003, 2, days);
    std::wstring back[kDays];
    check(Parse(bytes, back), "Parse of what Serialize wrote");
    check(Same(days, back), "round trip keeps every memo exactly");
    check(bytes.find("# Yukikaze calendar memo 2003-02\n") == 0, "the file names its month");
    for (int d = 3; d < 15; d++)
        check(back[d].empty(), "a day without a memo stays empty");
    // every line of the file is a title, a marker, or a tab-prefixed memo line
    size_t pos = 0;
    bool shape = true;
    while (pos < bytes.size()) {
        const size_t eol = bytes.find('\n', pos);
        if (eol == std::string::npos || (bytes[pos] != '#' && bytes[pos] != ':' && bytes[pos] != '\t'))
            shape = false;
        pos = eol == std::string::npos ? bytes.size() : eol + 1;
    }
    check(shape, "every line is a title, a marker or a tab-prefixed memo line");

    // nothing typed: no records, and still a valid file
    std::wstring empty[kDays];
    const std::string bare = Serialize(2099, 12, empty);
    check(bare == "# Yukikaze calendar memo 2099-12\n", "a month without memos is just the title");
    check(Parse(bare, back) && Same(back, empty), "an empty month parses back empty");
    check(Parse("", back) && Same(back, empty), "an empty file is an empty month");
    // the same file with CRLF breaks throughout, as an editor that saves CRLF would make it (it puts a
    // CR in front of every LF, also where a line of a memo ends with one): the same memos
    std::string crlf;
    for (size_t i = 0; i < bytes.size(); i++) {
        if (bytes[i] == '\n')
            crlf += '\r';
        crlf += bytes[i];
    }
    check(Parse(crlf, back) && Same(days, back), "a CRLF copy of the file reads the same");
}

void Malformed() {
    std::wstring days[kDays];
    const char* const bad_files[] = {
        "\ta line before any marker\n",
        "some other text\n",
        ":5\n:5\n",                              // the same day twice
        ":32\n", ":0\n", ":x\n", ":5x\n", ":\n",
        ":5\nno tab here\n",
        ":5\n\tx\xFF\xFEy\n",                    // not UTF-8
    };
    for (size_t i = 0; i < sizeof(bad_files) / sizeof(bad_files[0]); i++)
        check(!Parse(bad_files[i], days), "a malformed file is refused");
    check(Parse(":5\n\r\n", days) && days[5].empty(), "a blank line between memos is nothing");
    check(Parse(":5\n\t\n", days) && days[5].empty(), "a memo that is one empty line");
    check(Parse(":5\n\t\n\t\n", days) && days[5] == L"\r\n", "a memo that is one line break");
}

void Legacy() {
    // a made-up <yyyy><mm>.dat exactly as the original laid it out: 31 records of 450 bytes, zeroed
    // before the whole buffer was ever written
    std::vector<unsigned char> file(kLegacyTotal, 0);
    const std::wstring ja_text = L"\u30E1\u30E2\r\n\u4E8C\u884C\u76EE desu.\r\n";
    const std::string a = Cp932(ja_text), b = "ascii memo", c(kLegacyRecord, 'x');
    memcpy(&file[0], a.c_str(), a.size());                     // day 1: the text, then its NUL
    file[a.size()] = 0;
    memcpy(&file[kLegacyRecord], b.c_str(), b.size() + 1);     // day 2
    memcpy(&file[30 * kLegacyRecord], c.c_str(), c.size());    // day 31: full, no terminator at all
    std::wstring days[kDays];
    check(ParseLegacy(file.data(), file.size(), days), "a file of exactly 13950 bytes is the original's");
    check(days[1] == ja_text, "day 1 is decoded from Shift-JIS, its line breaks kept");
    check(days[2] == L"ascii memo", "day 2");
    check(days[31] == std::wstring(440, L'x'), "day 31: a record without a terminator ends at the original's limit");
    check(days[15].empty(), "a record that was never written is empty");
    check(!ParseLegacy(file.data(), file.size() - 1, days), "any other size is not such a file");
    check(!ParseLegacy(NULL, 0, days), "nor is nothing");
    check(LegacyFileName(2003, 2) == "200302.dat" && LegacyFileName(2010, 12) == "201012.dat", "the original's file names");
}

// What the emulator saw the original do: the R / W lines.
void Recorded(const char* golden) {
    FILE* f = fopen(golden, "r");
    if (!f) {
        printf("cannot open %s\n", golden);
        bad++;
        return;
    }
    char line[256], name[64];
    int reads = 0, writes = 0;
    while (fgets(line, sizeof(line), f)) {
        int y, m, d, offset, limit, base, bytes;
        if (sscanf(line, "R %d %d %63s %d", &y, &m, name, &bytes) == 4) {
            check(LegacyFileName(y, m) == name, "R: the month's file is named as LegacyFileName says");
            check(bytes == kLegacyTotal, "R: the whole buffer is read back");
            reads++;
        } else if (sscanf(line, "W %d %d %d %d %d %d %d", &y, &m, &d, &offset, &limit, &base, &bytes) == 7) {
            check(offset == kLegacyRecord * (d - 1), "W: day d's text goes to record d");
            check(limit == kLegacyLimit && base == 1 && bytes == kLegacyTotal, "W: 440 characters, the whole buffer written");
            writes++;
        }
    }
    fclose(f);
    check(reads == 3 && writes == 9, "three months' reads and nine SAVE writes were recorded");
}

void Put(const std::wstring& path, const void* data, size_t size) {
    HANDLE h = CreateFileW(path.c_str(), GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL);
    DWORD wrote = 0;
    WriteFile(h, data, static_cast<DWORD>(size), &wrote, NULL);
    CloseHandle(h);
}

bool Exists(const std::wstring& path) {
    return GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES;
}

void Files() {
    wchar_t temp[MAX_PATH], root[MAX_PATH];
    GetTempPathW(MAX_PATH, temp);
    swprintf(root, L"%smemo_runner_%lu_%lu", temp, GetCurrentProcessId(), GetTickCount());
    CreateDirectoryW(root, NULL);
    const std::wstring dir = root, legacy = dir + L"\\old", memo_dir = dir + L"\\memo";
    CreateDirectoryW(legacy.c_str(), NULL);
    std::wstring text;

    // an empty month: nothing to read, nothing written
    check(Read(dir, 2026, 12, 5, &text) && text.empty(), "a month without a file has no memos");
    check(Write(dir, 2026, 12, 5, L""), "removing a memo that does not exist is fine");
    check(!Exists(memo_dir), "and makes no folder");

    // write, read back, change another day, remove
    check(Write(dir, 2026, 12, 5, L"first\r\nsecond"), "a memo is written");
    check(Read(dir, 2026, 12, 5, &text) && text == L"first\r\nsecond", "and read back");
    check(Write(dir, 2026, 12, 24, L"other day"), "a second memo");
    check(Read(dir, 2026, 12, 5, &text) && text == L"first\r\nsecond", "the first one survived the second write");
    check(Write(dir, 2026, 12, 5, L""), "the first memo is removed");
    check(Read(dir, 2026, 12, 5, &text) && text.empty(), "gone");
    check(Read(dir, 2026, 12, 24, &text) && text == L"other day", "the other one is still there");
    check(Write(dir, 2026, 12, 24, L""), "the last memo is removed");
    check(!Exists(memo_dir + L"\\202612.txt"), "a month without memos has no file");
    check(!Read(dir, 2026, 13, 5, &text) && !Read(dir, 2026, 12, 32, &text), "no such month or day");

    // a file that is not understood is never written over
    const char garbage[] = "not a memo file at all\n";
    Put(memo_dir + L"\\202612.txt", garbage, sizeof(garbage));
    check(!Read(dir, 2026, 12, 5, &text), "a file that is not understood is not read");
    check(!Write(dir, 2026, 12, 5, L"x"), "nor written over");
    DeleteFileW((memo_dir + L"\\202612.txt").c_str());

    // the original's files: two months, one of their memos already typed here
    std::vector<unsigned char> file(kLegacyTotal, 0);
    const std::string ja = Cp932(L"\u53E4\u3044\u30E1\u30E2\r\n\u4E8C\u884C\u76EE"), keep = "already here";
    memcpy(&file[2 * kLegacyRecord], ja.c_str(), ja.size() + 1);
    memcpy(&file[9 * kLegacyRecord], keep.c_str(), keep.size() + 1);
    Put(legacy + L"\\200302.dat", file.data(), file.size());
    memset(&file[0], 0, kLegacyTotal);
    memcpy(&file[30 * kLegacyRecord], "last day", 10);
    Put(legacy + L"\\200312.dat", file.data(), file.size());
    Put(legacy + L"\\200401.dat", "short", 5);                 // some other program's .dat
    check(Write(dir, 2003, 2, 10, L"typed in the new calendar"), "a memo of the same month, written here first");
    const int imported = ImportLegacyFolder(legacy, dir);
    check(imported == 2, "two memos were imported: one from each month, the one that collided was not");
    check(Read(dir, 2003, 2, 3, &text) && text == L"\u53E4\u3044\u30E1\u30E2\r\n\u4E8C\u884C\u76EE", "the Japanese memo came across");
    check(Read(dir, 2003, 2, 10, &text) && text == L"typed in the new calendar", "the memo that was here already was left alone");
    check(Read(dir, 2003, 12, 31, &text) && text == L"last day", "and the other month's");
    check(!Exists(memo_dir + L"\\200401.txt"), "a .dat of another kind is ignored");
    check(ImportLegacyFolder(legacy, dir) == 0, "importing again brings nothing new");
    check(ImportLegacyFolder(dir + L"\\no_such_folder", dir) == -1, "a folder that cannot be read is reported");
    check(Exists(legacy + L"\\200302.dat") && Exists(legacy + L"\\200312.dat"), "the old files are untouched");

    for (const wchar_t* name : { L"\\200302.txt", L"\\200312.txt" })
        DeleteFileW((memo_dir + name).c_str());
    RemoveDirectoryW(memo_dir.c_str());
    for (const wchar_t* name : { L"\\200302.dat", L"\\200312.dat", L"\\200401.dat" })
        DeleteFileW((legacy + name).c_str());
    RemoveDirectoryW(legacy.c_str());
    RemoveDirectoryW(root);
}

}  // namespace

int main(int argc, char** argv) {
    Format();
    Malformed();
    Legacy();
    Files();
    if (argc > 1)
        Recorded(argv[1]);
    printf("calendar memo: %d failure(s)\n", bad);
    return bad;
}
