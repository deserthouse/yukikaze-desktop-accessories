// The mascot (original MASCOT/MASCOT.EXE): a plane that flies about the desktop after the mouse cursor
// or the corner of the foreground window, hovers over its prey, banks, turns and now and then leaves
// the screen - with a tray icon whose menu picks the airframe and what it goes for.  The flight itself
// is mascot_model's, checked against vectors recorded from the original; this is its window: the 24
// frames of the airframe shown, cut out by their colour key, moved every 33 ms to where the flight is.
#pragma once
#include "../app/sprite_window.h"
#include "mascot_model.h"

class Mascot : public app::SpriteWindow {
public:
    Mascot();
    ~Mascot();
    static i18n::StrId Title() { return i18n::S_title_mascot; }

protected:
    void OnCreated() override;
    void OnPaint(gdi::Bitmap32& target) override;
    void OnScaleChanged() override;
    void OnTimer(int id) override;
    void OnCommand(int id) override;
    void OnBuildMenu(HMENU menu, POINT /*screen*/) override;
    void OnTrayEvent(UINT event, int x, int y) override;
    void OnRightClick(POINT screen) override;
    // The plane takes no dragging (the original's did not: it goes where its flight takes it); a right
    // click on it opens the menu, and everything around it lets clicks through to what is behind.
    int OnHitTest(POINT /*logical*/) override { return HTCLIENT; }
    void OnDestroy() override;
    void OnDisplayChange() override;
    int icon_res_id() const override;

private:
    bool LoadFrames();                       // the 24 frames of the airframe the flight shows
    void ScaleFrames();                      // ... once more at the window's DPI, unless that is 100 %
    void ShowFrame();                        // the flight's frame into the window, when it is another one
    void Place();                            // the window where the flight is
    void UpdatePlayfield();                  // the virtual screen, in the flight's pixels
    void ReadDesktop(mascot::Desktop* d);    // what the desktop answers just now
    void Apply(const mascot::Desktop& d);    // one tick of the flight, and the window after it
    bool ReadScript(const std::wstring& path);
    void RunScript();                        // lines of a recorded flight, as many as one timer message can
    void LogState(int tick) const;           // what the screenshot harness reads back
    void SetAirframe(int type);
    void SavePrefs();
    POINT ToPlayfield(POINT screen) const;
    mascot::Rect ToPlayfield(const RECT& screen) const;

    mascot::Model model_;
    std::vector<gdi::Bitmap32> frames_;      // by slot, logical pixels
    std::vector<gdi::Bitmap32> scaled_;      // the same at the window's DPI (empty at 100 %)
    int shown_;                              // the frame in the window (the original's bitmap id)
    int held_;                               // "--show frame=<airframe>:<slot>": that slot, for good (-1 = none)
    Scale place_scale_;                      // the flight's pixels -> screen pixels; fixed when it starts
    POINT origin_;                           // the virtual screen's top-left corner, in screen pixels
    int play_w_, play_h_;                    // the virtual screen in the flight's pixels
    bool scripted_;                          // "--show script=<file>": a recorded flight; nothing read, nothing saved
    std::vector<std::string> script_;        // its lines: C / K / M / W, as tests/golden/mascot_ticks.txt spells them
    size_t next_line_;
    int ticks_;
};
