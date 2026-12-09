#include "mailcheck.h"
#include "../app/credstore.h"
#include "../app/dialog.h"
#include "../app/sound.h"
#include "../res/resource_ids.h"
#include "mailcheck_words.h"
#include <stdio.h>
#include <utility>

namespace {

const int kFlightTimer = 1;               // the animation: 40 ms, as the original's thread
const int kCheckTimer = 2;                // the original's timer id for the check
const int kMenuImport = 40005;            // the remake's own, after the original's four
const int kBitmapBase = 8000;             // IDR_MAILCHECK_BMP<id> = 8000 + the original's bitmap id
const unsigned kFirstCheckMs = 10000;     // the first check after the program starts
const unsigned kSoonMs = 500;             // ... at once: "--show soon", the screenshot harness's live run
const unsigned kRetryMs = 60000;          // after a check that could not get through, for a while ...
const int kQuickTries = 5;                // ... this many times in a row; then the whole interval again
const int kScriptBatch = 50;              // lines of a recorded flight in one timer message

// One item of the tray menu: text, a radio dot when `radio`, marked when `checked`.
void AddItem(HMENU menu, const wchar_t* text, int id, bool radio, bool checked) {
    MENUITEMINFOW mi;
    memset(&mi, 0, sizeof(mi));
    mi.cbSize = sizeof(mi);
    mi.fMask = MIIM_FTYPE | MIIM_ID | MIIM_STRING | MIIM_STATE;
    mi.fType = radio ? MFT_RADIOCHECK : MFT_STRING;
    mi.fState = checked ? MFS_CHECKED : MFS_UNCHECKED;
    mi.wID = static_cast<UINT>(id);
    mi.dwTypeData = const_cast<wchar_t*>(text);
    InsertMenuItemW(menu, static_cast<UINT>(-1), TRUE, &mi);
}

int Clamp(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

// A server, its port, its protocol and its way of connecting, and the account: what a check needs.
bool SameAccount(const mailcheck_settings::Prefs& a, const mailcheck_settings::Prefs& b) {
    return a.host == b.host && a.port == b.port && a.protocol == b.protocol && a.security == b.security
           && a.account == b.account;
}

// The bytes of a 2003 string as wide text: Shift-JIS, the code page the originals were typed in.
std::wstring LegacyText(const unsigned char* bytes, int length) {
    if (length <= 0)
        return std::wstring();
    wchar_t out[256];
    const int n = MultiByteToWideChar(932, 0, reinterpret_cast<const char*>(bytes), length, out, 256);
    return std::wstring(out, n > 0 ? n : 0);
}

// A server's name and an account as 2003 kept them: plain printable ASCII, and not empty.
bool Plain(const std::wstring& text) {
    if (text.empty())
        return false;
    for (size_t i = 0; i < text.size(); i++) {
        if (text[i] < 0x21 || text[i] > 0x7E)
            return false;
    }
    return true;
}

}  // namespace

MailCheck::MailCheck()
    : loaded_(-1), shown_(-1), held_(-1), screen_w_(0), screen_h_(0), asked_(NULL), asked_message_(0), last_count_(-1),
      last_error_(0), failures_(0), scripted_(false), next_line_(0), ticks_(0), restart_model_(false) {
    place_scale_.num = place_scale_.den = 1;
}

MailCheck::~MailCheck() {
}

int MailCheck::icon_res_id() const {
    return IDR_MAILCHECK_ICON;
}

// The 17 frames of the airframe the flight shows, their key colour (pixel (0,0)) made transparent and
// every other pixel kept: 25 isolated specks lie among them, which the original showed - its window
// region was cut to exactly the non-key pixels, and nothing in these frames is near the key colour.
bool MailCheck::LoadFrames() {
    frames_.clear();
    scaled_.clear();
    for (int slot = 0; slot < mailcheck::kFrames; slot++) {
        gdi::Bitmap32 frame;
        const int id = mailcheck::FrameId(model_.airframe(), slot);
        if (!gdi::load_bitmap(frame, kBitmapBase + id, CLR_DEFAULT, true)) {
            app::Log(L"mailcheck: bitmap %d missing", id);
            return false;
        }
        if (frame.width() != mailcheck::kWidth || frame.height() != mailcheck::kHeight) {
            app::Log(L"mailcheck: bitmap %d is %dx%d, not %dx%d", id, frame.width(), frame.height(), mailcheck::kWidth,
                     mailcheck::kHeight);
            return false;
        }
        frames_.push_back(std::move(frame));
    }
    loaded_ = model_.airframe();
    shown_ = -1;                                       // nothing in the window yet
    ScaleFrames();
    return true;
}

void MailCheck::ScaleFrames() {
    scaled_.clear();
    if (app::scale().num == app::scale().den)
        return;
    for (int slot = 0; slot < mailcheck::kFrames; slot++) {
        gdi::Bitmap32 big;
        if (!gdi::resample(big, frames_[slot], app::scale())) {
            app::Log(L"mailcheck: frame %d cannot be scaled to %d/%d", slot, app::scale().num, app::scale().den);
            return;
        }
        scaled_.push_back(std::move(big));
    }
}

void MailCheck::OnPaint(gdi::Bitmap32& target) {
    if (frames_.empty())
        return;
    const int slot = held_ >= 0 ? held_ : model_.flight().frame;
    if (slot < 0 || slot >= mailcheck::kFrames)
        return;
    const gdi::Bitmap32& frame = scaled_.size() == frames_.size() ? scaled_[slot] : frames_[slot];
    if (frame.width() == target.width() && frame.height() == target.height())
        target.copy_from(frame);
    else
        gdi::resample(target, frame, app::scale());
}

void MailCheck::ShowFrame() {
    const int slot = held_ >= 0 ? held_ : model_.flight().frame;
    if (frames_.empty() || slot == shown_)
        return;                                       // the plane hovers in place for ticks: the same frame
    shown_ = slot;                                    // need not go to the screen twenty-five times a second
    RenderFrame();
}

// One tick behind the model: the window where the flight is, and the flight's frame in it.
void MailCheck::Step() {
    Place();
    const int before = shown_;
    ShowFrame();
    // (the screenshot harness wants every tick, the ones in place as well)
    if (before == shown_ && !app::opt().dump.empty())
        Present();
}

void MailCheck::Place() {
    const mailcheck::Flight& f = model_.flight();
    POINT at = { MulDiv(f.x, place_scale_.num, place_scale_.den), MulDiv(f.y, place_scale_.num, place_scale_.den) };
    SetWindowPos(hwnd(), NULL, at.x, at.y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
}

// The original flew over the primary screen and measured it in its own pixels; the same here, in the
// pixels of the scale the checker started with, whatever DPI the monitor it is on has.
void MailCheck::UpdateScreen() {
    screen_w_ = MulDiv(GetSystemMetrics(SM_CXSCREEN), place_scale_.den, place_scale_.num);
    screen_h_ = MulDiv(GetSystemMetrics(SM_CYSCREEN), place_scale_.den, place_scale_.num);
    model_.SetScreen(screen_w_, screen_h_);
}

// [mailcheck] in yukikaze.ini: server, port (0 = the protocol's own), protocol, security, account,
// interval, sound, airframe, always.  The password is not among them: the Credential Manager keeps it.
void MailCheck::ReadPrefs() {
    const wchar_t* sec = section().c_str();
    prefs_.host = settings::GetStr(sec, L"server", L"");
    prefs_.port = settings::GetInt(sec, L"port", 0);
    prefs_.protocol = settings::GetInt(sec, L"protocol", mailcheck::kPop3) == mailcheck::kImap ? mailcheck::kImap
                                                                                               : mailcheck::kPop3;
    const int security = settings::GetInt(sec, L"security", mailcheck::kImplicitTls);
    prefs_.security = security >= 0 && security <= 2 ? security : mailcheck::kImplicitTls;
    prefs_.account = settings::GetStr(sec, L"account", L"");
    prefs_.interval = Clamp(settings::GetInt(sec, L"interval", mailcheck::kIntervalDefault), mailcheck::kIntervalMin,
                            mailcheck::kIntervalMax);
    prefs_.sound = settings::GetInt(sec, L"sound", 0) ? 1 : 0;
    prefs_.always = settings::GetInt(sec, L"always", 0) != 0;
}

// The airframe [mailcheck] says, as the original read its mailsave.dat: anything but 0 is Mave.
int MailCheck::ReadAirframe() {
    return settings::GetInt(section().c_str(), L"airframe", 0) ? mailcheck::kMaven : mailcheck::kSylph;
}

void MailCheck::WritePrefs() {
    const wchar_t* sec = section().c_str();
    settings::SetStr(sec, L"server", prefs_.host);
    settings::SetInt(sec, L"port", prefs_.port);
    settings::SetInt(sec, L"protocol", prefs_.protocol);
    settings::SetInt(sec, L"security", prefs_.security);
    settings::SetStr(sec, L"account", prefs_.account);
    settings::SetInt(sec, L"interval", prefs_.interval);
    settings::SetInt(sec, L"sound", prefs_.sound);
    settings::SetInt(sec, L"always", prefs_.always ? 1 : 0);
    settings::SetInt(sec, L"airframe", model_.airframe());
}

// The interval and the sound the model works with follow the settings.  Its Start() is a reset, so it
// waits for the plane in the air to be off the screen.
void MailCheck::ApplyModelPrefs() {
    if (model_.flying()) {
        restart_model_ = true;
        return;
    }
    model_.Start(model_.airframe(), prefs_.sound, prefs_.interval, screen_w_, screen_h_);
    restart_model_ = false;
}

// Where the Credential Manager keeps the account's password: one name to a server, a port and an
// account, the server's name in lower case (names do not differ by case; accounts may).
std::wstring MailCheck::Target(const mailcheck_settings::Prefs& prefs) const {
    std::wstring host = prefs.host;
    for (size_t i = 0; i < host.size(); i++) {
        if (host[i] >= L'A' && host[i] <= L'Z')
            host[i] = static_cast<wchar_t>(host[i] + (L'a' - L'A'));
    }
    const int port = prefs.port > 0 ? prefs.port : mailcheck::Wire::DefaultPort(prefs.protocol, prefs.security);
    return credstore::Target(host, port, prefs.account);
}

std::wstring MailCheck::StoredPassword(const mailcheck_settings::Prefs& prefs) const {
    std::wstring secret;
    if (!prefs.host.empty() && !prefs.account.empty())
        credstore::Load(Target(prefs), &secret);
    return secret;
}

void MailCheck::Arm(unsigned ms) {
    SetTimerMs(kCheckTimer, static_cast<int>(ms));
    app::Log(L"mailcheck: next check in %u ms", ms);
}

void MailCheck::Check() {
    if (!Configured())
        return;                                       // nothing set: nothing to ask
    if (checker_.running())
        return;                                       // the check before is still out: this round is left out
    mailcheck::Endpoint endpoint;
    endpoint.host = prefs_.host;
    endpoint.port = prefs_.port;
    endpoint.protocol = prefs_.protocol;
    endpoint.security = prefs_.security;
    const std::wstring secret = StoredPassword(prefs_);
    app::Log(L"mailcheck: checking server=%s port=%d protocol=%d security=%d password=%s", prefs_.host.c_str(),
             prefs_.port, prefs_.protocol, prefs_.security, secret.empty() ? L"none" : L"kept");
    checking_ = prefs_;
    if (!checker_.Start(hwnd(), kCheckDone, endpoint, prefs_.account, secret))
        app::Log(L"mailcheck: a check is out already; none started");
}

// What came of the check that ended.  The original flew whenever the server had mail, and stopped its
// timer for a modal box on an error; here a balloon says what went wrong and the timer goes on.
void MailCheck::Checked() {
    const mailcheck::Checked c = checker_.result();
    app::Log(L"mailcheck: check result=%d connection=\"%S\" detail=\"%S\"", c.result, c.describe.c_str(),
             c.detail.c_str());
    if (asked_) {                                     // a test of the connection's: the dialog asks its outcome
        const HWND dialog = asked_;
        const UINT message = asked_message_;
        asked_ = NULL;
        PostMessageW(dialog, message, 1, 0);
        return;
    }
    if (!SameAccount(checking_, prefs_)) {
        // it was out while the settings changed: it speaks of the account before, and is left out
        app::Log(L"mailcheck: a check of the settings before, left out");
        Arm(kFirstCheckMs);
        return;
    }
    if (c.result < 0) {
        failures_++;
        // told once for each failure, until a check gets through: not a balloon a minute while off line
        if (c.result != last_error_ || c.detail != last_detail_) {
            TrayBalloon(mailcheck_words::TitleOf(c.result), mailcheck_words::TextOf(c.result, c.detail), NIIF_ERROR);
            last_error_ = c.result;
            last_detail_ = c.detail;
        }
        // no connection yet - the network still coming up after a log-on - is tried again in a minute, a
        // few times; everything else waits the interval
        const bool offline = mailcheck::BoxOf(c.result) == mailcheck::kBoxConnection;
        Arm(offline && failures_ <= kQuickTries ? kRetryMs : mailcheck::TimerPeriod(prefs_.interval));
        return;
    }
    failures_ = 0;
    last_error_ = 0;
    last_detail_.clear();
    Arm(mailcheck::TimerPeriod(prefs_.interval));
    // more mail than the last check counted - and at the first check that got through, so that a new
    // checker shows it works - or whenever there is mail, where [mailcheck] always says so
    if (c.result > 0 && (prefs_.always || last_count_ < 0 || c.result > last_count_))
        Found(c.result);
    last_count_ = c.result;
}

// Mail was found: what the original's timer procedure did about it, without the thread.
void MailCheck::Found(int count) {
    const mailcheck::Outcome out = model_.Check(count, model_.flying());
    if (out.reload || frames_.empty()) {
        if (!LoadFrames())
            return;                                   // (the log says which bitmap is missing)
        Resize(mailcheck::kWidth, mailcheck::kHeight);
    }
    Place();                                          // the right edge of the screen, 180 up from its bottom
    ShowFrame();                                      // the first frame's region, at once
    Show(true);
    SetTopmost(true);
    if (!scripted_)
        SetTimerMs(kFlightTimer, mailcheck::kTickMs);
    // a test run (the screenshot harness) is never heard: no sound out of a private desktop
    if (out.sound >= 0 && app::opt().quit_after_ms == 0)
        app::PlayWave(IDR_WAVE_MAIL0 + out.sound);
    app::Log(L"mailcheck: found region=%d at=%d,%d thread=%s sound=%d count=%d", out.region, out.x, out.y,
             out.start_thread ? L"new" : L"run", out.sound, out.count);
    if (out.reload) {
        std::wstring ids;
        for (int slot = 0; slot < mailcheck::kFrames; slot++) {
            wchar_t one[8];
            swprintf(one, L"%s%d", slot ? L" " : L"", kBitmapBase + mailcheck::FrameId(loaded_, slot));
            ids += one;
        }
        app::Log(L"mailcheck: frames=%s", ids.c_str());
    }
}

void MailCheck::OpenSettings() {
    mailcheck_settings::Prefs prefs = prefs_;
    std::wstring password;
    const bool kept = !StoredPassword(prefs_).empty();
    app::Log(L"mailcheck: settings dialog opened");
    mailcheck_settings::Show(hwnd(), true, &prefs, kept, &password, this);   // OK: Save() heard it first
}

bool MailCheck::ReadScript(const std::wstring& path) {
    FILE* f = _wfopen(path.c_str(), L"rb");
    if (!f) {
        app::Log(L"mailcheck: cannot read %s", path.c_str());
        return false;
    }
    std::string all;
    char buf[4096];
    size_t n;
    while ((n = fread(buf, 1, sizeof(buf), f)) > 0)
        all.append(buf, n);
    fclose(f);
    size_t start = 0;
    while (start < all.size()) {
        const size_t newline = all.find('\n', start);
        size_t end = newline == std::string::npos ? all.size() : newline;
        if (end > start && all[end - 1] == '\r')
            end--;
        if (end > start && all[start] != '#')
            script_.push_back(all.substr(start, end - start));
        if (newline == std::string::npos)
            break;
        start = newline + 1;
    }
    return !script_.empty();
}

void MailCheck::LogTick() {
    const mailcheck::Flight& f = model_.flight();
    RECT rc;
    GetWindowRect(hwnd(), &rc);
    app::Log(L"mailcheck: tick=%d x=%d y=%d count=%d state=%d frame=%d speed=%d angle=%d shape=%d win=%ld,%ld,%ld,%ld",
             ticks_++, f.x, f.y, f.count, f.state, f.frame, f.speed, f.angle, shown_, rc.left, rc.top, rc.right, rc.bottom);
}

// A recorded flight (tests/golden/mailcheck_flights.txt), flown as fast as the window can follow it:
// C / A / T / R / K / E each leave one line of the log, and an F line - the seventeen bitmaps loaded -
// is accounted for by the A line after it, which is when the original loaded them.
void MailCheck::RunScript() {
    for (int n = 0; n < kScriptBatch && next_line_ < script_.size(); n++) {
        const std::string line = script_[next_line_++];
        switch (line[0]) {
        case 'C': {
            char name[64];
            int width = 0, height = 0, airframe = 0;
            if (sscanf(line.c_str(), "C %63s %d %d %d", name, &width, &height, &airframe) != 4)
                continue;
            model_.Start(airframe, 1, mailcheck::kIntervalDefault, width, height);   // its mailsave.dat: sound 1
            frames_.clear();                         // nothing is loaded until mail is found
            scaled_.clear();
            loaded_ = -1;
            shown_ = -1;
            ticks_ = 0;
            app::Log(L"mailcheck: case=%S screen=%dx%d airframe=%d shown=-1", name, width, height, airframe);
            break;
        }
        case 'F':
            break;                                  // the seventeen bitmaps: accounted for by the A line after it
        case 'A':
            Found(1);                                // told that mail was found: what the window does about it
            break;
        case 'R':
            app::Log(L"mailcheck: again");
            break;
        case 'K': {
            int id = 0;
            if (sscanf(line.c_str(), "K %d", &id) == 1) {
                model_.Command(id);
                app::Log(L"mailcheck: command=%d airframe=%d", id, model_.airframe());
            }
            break;
        }
        case 'T':
            model_.Tick();
            Step();
            LogTick();
            break;
        case 'E':
            // the tick the recording did not write: the one that took the plane off the screen's left
            if (model_.Tick()) {
                Step();
                app::Log(L"mailcheck: flight goes on x=%d", model_.flight().x);
            } else {
                Show(false);                         // (the original's window went back to (9999, 9999))
                app::Log(L"mailcheck: flight end x=%d", model_.flight().x);
            }
            break;
        default:
            break;
        }
    }
    if (next_line_ >= script_.size()) {
        KillTimerId(kFlightTimer);
        app::Log(L"mailcheck: script done: %d lines", static_cast<int>(script_.size()));
    }
}

void MailCheck::OnCreated() {
    set_section(L"mailcheck");
    // never in front on its own: a click on the plane must not take the focus from what the user is doing
    SetWindowLongPtr(hwnd(), GWL_EXSTYLE, GetWindowLongPtr(hwnd(), GWL_EXSTYLE) | WS_EX_NOACTIVATE);
    // nothing to see until mail is found (the original's window waited at (9999, 9999); this one is hidden)
    StartHidden();
    place_scale_ = app::scale();
    UpdateScreen();
    ReadPrefs();
    int airframe = ReadAirframe();

    // The screenshot harness: "--show frame=<airframe>:<slot>" shows that frame and does nothing else;
    // "--show script=<file>" flies recorded flights; "--show settings" opens the settings dialog and
    // leaves it open, "--show settings-modal" opens it as the menu does; "--show legacy=<file>" imports
    // a mailsave.dat; "--show soon" checks at once.
    const std::wstring& show = app::opt().show;
    if (show.compare(0, 6, L"frame=") == 0) {
        int kind = 0, slot = 0;
        if (swscanf(show.c_str(), L"frame=%d:%d", &kind, &slot) == 2 && (kind == 0 || kind == 1) && slot >= 0
            && slot < mailcheck::kFrames) {
            airframe = kind;
            held_ = slot;
        }
    } else if (show.compare(0, 7, L"script=") == 0) {
        scripted_ = ReadScript(show.substr(7));
    }
    model_.Start(airframe, prefs_.sound, prefs_.interval, screen_w_, screen_h_);
    if (held_ >= 0) {                                 // a frame held for a screenshot: on screen, at rest
        if (!LoadFrames())
            return;
        Resize(mailcheck::kWidth, mailcheck::kHeight);
        ShowFrame();
        POINT at = { app::S(16), app::S(16) };
        SetWindowPos(hwnd(), NULL, at.x, at.y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
        SetTopmost(true);
        Show(true);
        app::Log(L"mailcheck: held=%d airframe=%d scale=%d/%d", held_, model_.airframe(), place_scale_.num, place_scale_.den);
        return;
    }
    if (scripted_) {
        SetTimerMs(kFlightTimer, 1);
        return;
    }
    TrayAttach(Title());
    app::Log(L"mailcheck: start airframe=%d sound=%d interval=%d server=%s port=%d protocol=%d security=%d always=%d "
             L"screen=%dx%d scale=%d/%d", model_.airframe(), prefs_.sound, prefs_.interval, prefs_.host.c_str(),
             prefs_.port, prefs_.protocol, prefs_.security, prefs_.always ? 1 : 0, screen_w_, screen_h_, place_scale_.num,
             place_scale_.den);
    if (show.compare(0, 7, L"legacy=") == 0) {
        if (ImportLegacy(show.substr(7)))
            Arm(kFirstCheckMs);
    } else if (show == L"settings") {                 // the harness's copy: open, and left open to be seen
        mailcheck_settings::Prefs prefs = prefs_;
        std::wstring password;
        mailcheck_settings::Show(hwnd(), false, &prefs, !StoredPassword(prefs_).empty(), &password, this);
    } else if (show == L"settings-modal") {           // the harness again: as the menu opens it
        OpenSettings();
    } else if (!Configured() && app::opt().quit_after_ms == 0) {
        OpenSettings();                               // nothing set: the original opened it at start, as does this
    }
    if (Configured())
        Arm(show == L"soon" ? kSoonMs : kFirstCheckMs);
}

void MailCheck::OnScaleChanged() {
    if (frames_.empty())
        return;
    ScaleFrames();
    Resize(mailcheck::kWidth, mailcheck::kHeight);
    shown_ = -1;                                      // the same frame, at this size
    ShowFrame();
    Place();
}

void MailCheck::OnDisplayChange() {
    UpdateScreen();                                   // the next flight over whatever the screen is now
}

void MailCheck::OnTimer(int id) {
    if (id == kFlightTimer) {
        if (scripted_) {
            RunScript();
            return;
        }
        if (model_.Tick()) {
            Step();
            // (a test run accounts for every tick, as the recorded flights spell theirs)
            if (app::opt().quit_after_ms > 0)
                LogTick();
        } else {
            // off the screen's left: hidden until the next mail (the original's went back to (9999, 9999))
            KillTimerId(kFlightTimer);
            Show(false);
            app::Log(L"mailcheck: flight end x=%d", model_.flight().x);
            if (restart_model_)
                ApplyModelPrefs();
        }
        return;
    }
    if (id == kCheckTimer)
        Check();
}

void MailCheck::OnCommand(int id) {
    switch (id) {
        case mailcheck::kMenuSylph:
        case mailcheck::kMenuMaven:
            // as the original: nothing is loaded anew until mail is found
            model_.Command(id);
            app::Log(L"mailcheck: airframe=%d", model_.airframe());
            WritePrefs();
            break;
        case mailcheck::kMenuSettings:
            OpenSettings();
            break;
        case kMenuImport:
            PickLegacy();
            break;
        case mailcheck::kMenuExit:
            Close();                                  // the original's EXIT destroyed its own window
            break;
        default:
            break;                                    // an id it does not know: nothing happens
    }
}

// The original's menu - the airframe in a submenu with a radio mark on what is shown, SETTINGS, a bar,
// EXIT - with the remake's import of the 2003 settings above the bar.
void MailCheck::OnBuildMenu(HMENU menu, POINT /*screen*/) {
    HMENU airframe = CreatePopupMenu();
    AddItem(airframe, i18n::Tr(i18n::S_mascot_sylph), mailcheck::kMenuSylph, true, model_.airframe() == mailcheck::kSylph);
    AddItem(airframe, i18n::Tr(i18n::S_mascot_maven), mailcheck::kMenuMaven, true, model_.airframe() == mailcheck::kMaven);
    AppendMenuW(menu, MF_STRING | MF_POPUP, reinterpret_cast<UINT_PTR>(airframe), i18n::Tr(i18n::S_mascot_airframe));
    AddItem(menu, i18n::Tr(i18n::S_mail_settings), mailcheck::kMenuSettings, false, false);
    AddItem(menu, i18n::Tr(i18n::S_mail_import), kMenuImport, false, false);
    AppendMenuW(menu, MF_SEPARATOR, 0, NULL);
    AddItem(menu, i18n::Tr(i18n::S_common_exit), mailcheck::kMenuExit, false, false);
}

// The tray icon's right click opens the menu (the original's); a click or a double click on it, or
// Enter, opens the settings - the original's double click.
void MailCheck::OnTrayEvent(UINT event, int x, int y) {
    if (event == WM_CONTEXTMENU || event == WM_RBUTTONUP) {
        POINT at = { x, y };
        OnRightClick(at);
    } else if (event == NIN_SELECT || event == NIN_KEYSELECT || event == WM_LBUTTONDBLCLK) {
        OpenSettings();
    }
}

// A popup menu closes when its owner is in front and the user clicks elsewhere.  This window never
// takes the foreground by itself - so it is allowed to for the menu's sake only, and the window that
// was in front before gets its place back.
void MailCheck::OnRightClick(POINT screen) {
    const HWND before = GetForegroundWindow();
    SetWindowLongPtr(hwnd(), GWL_EXSTYLE, GetWindowLongPtr(hwnd(), GWL_EXSTYLE) & ~WS_EX_NOACTIVATE);
    PopupMenu(screen);
    SetWindowLongPtr(hwnd(), GWL_EXSTYLE, GetWindowLongPtr(hwnd(), GWL_EXSTYLE) | WS_EX_NOACTIVATE);
    if (before && before != hwnd() && IsWindow(before))
        SetForegroundWindow(before);
}

void MailCheck::OnDestroy() {
    if (!scripted_)
        WritePrefs();                                 // the airframe shown, as the original saved at exit
}

bool MailCheck::OnMessage(UINT msg, WPARAM /*wp*/, LPARAM /*lp*/, LRESULT* result) {
    if (msg == kCheckDone) {
        Checked();
        *result = 0;
        return true;
    }
    return false;
}

// ---- mailcheck_settings::Owner

bool MailCheck::Test(HWND dialog, UINT message, const mailcheck_settings::Prefs& prefs, const std::wstring& password) {
    if (asked_)
        return false;                                 // a test is out for a dialog already
    mailcheck::Endpoint endpoint;
    endpoint.host = prefs.host;
    endpoint.port = prefs.port;
    endpoint.protocol = prefs.protocol;
    endpoint.security = prefs.security;
    const std::wstring secret = password.empty() ? StoredPassword(prefs) : password;
    app::Log(L"settings test: server=%s port=%d protocol=%d security=%d password=%s", prefs.host.c_str(), prefs.port,
             prefs.protocol, prefs.security, secret.empty() ? L"none" : L"given");
    if (!checker_.Start(hwnd(), kCheckDone, endpoint, prefs.account, secret))
        return false;
    asked_ = dialog;
    asked_message_ = message;
    return true;
}

void MailCheck::Told(int* result, std::string* detail) {
    *result = checker_.result().result;
    *detail = checker_.result().detail;
}

bool MailCheck::Save(const mailcheck_settings::Prefs& prefs, const std::wstring& password, std::wstring* error) {
    // what was typed in the dialog, or else the password kept for the account as it was; where neither
    // is, nothing changes
    std::wstring secret = password.empty() ? StoredPassword(prefs_) : password;
    if (secret.empty()) {
        *error = i18n::Tr(i18n::S_mail_err_password);
        return false;
    }
    const std::wstring target = Target(prefs);
    if (!credstore::Save(target, prefs.account, secret)) {
        *error = i18n::Tr(i18n::S_mail_err_store);
        return false;
    }
    if (!SameAccount(prefs_, prefs)) {
        if (Configured())
            credstore::Forget(Target(prefs_));        // the account before: its password is not left behind
        last_count_ = -1;                             // another account: the first count flies, if there is mail
    }
    prefs_ = prefs;
    WritePrefs();
    failures_ = 0;
    last_error_ = 0;
    last_detail_.clear();
    ApplyModelPrefs();
    Arm(kFirstCheckMs);
    app::Log(L"mailcheck: saved server=%s port=%d protocol=%d security=%d interval=%d sound=%d always=%d", prefs_.host.c_str(),
             prefs_.port, prefs_.protocol, prefs_.security, prefs_.interval, prefs_.sound, prefs_.always ? 1 : 0);
    return true;
}

// ---- the 2003 mailsave.dat

void MailCheck::PickLegacy() {
    std::wstring filter = i18n::Tr(i18n::S_mail_import_files);
    filter.append(L" (*.dat)\0*.dat\0", 15);          // (a literal with a NUL in it would stop at the NUL)
    filter += i18n::Tr(i18n::S_calendar_import_all_files);
    filter.append(L" (*.*)\0*.*\0", 11);
    filter.push_back(L'\0');
    wchar_t file[MAX_PATH] = L"";
    OPENFILENAMEW ofn;
    memset(&ofn, 0, sizeof(ofn));
    ofn.lStructSize = sizeof(ofn);
    ofn.hwndOwner = hwnd();
    ofn.lpstrFilter = filter.c_str();
    ofn.lpstrTitle = i18n::Tr(i18n::S_mail_import_pick);
    ofn.lpstrFile = file;
    ofn.nMaxFile = MAX_PATH;
    ofn.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_HIDEREADONLY;
    if (!GetOpenFileNameW(&ofn))
        return;
    const bool ok = ImportLegacy(file);
    if (ok)
        Arm(kFirstCheckMs);
    // (a test run is told in the log only: no box waits for it on a private desktop)
    if (app::opt().quit_after_ms > 0)
        return;
    app::MessageDlg(hwnd(), i18n::Tr(ok ? i18n::S_mail_import_done : i18n::S_mail_import_failed),
                    i18n::Tr(i18n::S_mail_import_title), (ok ? MB_ICONINFORMATION : MB_ICONWARNING) | MB_OK);
}

// A mailsave.dat of the 2003 checker (396 bytes: server, account and password, each byte XOR 0xC0,
// then the interval, the sound and the airframe), taken over into yukikaze.ini and the Credential
// Manager - the password out of the clear, where the original had it.  The file itself is only read.
// The account was plain POP3 on port 110 then; it is taken over as POP3 over TLS, the way servers have
// it today.
bool MailCheck::ImportLegacy(const std::wstring& path) {
    FILE* f = _wfopen(path.c_str(), L"rb");
    if (!f) {
        app::Log(L"mailcheck: cannot read %s", path.c_str());
        return false;
    }
    unsigned char file[mailcheck::kLegacySize];
    const size_t size = fread(file, 1, sizeof(file), f);
    fclose(f);
    mailcheck::Legacy legacy;
    mailcheck::DecodeLegacy(file, static_cast<int>(size), &legacy);
    int server_length = 0, account_length = 0, password_length = 0;
    const unsigned char* server = mailcheck::LegacyString(legacy, 0, &server_length);
    const unsigned char* account = mailcheck::LegacyString(legacy, 1, &account_length);
    const unsigned char* password = mailcheck::LegacyString(legacy, 2, &password_length);
    mailcheck_settings::Prefs prefs;
    prefs.host = LegacyText(server, server_length);
    prefs.account = LegacyText(account, account_length);
    // a file that never was one says so where a server's name should be
    if (!Plain(prefs.host) || !Plain(prefs.account)) {
        app::Log(L"mailcheck: not a mailsave.dat of the 2003 checker: %s", path.c_str());
        return false;
    }
    prefs.protocol = mailcheck::kPop3;
    prefs.security = mailcheck::kImplicitTls;
    prefs.interval = mailcheck::IntervalInRange(legacy.interval()) ? legacy.interval() : mailcheck::kIntervalDefault;
    prefs.sound = legacy.sound() == 0 ? 0 : 1;
    const std::wstring secret = LegacyText(password, password_length);
    const bool kept = !secret.empty() && credstore::Save(Target(prefs), prefs.account, secret);
    if (Configured())
        credstore::Forget(Target(prefs_));            // the account set before: its password is not left behind
    prefs_ = prefs;
    model_.Command(legacy.airframe() == 0 ? mailcheck::kMenuSylph : mailcheck::kMenuMaven);
    WritePrefs();
    last_count_ = -1;
    ApplyModelPrefs();
    app::Log(L"mailcheck: imported server=%s interval=%d sound=%d airframe=%d password=%s from %s", prefs_.host.c_str(),
             prefs_.interval, prefs_.sound, model_.airframe(), kept ? L"kept" : L"not kept", path.c_str());
    return true;
}
