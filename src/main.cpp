// Yukikaze.exe: hosts exactly one desktop accessory per process (chosen with --accessory or as the
// bare first argument), so each accessory keeps the isolation the seven original EXEs had.
#include "win_compat.h"
#include "accessories/accessories.h"
#include <memory>

int WINAPI WinMain(HINSTANCE inst, HINSTANCE, LPSTR, int) {
    app::JoinDesktop();
    app::Options opt;
    const app::AppInit init = app::Init(inst, &opt);
    if (init != app::AppInitOk)
        return init;
    app::Log(L"start: accessory=%s lang=%s show=%s", opt.accessory.c_str(), i18n::LangCode(i18n::Current()),
             opt.show.c_str());

    std::unique_ptr<app::SpriteWindow> window(accessories::Create(opt.accessory));
    if (!window)
        return 2;                           // message already shown by accessories::Create
    app::Log(L"window object created; class=%s", accessories::WindowClass(opt.accessory).c_str());
    const std::wstring class_name = accessories::WindowClass(opt.accessory);
    return window->Run(class_name.c_str(), accessories::Title(opt.accessory));
}
