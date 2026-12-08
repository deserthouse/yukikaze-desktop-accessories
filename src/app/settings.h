// Persistent settings.  The original kept one `yukikaze.ini` plus loose .dat files in the *parent of
// the current directory* (so a shortcut with the wrong working directory, or Program Files with its
// read-only ACL, broke every accessory).  Here the store is a UTF-16 INI file in a well-defined
// folder:
//     - --settings-dir override (tests), else
//     - next to the EXE when a yukikaze.ini already exists there (portable mode), else
//     - %APPDATA%\YukikazeDesktop (the folder)
// It is written as UTF-16 so non-ASCII values (Japanese image paths, memo text) survive.
#pragma once
#include "../win_compat.h"

namespace settings {

void Init(const std::wstring& exe_dir, const std::wstring& override_dir);
const std::wstring& dir();                 // folder that holds yukikaze.ini (and the memo files)
std::wstring path();                       // yukikaze.ini itself

int GetInt(const wchar_t* section, const wchar_t* key, int def);
std::wstring GetStr(const wchar_t* section, const wchar_t* key, const wchar_t* def);
void SetInt(const wchar_t* section, const wchar_t* key, int value);
void SetStr(const wchar_t* section, const wchar_t* key, const std::wstring& value);
void DeleteKey(const wchar_t* section, const wchar_t* key);

}  // namespace settings
