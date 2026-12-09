// The photo stands (original PHOTOSTAND/PHOTOSTAND1-2.EXE): a framed window with one picture in its
// opening - white until one is chosen - and an EXIT plate; a tray menu that picks the picture and
// changes the frame; the face dragged by everywhere outside the plate.
// What the frame is (its strips, the plate's place and looks, where a picture goes) is
// photostand_model's business, checked against vectors recorded from the originals; reading picture
// files is image_file's; this composes the frame and takes the clicks.
#pragma once
#include "../app/sprite_window.h"
#include "../app/press_state.h"
#include "photostand_model.h"

class PhotoStand : public app::SpriteWindow {
public:
    explicit PhotoStand(int variant);
    ~PhotoStand();
    static i18n::StrId Title() { return i18n::S_title_photostand; }

protected:
    void OnCreated() override;
    void OnPaint(gdi::Bitmap32& target) override;
    void OnScaleChanged() override;
    void OnCommand(int id) override;
    void OnBuildMenu(HMENU menu, POINT /*screen*/) override;
    int OnHitTest(POINT logical) override;
    bool OnMessage(UINT msg, WPARAM wp, LPARAM lp, LRESULT* result) override;
    int icon_res_id() const override;

private:
    bool LoadArt();
    const gdi::Bitmap32& ArtOf(int bitmap_id) const;
    // One blit of the plan on the colour channels of an opaque frame; past the bitmap nothing changes
    // (GDI's way, see tests/gdi_oob.py).
    void Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy);
    void Compose();                               // frame_ := white, the picture, the strips, the plate as held
    void Refresh();                               // Compose, show, and tell the log what is on display
    bool ShowPicture();                           // read file_ into the opening; false = it stays white
    void PickPicture();                           // the menu's file dialog
    void SetStyle(int style);
    void SavePrefs();

    int variant_;
    const photostand::Layout& layout_;
    int style_;                                   // the frame shown, 0 .. kStyleCount - 1
    std::wstring file_;                           // the picture's path; kept even while it cannot be read
    gdi::Bitmap32 picture_;                       // as shown (at its own size, or shrunk into the opening)
    app::PressState press_;                       // the EXIT plate under the mouse
    gdi::Bitmap32 plate_;                         // BMP101: EXIT, shown and pressed side by side
    gdi::Bitmap32 upright_;                       // BMP102: the left and right strips, three frames deep
    gdi::Bitmap32 across_;                        // BMP103: the top and bottom strips
    gdi::Bitmap32 frame_;                         // the composed window, logical size
};
