// The mail checker's logic, with no window in it: the fly-by - where the plane goes from mail being
// found to its leaving the screen's left, which of its 17 frames it shows, as recorded in
// tests/golden/mailcheck_flights.txt, mailcheck_trig.txt and mailcheck_timer.txt (its timer procedure
// and animation thread, instruction for instruction); the settings dialog's interval edit and the
// places it puts the dialog (mailcheck_dialog.txt); and the original's mailsave.dat, for importing.
#pragma once

namespace mailcheck {

enum { kWidth = 82, kHeight = 80, kFrames = 17, kTickMs = 40 };
enum { kSylph = 0, kMaven = 1 };                 // the two airframes
enum { kMenuSettings = 40001, kMenuExit = 40002, kMenuSylph = 40003, kMenuMaven = 40004 };   // the tray menu's ids
enum { kParkX = 9999, kParkY = 9999 };           // where the window waits between flights
enum { kIntervalMin = 1, kIntervalMax = 60, kIntervalDefault = 30 };     // minutes
enum { kBoxNone = 0, kBoxConnection = 1, kBoxSettings = 2, kBoxSystem = 3 };   // what an error was called

struct Point {
    int x, y;
};

// The original's bitmap of a frame: 104..120 for Mave, 123..139 for the Super Sylph.
int FrameId(int airframe, int frame);

// The step the animation thread takes with a speed and a heading in degrees, as its own arithmetic
// rounds it (cosine and sine of the heading times a float pi / 180, each product cut towards zero).
void StepMath(int speed, int angle, int* dx, int* dy);

// How long the timer waits between two checks: the interval in minutes, as a 32-bit count of
// milliseconds (the original never looked at what came out of an odd interval).
unsigned TimerPeriod(int minutes);

// What one check's result made the timer procedure do.  (The remake reports an error without a modal
// box and keeps its timer armed: stop_timer and rearm are the original's, which stopped the timer and
// armed it again once the box was dismissed.)
struct Outcome {
    int count;                // the messages counted, as the original kept it: at most 99
    bool stop_timer;          // KillTimer
    int box;                  // kBox*: the message box shown
    bool reload;              // the seventeen bitmaps were loaded again
    int region;               // the frame whose region the window was cut to at once (-1 = it was not)
    bool placed;              // the window was put at (x, y), top-most
    int x, y;
    bool start_thread;        // a flight began (the plane was not flying); otherwise a flying plane
                              // starts over where the window was put
    int sound;                // wave\mail<n>.wav (-1 = none)
    bool rearm;               // the timer was armed again, with `period` milliseconds
    unsigned period;
    Outcome() : count(0), stop_timer(false), box(kBoxNone), reload(false), region(-1), placed(false), x(0), y(0),
                start_thread(false), sound(-1), rearm(false), period(0) {}
};

// Everything the thread kept in globals about the flight
struct Flight {
    int x, y;                 // the window's place
    int count;
    int state;                // 0..3 the straight flight and the small animation where it stops, 5..7 the
                              // dive and the loop, 8 the run out to the left
    int frame;                // 0..16: the frame shown
    int speed;                // pixels a tick
    int angle;                // degrees
    int stop;                 // where the straight flight ends: CX - CX / 6
    int limit;                // where the dive ends: (CX - 82) / 2
};

class Model {
public:
    Model();
    // A mail checker whose mailsave.dat says airframe `airframe`, sound `sound` and an interval of
    // `interval` minutes, on a screen of `screen_w` x `screen_h` pixels: nothing loaded, no flight.
    void Start(int airframe, int sound, int interval, int screen_w, int screen_h);
    // A tray menu entry: kMenuSylph / kMenuMaven switch the airframe (-> true: the window saves the
    // settings); any other id (kMenuSettings and kMenuExit included) is the window's business.
    bool Command(int menu_id);
    // The timer procedure on a check's result: the number of messages counted, negative when
    // something went wrong (-2 no connection to the host, -5 .. -7 the server refused, the rest system
    // errors); `flying`: the plane of the check before is still in the air.
    Outcome Check(int result, bool flying);
    // One 40 ms tick of the animation thread; -> false once the plane is off the screen's left (the
    // window goes back to its parking place).
    bool Tick();
    // The screen changed size under it.
    void SetScreen(int screen_w, int screen_h) { screen_w_ = screen_w; screen_h_ = screen_h; }

    int airframe() const { return airframe_; }
    int sound() const { return sound_; }
    int interval() const { return interval_; }
    // The airframe the bitmaps loaded are of (-1 = none), and the bitmaps, by frame (0 where none was loaded).
    int shown() const { return shown_; }
    const int* frames() const { return frames_; }
    const Flight& flight() const { return f_; }
    bool flying() const { return flying_; }
    int screen_w() const { return screen_w_; }
    int screen_h() const { return screen_h_; }

private:
    int airframe_, sound_, interval_;
    int screen_w_, screen_h_;
    int shown_;
    int frames_[kFrames];
    Flight f_;
    bool flying_;
};

// ---- the settings dialog's interval edit

// The original's CRT atoi(): blanks, a sign, digits - and nothing of what follows them.
int ParseInterval(const char* text);
inline bool IntervalInRange(int value) { return value >= kIntervalMin && value <= kIntervalMax; }
// The spin button's UDN_DELTAPOS with the edit showing `text`: atoi(text) - delta; under 1 it is 60,
// over 60 it is 1.
int SpinValue(const char* text, int delta);
// The text an out-of-range interval is replaced with: the last one the spin agreed to, as "%2d"
// (`out`: room for a dozen characters).
void IntervalText(int value, char* out);

// ---- the places

// Where WM_INITDIALOG puts the settings dialog on a screen of `screen_w` x `screen_h`: x and y as
// yukikaze.ini has them (has[i] / value[i]: x, y, desktopx, desktopy) when desktopx and desktopy are
// that screen; the middle of the screen otherwise (and whenever they are not there).
Point DialogPosition(int screen_w, int screen_h, const bool* has, const int* value);
// What closing the dialog writes to yukikaze.ini: its place, and the screen it was on ("%d" each:
// x, y, desktopx, desktopy).
void PositionEntries(int left, int top, int screen_w, int screen_h, char (*out)[16]);

// ---- the original's mailsave.dat (396 bytes: server, account, password each byte XOR 0xC0, then
// interval, sound, airframe) - what the original made of the file it found, so that a mailsave.dat
// kept from 2003 can be imported

enum { kLegacySize = 396, kLegacyStrings = 384 };

// What the original held after reading a mailsave.dat: its three strings and its three numbers in one
// row, as in its memory - so a string whose field has no end runs on into what follows it.
struct Legacy {
    unsigned char block[kLegacySize];      // the strings after the XOR; then the numbers, little-endian
    int interval() const { return Int(384); }
    int sound() const { return Int(388); }
    int airframe() const { return Int(392); }

private:
    int Int(int at) const {
        return static_cast<int>(static_cast<unsigned>(block[at]) | static_cast<unsigned>(block[at + 1]) << 8 |
                                static_cast<unsigned>(block[at + 2]) << 16 | static_cast<unsigned>(block[at + 3]) << 24);
    }
};

// `size` bytes of a mailsave.dat (shorter: the rest is what a fresh program had there, zeros).
void DecodeLegacy(const unsigned char* file, int size, Legacy* out);
// One of the three strings of a decoded block (0 server, 1 account, 2 password): the bytes up to the
// first NUL - which, when a field has no end, lie in what follows it, as far as the block goes.
const unsigned char* LegacyString(const Legacy& block, int field, int* length);

}  // namespace mailcheck
