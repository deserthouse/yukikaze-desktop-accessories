// Compares the mail checker's logic (mailcheck_model) with the vectors recorded from the original
// MAILCHECK.EXE: the bitmap of every frame, both airframes; its step arithmetic for every speed and
// heading it can fly with; twenty flights tick for tick - every global, and what each step did to its
// window; what the timer procedure does with a check's result; the settings dialog's interval edit, the
// places the dialog goes to, and the original's mailsave.dat both ways.
// Exit code = number of mismatches (and malformed lines).
//     mailcheck_golden_runner.exe tests/golden/mailcheck_frames.txt tests/golden/mailcheck_trig.txt
//                              tests/golden/mailcheck_flights.txt tests/golden/mailcheck_timer.txt
//                              tests/golden/mailcheck_dialog.txt
#include "../src/accessories/mailcheck_model.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace {

int bad = 0, checked = 0;
int frame_ids = 0, steps = 0, flights = 0, bitmaps = 0, arrivals = 0, ticks = 0, decisions = 0, regions = 0, others = 0;
int spins = 0, edits = 0, positions = 0, entries = 0, saves = 0, loads = 0;
char flight[64] = "";
int tick_index = 0;
const int kText = 512;

void miss(const char* what, const char* detail) {
    checked++;
    if (bad < 25)
        printf("MISMATCH %s: %s\n", what, detail);
    bad++;
}

void pass() { checked++; }

// Splits a line at spaces -> tokens; -> how many.
int split(char* line, char** token, int max) {
    int n = 0;
    for (char* p = strtok(line, " \r\n"); p && n < max; p = strtok(NULL, " \r\n"))
        token[n++] = p;
    return n;
}

int hex_digit(char c) {
    return c >= '0' && c <= '9' ? c - '0' : (c >= 'a' && c <= 'f' ? c - 'a' + 10 : (c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1));
}

// "-" (there are no bytes), or "abc\xNNdef" -> bytes; false when malformed or longer than `max`.
bool unescape(const char* text, unsigned char* out, int max, int* length) {
    int n = 0;
    if (strcmp(text, "-") == 0) {
        *length = 0;
        return true;
    }
    for (int i = 0; text[i];) {
        if (text[i] == '\\') {
            const int hi = hex_digit(text[i + 1] == 'x' ? text[i + 2] : -1), lo = hex_digit(text[i + 3]);
            if (hi < 0 || lo < 0)
                return false;
            out[n++] = static_cast<unsigned char>(hi * 16 + lo);
            i += 4;
        } else {
            out[n++] = static_cast<unsigned char>(text[i++]);
        }
        if (n > max)
            return false;
    }
    *length = n;
    return true;
}

// "0a1f..." -> bytes (an even number of digits); -> how many, -1 when malformed or longer than `max`.
int read_hex(const char* text, unsigned char* out, int max) {
    int n = 0;
    for (int i = 0; text[i]; i += 2) {
        const int hi = hex_digit(text[i]), lo = hex_digit(text[i + 1]);
        if (hi < 0 || lo < 0 || n >= max)
            return -1;
        out[n++] = static_cast<unsigned char>(hi * 16 + lo);
    }
    return n;
}

// "x,y"
bool read_pair(const char* text, int* a, int* b) {
    char* end;
    *a = static_cast<int>(strtol(text, &end, 10));
    if (*end != ',')
        return false;
    *b = static_cast<int>(strtol(end + 1, &end, 10));
    return *end == 0;
}

// Is one of a decoded block's strings what the line says?  (bytes / scratch: room for kText)
bool same_string(const mailcheck::Legacy& block, int field, const char* want, unsigned char* bytes, char* note) {
    int want_len = 0, got_len = 0;
    if (!unescape(want, bytes, kText, &want_len)) {
        sprintf(note, "field %d: a string the line writes oddly", field);
        return false;
    }
    const unsigned char* got = mailcheck::LegacyString(block, field, &got_len);
    if (got_len != want_len || memcmp(got, bytes, static_cast<size_t>(got_len)) != 0) {
        sprintf(note, "field %d: got %d bytes, want %d (first bytes %02x / %02x)", field, got_len, want_len,
                got_len ? got[0] : 0, want_len ? bytes[0] : 0);
        return false;
    }
    return true;
}

// "A region x,y thread sound": what a check that found mail did, against the model's outcome.
void check_arrival(const mailcheck::Outcome& o, char** t, int n, const char* where) {
    arrivals++;
    if (n != 4) {
        miss("A line", "malformed");
        return;
    }
    const int want_region = strcmp(t[0], "-") == 0 ? -1 : atoi(t[0]);
    const bool want_placed = strcmp(t[1], "-") != 0;
    const int want_sound = strcmp(t[3], "-") == 0 ? -1 : atoi(t[3]);
    const char* thread = o.start_thread ? "new" : (o.placed ? "run" : "-");
    char placed[32];
    sprintf(placed, "%d,%d", o.x, o.y);
    char detail[240];
    sprintf(detail, "%s: got region %d, %s, %s, sound %d; want %s %s %s %s", where, o.region, o.placed ? placed : "-",
            thread, o.sound, t[0], t[1], t[2], t[3]);
    if (o.region != want_region || o.placed != want_placed || (o.placed && strcmp(placed, t[1]) != 0) ||
        strcmp(thread, t[2]) != 0 || o.sound != want_sound)
        miss("arrival", detail);
    else
        pass();
}

// "F ids": the seventeen bitmaps loaded, against the model's.
void check_bitmaps(const mailcheck::Model& model, char** t, int n, const char* where) {
    bitmaps++;
    if (n != mailcheck::kFrames) {
        miss("F line", "malformed");
        return;
    }
    for (int i = 0; i < mailcheck::kFrames; i++) {
        const int want = strcmp(t[i], "-") == 0 ? 0 : atoi(t[i]);
        if (want != model.frames()[i]) {
            char detail[160];
            sprintf(detail, "%s: bitmap %d: got %d, want %s", where, i, model.frames()[i], t[i]);
            miss("bitmaps", detail);
            return;
        }
    }
    pass();
}

// "T = x y count state frame speed angle shape x,y": one tick of the flight, against the model after its tick.
void check_tick(const mailcheck::Model& model, char** t, int n) {
    ticks++;
    if (n != 10 || strcmp(t[0], "=") != 0) {
        miss("T line", "malformed");
        return;
    }
    const mailcheck::Flight& f = model.flight();
    const int got[8] = { f.x, f.y, f.count, f.state, f.frame, f.speed, f.angle, f.frame };   // shape = the frame
    static const char* const names[8] = { "x", "y", "count", "state", "frame", "speed", "angle", "shape" };
    char detail[1024], * at = detail;
    bool same = true;
    at += sprintf(at, "%s tick %d:", flight, tick_index);
    for (int i = 0; i < 8; i++) {
        at += sprintf(at, " %s=%d/%s", names[i], got[i], t[i + 1]);
        same = same && got[i] == atoi(t[i + 1]);
    }
    int wx, wy;
    const bool read = read_pair(t[9], &wx, &wy) != 0;
    at += sprintf(at, " window=%d,%d/%s", f.x, f.y, t[9]);
    if (!same || !read || wx != f.x || wy != f.y)
        miss("tick", detail);
    else
        pass();
}

// "D result running airframe shown = kill box frames region x,y thread sound timer shown": the timer
// procedure's decision; the line also says what the window was like before the check.
void check_decision(mailcheck::Model& model, char** t, int n) {
    decisions++;
    if (n < 14 || strcmp(t[4], "=") != 0) {
        miss("D line", "malformed");
        return;
    }
    const int airframe = atoi(t[2]), shown = atoi(t[3]), running = atoi(t[1]);
    char detail[400];
    if (model.airframe() != airframe || model.shown() != shown || model.flying() != (running != 0)) {
        sprintf(detail, "before a check of %s: the model's window is airframe %d, shown %d, flying %d; the line says %s, %s, %s",
                t[0], model.airframe(), model.shown(), model.flying() ? 1 : 0, t[2], t[3], t[1]);
        miss("the window before the check", detail);
        return;
    }
    const mailcheck::Outcome o = model.Check(atoi(t[0]), model.flying());
    const int result = atoi(t[0]);
    int at;
    bool same = o.count == (result > 99 ? 99 : result) && (o.stop_timer ? 1 : 0) == atoi(t[5]) && o.box == atoi(t[6]);
    if (strcmp(t[7], "-") == 0) {                       // no bitmaps were loaded
        same = same && !o.reload;
        at = 8;
    } else {                                            // the seventeen that were
        if (n < 24) {
            miss("D line", "malformed");
            return;
        }
        for (int i = 0; i < mailcheck::kFrames; i++)
            same = same && o.reload && model.frames()[i] == atoi(t[7 + i]);
        at = 24;
    }
    if (n != at + 6) {
        miss("D line", "malformed");
        return;
    }
    char region[16], placed[32], sound[16], period[16];
    sprintf(region, "%d", o.region);
    sprintf(placed, "%d,%d", o.x, o.y);
    sprintf(sound, "%d", o.sound);
    sprintf(period, "%d", static_cast<int>(o.period));
    const char* thread = o.start_thread ? "new" : (o.placed ? "run" : "-");
    same = same && strcmp(o.region < 0 ? "-" : region, t[at]) == 0 &&
           strcmp(o.placed ? placed : "-", t[at + 1]) == 0 && strcmp(thread, t[at + 2]) == 0 &&
           strcmp(o.sound < 0 ? "-" : sound, t[at + 3]) == 0 && strcmp(o.rearm ? period : "-", t[at + 4]) == 0 &&
           model.shown() == atoi(t[at + 5]);
    sprintf(detail, "result %s: got count %d, stop %d, box %d, reload %d, %s, %s, %s, sound %s, rearm %s, shown %d; "
                    "want stop %s box %s %s %s %s %s %s %s", t[0], o.count, o.stop_timer ? 1 : 0, o.box,
            o.reload ? 1 : 0, o.region < 0 ? "-" : region, o.placed ? placed : "-", thread,
            o.sound < 0 ? "-" : sound, o.rearm ? period : "-", model.shown(), t[5], t[6], t[at], t[at + 1],
            t[at + 2], t[at + 3], t[at + 4], t[at + 5]);
    if (!same)
        miss("decision", detail);
    else
        pass();
}

// A mailsave.dat as the line writes it (hex at token `hex_at`), decoded: are its strings - the line's
// tokens `fields`[0..2] - and numbers what the line says?  `want[4]`: interval, sound, airframe, timer.
void check_block(char** t, int hex_at, char** fields, const int* want, const char* what, bool saving) {
    mailcheck::Legacy block;
    unsigned char bytes[kText + 1];
    char detail[400] = "";
    const int size = read_hex(t[hex_at], bytes, kText);
    bool same = size >= 0;                             // a short file is as the original read it: the rest stays
    if (!same)
        sprintf(detail, "%s: the block is written oddly", what);
    mailcheck::DecodeLegacy(bytes, same ? size : 0, &block);
    for (int i = 0; same && i < 3; i++) {
        char note[160];
        if (!same_string(block, i, fields[i], bytes, note)) {
            sprintf(detail, "%s: %s", what, note);
            same = false;
        }
    }
    const int got[4] = { block.interval(), block.sound(), block.airframe(),
                         static_cast<int>(mailcheck::TimerPeriod(block.interval())) };
    for (int i = 0; i < 4; i++)
        same = same && got[i] == want[i];
    if (!same) {
        if (!detail[0])
            sprintf(detail, "%s: got interval %d, sound %d, airframe %d, timer %d; want %d %d %d %d", what, got[0],
                    got[1], got[2], got[3], want[0], want[1], want[2], want[3]);
        miss(what, detail);
    } else {
        pass();
    }
    if (saving)
        saves++;
    else
        loads++;
}

// A mail checker as a "C" line starts it; -> false (and a mismatch) unless nothing is loaded and no
// plane is in the air afterwards.
bool start(mailcheck::Model& model, int airframe, int sound, int interval, int screen_w, int screen_h) {
    model.Start(airframe, sound, interval, screen_w, screen_h);
    bool fresh = model.shown() == -1 && !model.flying();
    for (int i = 0; i < mailcheck::kFrames; i++)
        fresh = fresh && model.frames()[i] == 0;
    if (!fresh)
        miss("C line", "something is loaded, or flying, right after the window was made");
    return fresh;
}

}  // namespace

int main(int argc, char** argv) {
    setvbuf(stdout, NULL, _IONBF, 0);                  // what was found shows even if a later line crashes
    if (argc != 6) {
        printf("usage: mailcheck_golden_runner.exe <mailcheck_frames.txt> <mailcheck_trig.txt> <mailcheck_flights.txt> "
               "<mailcheck_timer.txt> <mailcheck_dialog.txt>\n");
        return 2;
    }
    static char line[8192];
    char* token[64];
    unsigned char bytes[kText + 1];
    mailcheck::Model model;
    mailcheck::Outcome outcome;
    FILE* f;

    // ---- the frames
    f = fopen(argv[1], "r");
    if (!f) {
        printf("cannot open %s\n", argv[1]);
        return 2;
    }
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n' || line[0] == 0)
            continue;
        const int n = split(line, token, 64);
        if (n == 0)
            continue;
        if (token[0][0] == 'R') {
            regions++;                                   // the window regions belong to the screenshot harness
        } else if (token[0][0] == 'F' && n == 4) {
            frame_ids++;
            const int got = mailcheck::FrameId(atoi(token[1]), atoi(token[2]));
            char detail[120];
            sprintf(detail, "airframe %s frame %s: got %d, want %s", token[1], token[2], got, token[3]);
            if (got != atoi(token[3]))
                miss("frame id", detail);
            else
                pass();
        } else {
            miss("frames line", token[0]);
        }
    }
    fclose(f);

    // ---- the step arithmetic
    f = fopen(argv[2], "r");
    if (!f) {
        printf("cannot open %s\n", argv[2]);
        return 2;
    }
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n' || line[0] == 0)
            continue;
        const int n = split(line, token, 64);
        if (n == 0)
            continue;
        if (token[0][0] != 'G' || n != 6 || strcmp(token[3], "=") != 0) {
            miss("trig line", token[0]);
            continue;
        }
        steps++;
        int dx, dy;
        mailcheck::StepMath(atoi(token[1]), atoi(token[2]), &dx, &dy);
        char detail[120];
        sprintf(detail, "speed %s angle %s: got %d %d, want %s %s", token[1], token[2], dx, dy, token[4], token[5]);
        if (dx != atoi(token[4]) || dy != atoi(token[5]))
            miss("step arithmetic", detail);
        else
            pass();
    }
    fclose(f);

    // ---- the flights
    f = fopen(argv[3], "r");
    if (!f) {
        printf("cannot open %s\n", argv[3]);
        return 2;
    }
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n' || line[0] == 0)
            continue;
        const int n = split(line, token, 64);
        if (n == 0)
            continue;
        switch (token[0][0]) {
            case 'C':
                if (n != 5) {
                    miss("C line", "malformed");
                    break;
                }
                strncpy(flight, token[1], sizeof(flight) - 1);
                flight[sizeof(flight) - 1] = 0;
                tick_index = 0;
                flights++;
                if (start(model, atoi(token[4]), 1, 10, atoi(token[2]), atoi(token[3])))   // as the recording made it
                    pass();
                outcome = model.Check(1, false);                                      // mail was found
                break;
            case 'F':
                check_bitmaps(model, token + 1, n - 1, flight);
                break;
            case 'A':
                check_arrival(outcome, token + 1, n - 1, flight);
                break;
            case 'K':
                if (n != 2 || !model.Command(atoi(token[1])))
                    miss("K line", "the entry did not switch the airframe");
                else
                    pass();
                break;
            case 'R':
                if (!model.flying()) {
                    miss("R line", "the model's plane is not in the air");
                    break;
                }
                outcome = model.Check(1, true);            // mail found once more while it is flying
                break;
            case 'T':
                if (!model.Tick()) {
                    miss("T line", "the model's plane has already left");
                    break;
                }
                check_tick(model, token + 1, n - 1);
                tick_index++;
                break;
            case 'E':
                if (n != 2 || strcmp(token[1], "left") != 0 || model.Tick() || model.flying())
                    miss("E line", "the model's plane did not leave the screen's left here");
                else
                    pass();
                break;
            default:
                miss("flights line", token[0]);
                break;
        }
    }
    fclose(f);

    // ---- the timer procedure's decisions
    f = fopen(argv[4], "r");
    if (!f) {
        printf("cannot open %s\n", argv[4]);
        return 2;
    }
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n' || line[0] == 0)
            continue;
        const int n = split(line, token, 64);
        if (n == 0)
            continue;
        if (token[0][0] == 'C' && n == 4) {
            if (start(model, atoi(token[1]), atoi(token[2]), atoi(token[3]), 1920, 1080))
                pass();
        } else if (token[0][0] == 'K' && n == 2) {
            if (!model.Command(atoi(token[1])))
                miss("K line", "the entry did not switch the airframe");
            else
                pass();
        } else if (token[0][0] == 'D') {
            check_decision(model, token + 1, n - 1);
        } else {
            miss("timer line", token[0]);
        }
    }
    fclose(f);

    // ---- the settings dialog and mailsave.dat
    f = fopen(argv[5], "r");
    if (!f) {
        printf("cannot open %s\n", argv[5]);
        return 2;
    }
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n' || line[0] == 0)
            continue;
        const int n = split(line, token, 64);
        if (n == 0)
            continue;
        char detail[400];
        switch (token[0][0]) {
            case 'P': {                                   // "P sw sh x y desktopx desktopy = px py"
                positions++;
                if (n != 10 || strcmp(token[7], "=") != 0) {
                    miss("P line", "malformed");
                    break;
                }
                bool has[4];
                int value[4];
                for (int i = 0; i < 4; i++) {
                    has[i] = strcmp(token[3 + i], "-") != 0;
                    value[i] = has[i] ? atoi(token[3 + i]) : 0;
                }
                const mailcheck::Point got = mailcheck::DialogPosition(atoi(token[1]), atoi(token[2]), has, value);
                sprintf(detail, "screen %s x %s, ini %s %s %s %s: got %d,%d, want %s,%s", token[1], token[2], token[3],
                        token[4], token[5], token[6], got.x, got.y, token[8], token[9]);
                if (got.x != atoi(token[8]) || got.y != atoi(token[9]))
                    miss("dialog position", detail);
                else
                    pass();
                break;
            }
            case 'S': {                                   // "S text pos delta = value"
                spins++;
                int text_len = 0;
                if (n != 6 || strcmp(token[4], "=") != 0 || !unescape(token[1], bytes, kText, &text_len)) {
                    miss("S line", "malformed");
                    break;
                }
                bytes[text_len] = 0;
                const int got = mailcheck::SpinValue(reinterpret_cast<const char*>(bytes), atoi(token[3]));
                sprintf(detail, "text %s, delta %s: got %d, want %s", token[1], token[3], got, token[5]);
                if (got != atoi(token[5]))
                    miss("spin", detail);
                else
                    pass();
                break;
            }
            case 'E': {                                   // "E text value = box restored"
                edits++;
                int text_len = 0;
                if (n != 6 || strcmp(token[3], "=") != 0 || !unescape(token[1], bytes, kText, &text_len)) {
                    miss("E line", "malformed");
                    break;
                }
                bytes[text_len] = 0;
                // out of range: asked for, and the text put back as the last one the spin agreed to
                const bool ask = !mailcheck::IntervalInRange(mailcheck::ParseInterval(reinterpret_cast<const char*>(bytes)));
                char restored[16];
                mailcheck::IntervalText(atoi(token[2]), restored);
                int want_len = 0;
                unsigned char want[kText + 1];
                const bool same = (ask ? 1 : 0) == atoi(token[4]) &&
                    (ask ? unescape(token[5], want, kText, &want_len) && want_len == static_cast<int>(strlen(restored)) &&
                               memcmp(want, restored, static_cast<size_t>(want_len)) == 0
                         : strcmp(token[5], "-") == 0);
                char detail[400];
                sprintf(detail, "text %s, spin value %s: got box %d, restored \"%s\"; want %s \"%s\"", token[1],
                        token[2], ask ? 1 : 0, restored, token[4], token[5]);
                if (!same)
                    miss("interval edit", detail);
                else
                    pass();
                break;
            }
            case 'C': {                                   // "C left top right bottom sw sh = x y desktopx desktopy"
                entries++;
                if (n != 12 || strcmp(token[7], "=") != 0) {
                    miss("C line", "malformed");
                    break;
                }
                char got[4][16];
                mailcheck::PositionEntries(atoi(token[1]), atoi(token[2]), atoi(token[5]), atoi(token[6]), got);
                sprintf(detail, "rect %s %s on %s x %s: got %s %s %s %s, want %s %s %s %s", token[1], token[2], token[5],
                        token[6], got[0], got[1], got[2], got[3], token[8], token[9], token[10], token[11]);
                if (strcmp(got[0], token[8]) || strcmp(got[1], token[9]) || strcmp(got[2], token[10]) ||
                    strcmp(got[3], token[11]))
                    miss("position entries", detail);
                else
                    pass();
                break;
            }
            case 'O': {                                   // "O server account password interval combo = hex timer"
                int text_len = 0;
                if (n != 9 || strcmp(token[6], "=") != 0 || !unescape(token[4], bytes, kText, &text_len)) {
                    miss("O line", "malformed");
                    break;
                }
                bytes[text_len] = 0;
                const int want[4] = { mailcheck::ParseInterval(reinterpret_cast<const char*>(bytes)), atoi(token[5]), 0,
                                      atoi(token[8]) };
                check_block(token, 7, token + 1, want, "what OK saved", true);
                break;
            }
            case 'L': {                                   // "L hex = server account password interval sound airframe timer"
                if (n != 10 || strcmp(token[2], "=") != 0) {
                    miss("L line", "malformed");
                    break;
                }
                const int want[4] = { atoi(token[6]), atoi(token[7]), atoi(token[8]), atoi(token[9]) };
                check_block(token, 1, token + 3, want, "what WM_CREATE made of a file", false);
                break;
            }
            case 'I':                                   // what the dialog opens with, the sound test: the window's
            case 'B':
                others++;
                break;
            default:
                miss("dialog line", token[0]);
                break;
        }
    }
    fclose(f);

    printf("mailcheck golden vectors: %d frame ids, %d steps, %d flights, %d bitmaps, %d arrivals, %d ticks, "
           "%d decisions, %d spins, %d interval edits, %d dialog positions, %d position entries, %d saved "
           "blocks, %d loaded blocks, %d checks, %d mismatch(es); %d region lines and %d dialog lines are "
           "the window's\n", frame_ids, steps, flights, bitmaps, arrivals, ticks, decisions, spins, edits, positions,
           entries, saves, loads, checked, bad, regions, others);
    return bad;
}
