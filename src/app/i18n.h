// i18n: the UI language (Japanese / Simplified Chinese / English) and string lookup.
// The original was a Shift-JIS ANSI program: every piece of UI text lived inside the binaries and
// turned into mojibake on any non-Japanese system.  Here all text comes from generated UTF-16
// tables (tools/gen_strings.py), and the thread UI language follows the chosen language so that
// system-supplied texts (message-box buttons, the Open dialog) match as well.
#pragma once
#include "../win_compat.h"
#include "i18n/strings_gen.h"

namespace i18n {

// override: "ja" / "zh" / "en" (optionally with region, e.g. "zh-CN"); empty = follow the user's
// preferred UI language list (first supported language wins; English if none matches).
Lang Detect(const std::wstring& override);
void SetCurrent(Lang lang);
Lang Current();
const wchar_t* Tr(StrId id);
std::wstring Fmt(StrId id, ...);
const wchar_t* LangCode(Lang lang);        // "ja" / "zh" / "en"
}  // namespace i18n
