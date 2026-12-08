// Process-wide state of one accessory process: command line, DPI scale, clock, folders, logging.
#pragma once
#include "../win_compat.h"
#include "i18n.h"

// logical (96-dpi) -> physical pixel ratio, always reduced (120 dpi = 5/4)
struct Scale {
    int num;
    int den;
};

namespace app {

enum AppInit { AppInitOk = 0, AppInitBadArgs = 2, AppInitAlreadyRunning = 3 };

struct Options {
    std::wstring accessory;        // launcher | analog0..3 | digital0..3 | calendar1/2 | calculator1/2 | photostand1/2 | mascot | mailcheck
    std::wstring lang;             // "", "ja", "zh", "en"
    Scale scale;                   // {0,0} = derive from the window's DPI
    std::wstring settings_dir;     // override (tests)
    bool fixed_time;
    SYSTEMTIME time_value;
    int fixed_frame;               // >= 0: freeze animations on this frame (screenshot harness)
    int pos_x, pos_y;              // INT_MIN = use the saved/default position
    std::wstring show;             // module-defined startup state for the screenshot harness
    int quit_after_ms;             // 0 = run until closed
    bool log;
    std::wstring desktop;          // test harness: private desktop this process must join
    bool tray;                     // test harness: create the tray icon although --quit-after is set
    std::wstring dump;             // test harness: file receiving every composed frame (YKD1, premultiplied BGRA)
    Options() : fixed_time(false), fixed_frame(-1), pos_x(INT_MIN), pos_y(INT_MIN), quit_after_ms(0), log(false), tray(false) {
        memset(&time_value, 0, sizeof(time_value));
        scale.num = 0;
        scale.den = 0;
    }
};

// The very first thing WinMain does: with --desktop NAME the thread is moved to that (private) desktop
// before any window could appear on the user's.  Fails hard: an unusable name ends the process.
void JoinDesktop();

AppInit Init(HINSTANCE inst, Options* opt);
HINSTANCE inst();
const Options& opt();

const Scale& scale();
void set_scale(const Scale& s);
Scale ScaleFromDpi(UINT dpi);
int S(int v);                                      // scale one logical length
inline SIZE S(SIZE v) { SIZE r = { MulDiv(v.cx, scale().num, scale().den), MulDiv(v.cy, scale().num, scale().den) }; return r; }
inline POINT S(POINT v) { POINT r = { MulDiv(v.x, scale().num, scale().den), MulDiv(v.y, scale().num, scale().den) }; return r; }
inline RECT S(RECT v) { RECT r = { S(v.left), S(v.top), S(v.right), S(v.bottom) }; return r; }
POINT ToLogical(POINT physical);                     // client pixels -> logical pixels (hit testing); S() undone

SYSTEMTIME now();                                  // honours a fixed test time
void AddSeconds(SYSTEMTIME* t, int seconds);       // calendar-safe second arithmetic
uint64_t millis();                                 // monotonic milliseconds
bool clock_fixed();                                // true while --time pins the clock

std::wstring exe_dir();
void Log(const wchar_t* fmt, ...);
int MsgBox(HWND owner, i18n::StrId text, i18n::StrId caption, UINT type);

}  // namespace app
