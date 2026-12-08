// Registry of the accessories hosted by Yukikaze.exe (one per process, chosen with --accessory).
#pragma once
#include "../app/sprite_window.h"

namespace accessories {

// Main window of the named accessory (launcher, analog0..3, ...), or NULL if the name is unknown
// (after telling the user).
app::SpriteWindow* Create(const std::wstring& name);
// Window title of the named accessory.
i18n::StrId Title(const std::wstring& name);
// Window class app::Init() looks for when a second copy is started: "Yukikaze.<name>".
std::wstring WindowClass(const std::wstring& name);

}  // namespace accessories
