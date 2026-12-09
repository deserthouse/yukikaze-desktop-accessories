// The mail checker (original MAILCHECK/MAILCHECK.EXE): a tray icon that asks the mail server every
// so many minutes how many messages are waiting, and when more came a plane flies in from the right
// edge of the screen, stops a sixth of the way in, dives and loops about the middle and leaves to the
// left, with a sound.  The flight is mailcheck_model's (tick for tick with the original), what is said
// to the server is mailcheck_proto's over mailcheck_wire's, and the check runs on mailcheck::Checker's
// thread; this is the window: the tray icon and its menu, the settings dialog, and the plane's 17
// frames cut out by their colour key, moved every 40 ms to where the flight is.
#pragma once
#include <string>
#include <vector>
#include "../app/sprite_window.h"
#include "mailcheck_check.h"
#include "mailcheck_model.h"
#include "mailcheck_settings.h"

class MailCheck : public app::SpriteWindow, public mailcheck_settings::Owner {
public:
    MailCheck();
    ~MailCheck();
    static i18n::StrId Title() { return i18n::S_title_mailcheck; }

protected:
    void OnCreated() override;
    void OnPaint(gdi::Bitmap32& target) override;
    void OnScaleChanged() override;
    void OnTimer(int id) override;
    void OnCommand(int id) override;
    void OnBuildMenu(HMENU menu, POINT /*screen*/) override;
    void OnTrayEvent(UINT event, int x, int y) override;
    void OnRightClick(POINT screen) override;
    // The plane takes no dragging (the original's did not); a right click on it opens the menu, and
    // everything around it lets clicks through to what is behind.
    int OnHitTest(POINT /*logical*/) override { return HTCLIENT; }
    void OnDestroy() override;
    void OnDisplayChange() override;
    bool OnMessage(UINT msg, WPARAM wp, LPARAM lp, LRESULT* result) override;
    int icon_res_id() const override;

    // mailcheck_settings::Owner
    bool Test(HWND dialog, UINT message, const mailcheck_settings::Prefs& prefs, const std::wstring& password) override;
    void Told(int* result, std::string* detail) override;
    bool Save(const mailcheck_settings::Prefs& prefs, const std::wstring& password, std::wstring* error) override;

private:
    bool LoadFrames();                       // the 17 frames of the airframe the flight shows
    void ScaleFrames();                      // ... once more at the window's DPI, unless that is 100 %
    void ShowFrame();                        // the flight's frame into the window, when it is another one
    void Step();                             // one tick behind the model: the window placed and repainted
    void Place();                            // the window where the flight is
    void UpdateScreen();                     // the primary screen, in the flight's pixels
    void ReadPrefs();
    int ReadAirframe();                      // [mailcheck] airframe: 0 the Super Sylph, anything else Mave
    void WritePrefs();
    void ApplyModelPrefs();                  // the model's interval and sound follow the settings
    std::wstring Target(const mailcheck_settings::Prefs& prefs) const;     // where the account's password is kept
    std::wstring StoredPassword(const mailcheck_settings::Prefs& prefs) const;
    bool Configured() const { return !prefs_.host.empty() && !prefs_.account.empty(); }
    void Arm(unsigned ms);                   // the next check after `ms`
    void Check();                            // starts a check, unless one is out
    void Checked();                          // what came of the check that ended: a flight, or a balloon
    void Found(int count);                   // mail: the Outcome applied to the window
    void OpenSettings();
    void PickLegacy();                       // the menu's import: the user points at a 2003 mailsave.dat
    bool ImportLegacy(const std::wstring& path);   // ... which is read, and never touched
    bool ReadScript(const std::wstring& path);
    void RunScript();                        // lines of a recorded flight, as many as one timer message can
    void LogTick();                          // what the screenshot harness reads back

    mailcheck::Model model_;
    mailcheck::Checker checker_;
    mailcheck_settings::Prefs prefs_;
    mailcheck_settings::Prefs checking_;     // the settings the check that is out was started with
    std::vector<gdi::Bitmap32> frames_;      // by slot, logical pixels
    std::vector<gdi::Bitmap32> scaled_;      // the same at the window's DPI (empty at 100 %)
    int loaded_;                             // the airframe frames_ are of (-1 = none), as the model has it
    int shown_;                              // the slot in the window (-1 = none yet)
    int held_;                               // "--show frame=<airframe>:<slot>": that slot, for good (-1 = none)
    Scale place_scale_;                      // the flight's pixels -> screen pixels; fixed when it starts
    int screen_w_, screen_h_;                // the primary screen in the flight's pixels
    HWND asked_;                             // the dialog a test of the connection is running for
    UINT asked_message_;
    int last_count_;                         // what the last check that got through counted (-1 = none yet)
    int last_error_;                         // the last failure told (0 = none), and what the server said
    std::string last_detail_;                // of it: a failure is told once, until a check gets through
    int failures_;                           // checks failed in a row
    bool scripted_;                          // "--show script=<file>": a recorded flight; nothing saved
    std::vector<std::string> script_;        // its lines: C / F / A / T / R / K / E, as the vectors spell them
    size_t next_line_;
    int ticks_;                              // the recorded flight's ticks, counted for the log
    bool restart_model_;                     // ApplyModelPrefs() waits for the plane in the air to be gone
};

// The message the checker's thread ends a check with (posted to the window).
const UINT kCheckDone = WM_APP + 8;
