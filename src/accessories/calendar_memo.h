// The calendars' memos on disk.  The original kept them in the *current directory*, one file per
// month - 31 records of 450 Shift-JIS bytes - and wrote a file only when SAVE was pressed; every
// month it built it zeroed the buffer and read the file back over whatever had been typed since.
// Here a memo lives in the settings folder, as UTF-8, and is written whenever it changes; the old
// files can be imported.  No window in here, so the console tests can cover all of it.
#pragma once
#include "../win_compat.h"

namespace calendar_memo {

enum { kDays = 32, kMaxChars = 440 };                 // day 1..31; the original's EM_SETLIMITTEXT
// The original's <yyyy><mm>.dat: kLegacyDays records of kLegacyRecord bytes of Shift-JIS.
enum { kLegacyDays = 31, kLegacyRecord = 450, kLegacyLimit = 440, kLegacyTotal = kLegacyDays * kLegacyRecord };
std::string LegacyFileName(int year, int month);      // "200302.dat"

// ---- the file format, with no file in sight ----
// One month per file, UTF-8: a "# ..." title line, then for every day that has a memo a ":<day>"
// line and the lines of that memo, each prefixed with a tab - nothing a user can type into a memo can
// then be mistaken for a marker.  Line breaks are CRLF in memory (what the edit control hands over)
// and LF in the file.
std::string Serialize(int year, int month, const std::wstring days[kDays]);
bool Parse(const std::string& bytes, std::wstring days[kDays]);                       // false: not understood
bool ParseLegacy(const unsigned char* data, size_t size, std::wstring days[kDays]);   // false: not such a file

// ---- the files, in <dir>\memo (which is made on demand) ----
// -> false when the file exists but cannot be read or understood (`text` is left alone)
bool Read(const std::wstring& dir, int year, int month, int day, std::wstring* text);
// Puts one day's memo into its month's file, the other days' kept as they are on disk (the other
// calendar may have written them); an empty text removes the memo, a month without memos has no file.
bool Write(const std::wstring& dir, int year, int month, int day, const std::wstring& text);
// Every <yyyy><mm>.dat in `from` converted into `dir`; a day that has a memo there already is left
// alone.  -> number of memos imported, or -1 when the folder cannot be read.
int ImportLegacyFolder(const std::wstring& from, const std::wstring& dir);

}  // namespace calendar_memo
