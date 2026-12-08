// The "設定" dialog shared by the analog and digital clocks (one dialog of the original, 105).
// Rebuilt in code from the i18n string tables; layout follows the original in dialog units.
#pragma once
#include "../win_compat.h"

namespace clock_settings {

struct Prefs {
    bool topmost;               // 常に手前にする
    bool alarm;                 // アラームを鳴らす
    int sound;                  // 0 / 1: which of the two alarm voices
    int hour, minute;           // alarm time
    Prefs() : topmost(false), alarm(false), sound(0), hour(15), minute(0) {}
};

// Plays one of the two alarm voices (the original's wave\clock00.wav / clock01.wav).
void Play(int sound);

// Runs the settings dialog.  Returns true when the user confirmed with OK; `prefs` then holds the
// new values.  `modal = false` creates a modeless copy for the screenshot harness and returns false.
bool Show(HWND owner, bool modal, Prefs* prefs);

}  // namespace clock_settings
