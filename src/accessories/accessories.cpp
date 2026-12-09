#include "accessories.h"
#include "analog.h"
#include "calendar.h"
#include "calculator.h"
#include "digital.h"
#include "launcher.h"
#include "mailcheck.h"
#include "mascot.h"
#include "photostand.h"

namespace accessories {

namespace {

struct Entry {
    const wchar_t* name;
    app::SpriteWindow* (*create)();
    i18n::StrId title;
};

app::SpriteWindow* launcher() { return new Launcher; }
app::SpriteWindow* analog0() { return new AnalogClock(0); }
app::SpriteWindow* analog1() { return new AnalogClock(1); }
app::SpriteWindow* analog2() { return new AnalogClock(2); }
app::SpriteWindow* analog3() { return new AnalogClock(3); }
app::SpriteWindow* digital0() { return new DigitalClock(0); }
app::SpriteWindow* digital1() { return new DigitalClock(1); }
app::SpriteWindow* digital2() { return new DigitalClock(2); }
app::SpriteWindow* digital3() { return new DigitalClock(3); }
app::SpriteWindow* calendar1() { return new Calendar(1); }
app::SpriteWindow* calendar2() { return new Calendar(2); }
app::SpriteWindow* calculator1() { return new Calculator(1); }
app::SpriteWindow* calculator2() { return new Calculator(2); }
app::SpriteWindow* photostand1() { return new PhotoStand(1); }
app::SpriteWindow* photostand2() { return new PhotoStand(2); }
app::SpriteWindow* mascot() { return new Mascot; }
app::SpriteWindow* mailcheck() { return new MailCheck; }

const Entry kEntries[] = {
    { L"launcher", launcher, i18n::S_title_launcher },
    { L"analog0", analog0, i18n::S_title_analog },
    { L"analog1", analog1, i18n::S_title_analog },
    { L"analog2", analog2, i18n::S_title_analog },
    { L"analog3", analog3, i18n::S_title_analog },
    { L"digital0", digital0, i18n::S_title_digital },
    { L"digital1", digital1, i18n::S_title_digital },
    { L"digital2", digital2, i18n::S_title_digital },
    { L"digital3", digital3, i18n::S_title_digital },
    { L"calendar1", calendar1, i18n::S_title_calendar },
    { L"calendar2", calendar2, i18n::S_title_calendar },
    { L"calculator1", calculator1, i18n::S_title_calculator },
    { L"calculator2", calculator2, i18n::S_title_calculator },
    { L"photostand1", photostand1, i18n::S_title_photostand },
    { L"photostand2", photostand2, i18n::S_title_photostand },
    { L"mascot", mascot, i18n::S_title_mascot },
    { L"mailcheck", mailcheck, i18n::S_title_mailcheck },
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
