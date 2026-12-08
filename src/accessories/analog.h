// The analog clocks (original CLOCK/ANALOG0..3.EXE): a dial bitmap with three needles repainted once
// a second, an optional daily chime, tray icon + menu.  See analog_hands.cpp for the needle geometry.
#pragma once
#include "../app/sprite_window.h"
#include "analog_hands.h"
#include "clock_settings.h"

class AnalogClock : public app::SpriteWindow {
public:
    explicit AnalogClock(int variant);
    static i18n::StrId Title() { return i18n::S_title_analog; }

protected:
    void OnCreated() override;
    void OnPaint(gdi::Bitmap32& target) override;
    void OnScaleChanged() override;
    void OnTimer(int id) override;
    void OnCommand(int id) override;
    void OnBuildMenu(HMENU menu, POINT screen) override;
    int icon_res_id() const override;

private:
    void LoadDial();
    void DrawHand(analog::Hand hand, int deg, bool outlined);
    void OpenSettings(bool modal);
    void SavePrefs();
    POINT DefaultPosition() const;

    int variant_;
    gdi::Bitmap32 dial_;         // logical-size face, chroma-keyed
    gdi::Bitmap32 frame_;        // dial + needles, logical size
    gdi::Canvas canvas_;         // GDI scratch the needles are drawn on
    clock_settings::Prefs prefs_;
    int shown_;                  // h:mm:ss currently on screen
    int fired_;                  // minute the chime last fired in
};
