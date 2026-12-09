// The calculators (original CALCULATOR/CALCULATOR1-2.EXE): a face with a big display, two tape lines,
// a memory mark and 24 drawn keys, a tray menu with Exit, a start-up picture for the first second
// and the keyboard of the originals.  What the face shows is calculator_model's business (its plans
// and arithmetic are checked against vectors); this composes the frame and takes the clicks.
// The originals kept their keys as child windows over the face and answered HTCAPTION everywhere
// else, so the face is dragged by anywhere outside the keys, as here.
#pragma once
#include "../app/sprite_window.h"
#include "../app/press_state.h"
#include "calculator_model.h"

class Calculator : public app::SpriteWindow {
public:
    explicit Calculator(int variant);
    ~Calculator();
    static i18n::StrId Title() { return i18n::S_title_calculator; }

protected:
    void OnCreated() override;
    void OnPaint(gdi::Bitmap32& target) override;
    void OnScaleChanged() override;
    void OnTimer(int id) override;
    void OnCommand(int id) override;
    void OnBuildMenu(HMENU menu, POINT screen) override;
    int OnHitTest(POINT logical) override;
    bool OnMessage(UINT msg, WPARAM wp, LPARAM lp, LRESULT* result) override;
    int icon_res_id() const override;

private:
    bool LoadArt();
    const gdi::Bitmap32& ArtOf(int bitmap_id) const;
    // One BitBlt of a plan on the colour channels only: the alpha stays the window's, so nothing is
    // ever drawn outside the shape the start-up picture's colour key cut.
    void Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy, unsigned rop);
    void Compose();                              // frame_ := the picture, the panels, the keys as held
    void Refresh();                              // Compose, show, and tell the log what is on display
    void Press(int key_id);                      // a key was activated: by a click, or by the keyboard

    int variant_;
    const calculator::Layout& layout_;
    calculator::Calc calc_;
    app::PressState press_;                      // the keys under the mouse
    int key_down_;                               // the key the keyboard holds down (0 = none)
    bool powered_;                               // the start-up picture has given way to the face
    gdi::Bitmap32 body_;                         // BMP101: the face, chroma-keyed
    gdi::Bitmap32 body_pressed_;                 // BMP102: the face with every key pressed
    gdi::Bitmap32 exit_sheet_;                   // BMP103: EXIT, released and pressed
    gdi::Bitmap32 digits_;                       // BMP104: the big display's characters and the M / E marks
    gdi::Bitmap32 glyphs_;                       // BMP105: the tape's small glyphs, mask and ink
    gdi::Bitmap32 start_;                        // BMP109: the start-up picture, which also sets the shape
    gdi::Bitmap32 frame_;                        // the composed window, logical size
};
