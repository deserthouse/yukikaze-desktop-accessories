// The digital clocks (original CLOCK/DIGITAL0..3.EXE): a plate with six split-flap digits and a
// colon, repainted whenever a digit changes, an optional daily chime, tray icon + menu.  Which
// sheet cell each digit shows is digital::FlipClock's job (digital_plan.cpp); this composes it.
#pragma once
#include "../app/sprite_window.h"
#include "clock_settings.h"
#include "digital_plan.h"

class DigitalClock : public app::SpriteWindow {
public:
    explicit DigitalClock(int variant);
    static i18n::StrId Title() { return i18n::S_title_digital; }

protected:
    void OnCreated() override;
    void OnPaint(gdi::Bitmap32& target) override;
    void OnScaleChanged() override;
    void OnTimer(int id) override;
    void OnCommand(int id) override;
    void OnBuildMenu(HMENU menu, POINT screen) override;
    int icon_res_id() const override;

private:
    bool LoadArt();
    void Compose(const digital::Plan& plan);
    void PresentPlan(const digital::Plan& plan);
    void OpenSettings(bool modal);
    void SavePrefs();

    int variant_;
    digital::FlipClock clock_;
    gdi::Bitmap32 plate_;                             // background plate, chroma-keyed, logical size
    gdi::Bitmap32 frame_;                             // plate + colon + digits, logical size
    gdi::Bitmap32 colon_;
    gdi::Bitmap32 sheets_[2 * digital::DigitCount];   // per digit: the AND mask, then the OR glyph
    bool has_frame_;                                  // something has been composed into frame_
    clock_settings::Prefs prefs_;
    digital::Plan shown_;                             // plan currently on screen
    int fired_;                                       // minute the chime last fired in
};
