// The launcher (original LAUNCHER.EXE): a 150 x 58 panel with ten buttons in two rows of five - one for
// each kind of accessory - that starts the accessory its kind has selected; a right click on a button
// picks that variant (the four clock sizes, large or small for the calendar, the calculator and the
// photo stand); a tray icon with EXIT.  The face is dragged by everywhere outside the buttons.
// What is where and what a click starts is launcher_model's business, checked against vectors recorded
// from the original; this composes the face, takes the clicks and starts the processes.
#pragma once
#include "../app/sprite_window.h"
#include "../app/press_state.h"
#include "launcher_model.h"

class Launcher : public app::SpriteWindow {
public:
    Launcher();
    ~Launcher();
    static i18n::StrId Title() { return i18n::S_title_launcher; }

protected:
    void OnCreated() override;
    void OnPaint(gdi::Bitmap32& target) override;
    void OnScaleChanged() override;
    void OnCommand(int id) override;
    void OnBuildMenu(HMENU menu, POINT screen) override;
    void OnTrayEvent(UINT event, int x, int y) override;
    int OnHitTest(POINT logical) override;
    void OnDisplayChange() override;
    bool OnMessage(UINT msg, WPARAM wp, LPARAM lp, LRESULT* result) override;
    int icon_res_id() const override;

private:
    bool LoadArt();
    // One blit of the plan on the colour channels of an opaque frame; past the bitmap nothing changes;
    // greyed: the interior of the tile in grey, its bevel as it is
    void Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy, bool greyed = false);
    void Compose();                               // frame_ := the background, then every button's face
    void Refresh();                               // Compose, show, and tell the log what is on display
    void SetTooltips();                           // a tooltip for each button, at the scale shown
    void Launch(int button);                      // a click on a button: start its accessory
    void TellFailed(int button, unsigned long error);     // could not be started: a message box of the app's own
    // The screenshot harness: every drag line of a vectors file, asked of this window (WM_MOVING)
    void DragScript(const std::wstring& path);

    int types_[launcher::kButtons];               // the selected variant of each kind ([launcher] type<n>)
    int menu_button_;                             // the button the menu being built belongs to, -1 = the face's
    bool from_tray_;                              // that menu was asked for from the tray icon
    app::PressState press_;                       // the button under the mouse (ids 1 .. 10)
    gdi::Bitmap32 background_;                    // BMP102: the face
    gdi::Bitmap32 pressed_;                       // BMP103: the ten tiles, pressed
    gdi::Bitmap32 shown_;                         // BMP104: the ten tiles, shown
    gdi::Bitmap32 frame_;                         // the composed window, logical size
    HWND tooltips_;
    std::wstring tip_texts_[launcher::kButtons];  // what the tooltips say (they keep the pointers)
};
