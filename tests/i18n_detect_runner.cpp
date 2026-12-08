// i18n::Detect() regression test.  Its buffer for GetUserPreferredUILanguages was half the size
// the function writes, corrupting the heap on every start without --lang; a thousand rounds make
// that fail loudly instead of once in a dozen launches.  Exit code = failed assertions.
#include "../src/app/i18n.h"
#include <stdio.h>

int main() {
    int bad = 0;
    struct { const wchar_t* tag; i18n::Lang lang; } cases[] = {
        { L"ja", i18n::Japanese }, { L"ja-JP", i18n::Japanese },
        { L"zh", i18n::SimplifiedChinese }, { L"zh-Hans-CN", i18n::SimplifiedChinese }, { L"zh-Hant-TW", i18n::SimplifiedChinese },
        { L"en", i18n::English }, { L"en-US", i18n::English },
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        const i18n::Lang got = i18n::Detect(cases[i].tag);
        if (got != cases[i].lang) {
            printf("MISMATCH tag %ls: got %d, want %d\n", cases[i].tag, static_cast<int>(got), static_cast<int>(cases[i].lang));
            bad++;
        }
    }
    // no override: the system list path, over and over (an unsupported tag also lands here)
    const i18n::Lang system = i18n::Detect(L"");
    if (system < 0 || system >= i18n::LangCount || i18n::Detect(L"fr-FR") != system) {
        printf("MISMATCH system detection: %d, fr-FR -> %d\n", static_cast<int>(system), static_cast<int>(i18n::Detect(L"fr-FR")));
        bad++;
    }
    for (int i = 0; i < 1000; i++) {
        if (i18n::Detect(L"") != system) {
            printf("MISMATCH round %d: %d, want %d\n", i, static_cast<int>(i18n::Detect(L"")), static_cast<int>(system));
            bad++;
            break;
        }
    }
    printf("i18n::Detect: %d mismatch(es); system language %ls\n", bad, i18n::LangCode(system));
    return bad;
}
