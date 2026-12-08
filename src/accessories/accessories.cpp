#include "accessories.h"
#include "analog.h"

namespace accessories {

namespace {

struct Entry {
    const wchar_t* name;
    app::SpriteWindow* (*create)();
    i18n::StrId title;
};

app::SpriteWindow* analog0() { return new AnalogClock(0); }
app::SpriteWindow* analog1() { return new AnalogClock(1); }
app::SpriteWindow* analog2() { return new AnalogClock(2); }
app::SpriteWindow* analog3() { return new AnalogClock(3); }

const Entry kEntries[] = {
    { L"analog0", analog0, i18n::S_title_analog },
    { L"analog1", analog1, i18n::S_title_analog },
    { L"analog2", analog2, i18n::S_title_analog },
    { L"analog3", analog3, i18n::S_title_analog },
};

const Entry* find(const std::wstring& name) {
    for (const Entry& e : kEntries)
        if (name == e.name)
            return &e;
    return NULL;
}

}  // namespace

std::wstring WindowClass(const std::wstring& name) {
    return L"Yukikaze." + name;
}

i18n::StrId Title(const std::wstring& name) {
    const Entry* e = find(name);
    return e ? e->title : i18n::S_app_name;
}

app::SpriteWindow* Create(const std::wstring& name) {
    const Entry* e = find(name);
    if (!e) {
        const std::wstring msg = L"Unknown accessory: " + name;
        MessageBoxW(NULL, msg.c_str(), L"Yukikaze", MB_ICONERROR | MB_OK);
        return NULL;
    }
    return e->create();
}

}  // namespace accessories
