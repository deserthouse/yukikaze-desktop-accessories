// The calendars (original CALENDAR/CALENDAR1-2.EXE): a month plate with year and month plaques, the
// day numbers (weekdays white, Saturdays blue, Sundays and holidays red), a frame around today, a
// highlighted number for the day whose memo is open, five drawn buttons and a tray menu.  Which day is
// what is calendar_model's job (calendar_model.cpp, checked against the originals); this composes the
// frame and takes the clicks.  The original accepted the years 2000..2010 only and read "today" just
// once, at start; this shows 2000..2099 and follows the clock.
#pragma once
#include "../app/sprite_window.h"
#include "calendar_model.h"

class Calendar : public app::SpriteWindow {
public:
    explicit Calendar(int variant);
    ~Calendar();
    static i18n::StrId Title() { return i18n::S_title_calendar; }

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
    void Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy, unsigned rop);
    void Compose();                               // frame_ := month, today, selection, buttons
    void Press(int button_id);                    // a button was released with the cursor still over it
    void ShowMonth(int year, int month);
    void SelectDay(int day);                      // a day cell was clicked (0 = an empty cell)
    POINT DefaultPosition() const;

    int variant_;
    calendar::Layout layout_;
    calendar::Month month_;                       // the month on display
    int today_year_, today_month_, today_day_;
    int sel_year_, sel_month_, sel_day_;          // the selected day (0 = none)
    int pressed_id_;                              // button the left button went down on (0 = none)
    bool pressed_over_;                           // ... and the cursor is still over it
    gdi::Bitmap32 plate_;                         // BMP101, chroma-keyed: its opaque pixels are the window
    gdi::Bitmap32 digits_;                        // BMP102: day numbers, normal and highlighted
    gdi::Bitmap32 plaque_;                        // BMP103: month plaques, today's frame, the buttons
    gdi::Bitmap32 years_;                         // the year plaques, 2000..2099
    gdi::Bitmap32 frame_;                         // the composed month window, logical size
};
