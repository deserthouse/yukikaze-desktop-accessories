// Compares the mascot's flight (mascot_model) with the vectors recorded from the original MASCOT.EXE:
// the frame of every heading sector and of every slot; tick for tick of twelve recorded flights - every
// global of the flight, bit for bit, and what each tick did to its window; and the original's three
// helpers (its "within" test, its test of a turn, its step) called directly around their boundaries.
// Exit code = number of mismatches (and malformed lines).
//     mascot_golden_runner.exe tests/golden/mascot_frames.txt tests/golden/mascot_ticks.txt \
//                              tests/golden/mascot_steps.txt
#include "../src/accessories/mascot_model.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace {

int bad = 0, checked = 0, sectors = 0, frames = 0, flights = 0, ticks = 0, withins = 0, besides = 0, steps = 0;
char flight[64] = "";
int tick_index = 0;

void miss(const char* what, const char* detail) {
    checked++;
    if (bad < 25)
        printf("MISMATCH %s: %s\n", what, detail);
    bad++;
}

// Splits a line at spaces -> tokens; -> how many.
int split(char* line, char** token, int max) {
    int n = 0;
    for (char* p = strtok(line, " \r\n"); p && n < max; p = strtok(NULL, " \r\n"))
        token[n++] = p;
    return n;
}

// "l,t,r,b"
bool read_rect(const char* text, mascot::Rect* r) {
    int v[4];
    char* p = const_cast<char*>(text);
    for (int i = 0; i < 4; i++) {
        v[i] = static_cast<int>(strtol(p, &p, 10));
        if (i < 3 && *p++ != ',')
            return false;
    }
    if (*p != 0)
        return false;
    r->left = v[0];
    r->top = v[1];
    r->right = v[2];
    r->bottom = v[3];
    return true;
}

unsigned float_bits(float f) {
    unsigned bits;
    memcpy(&bits, &f, sizeof(bits));
    return bits;
}

// "S sector dir bank": the frame of that heading sector, asked at its middle.
void check_sector(char** t, int n) {
    if (n != 3) {
        miss("S line", "malformed");
        return;
    }
    const int sector = atoi(t[0]);
    if (sector < 0 || sector > 11) {
        miss("S line", "no such sector");
        return;
    }
    int direction = -1, bank = -1;
    mascot::HeadingFrame(static_cast<float>((15.0 + 30.0 * sector) * 0.017453292519943295), &direction, &bank);
    char detail[120];
    sprintf(detail, "sector %d: got %d,%d, want %s,%s", sector, direction, bank, t[1], t[2]);
    if (direction != atoi(t[1]) || bank != atoi(t[2]))
        miss("heading sector", detail);
    else
        checked++;
    sectors++;
}

// "F kind slot id": the bitmap the original loads for a slot.
void check_frame(char** t, int n) {
    if (n != 3) {
        miss("F line", "malformed");
        return;
    }
    const int got = mascot::FrameId(atoi(t[0]), atoi(t[1]));
    char detail[120];
    sprintf(detail, "kind %s slot %s: got %d, want %s", t[0], t[1], got, t[2]);
    if (got != atoi(t[2]))
        miss("frame id", detail);
    else
        checked++;
    frames++;
}

// The 19 values after "=" of a tick line, against the model after its tick.
void check_tick(mascot::Model& model, char** want, int n) {
    if (n != 19) {
        miss("tick line", "malformed");
        return;
    }
    const mascot::Flight& f = model.flight();
    const int slot = model.slot();
    const int got[19] = {
        f.x, f.y, f.direction, f.bank, static_cast<int>(float_bits(f.angle)), f.state, f.count, f.patience, f.mode, f.side,
        f.tx, f.ty, f.dx, f.dy, f.kase, model.moves(), model.reshaped() ? slot : -1, model.frame_id(),
        static_cast<int>(model.seed())
    };
    static const char* const names[19] = {
        "x", "y", "direction", "bank", "angle", "state", "count", "patience", "mode", "side", "tx", "ty", "dx", "dy", "case",
        "moves", "region", "frame", "rand"
    };
    char detail[1024], * at = detail;
    bool same = true;
    at += sprintf(at, "%s tick %d:", flight, tick_index);
    for (int i = 0; i < 19; i++) {
        // (the region is "-" where the tick left the window's shape alone)
        const int w = i == 16 ? (strcmp(want[i], "-") == 0 ? -1 : atoi(want[i]))
                              : static_cast<int>(strtoul(want[i], NULL, (i == 4 || i == 18) ? 16 : 10));
        at += sprintf(at, " %s=%d/%s", names[i], got[i], want[i]);
        same = same && got[i] == w;
    }
    if (!same)
        miss("tick", detail);
    else
        checked++;
    ticks++;
}

// "M x y = ..." / "W fg tray = ...": one tick of the recorded flight.
void check_step(mascot::Model& model, char** t, int n) {
    int equals = -1;
    for (int i = 0; i < n; i++)
        if (strcmp(t[i], "=") == 0)
            equals = i;
    if (equals < 0) {
        miss("tick line", "no =");
        return;
    }
    mascot::Desktop d;
    if (t[0][0] == 'M') {
        if (equals != 3) {
            miss("M line", "malformed");
            return;
        }
        d.cursor_known = true;
        d.cursor_x = atoi(t[1]);
        d.cursor_y = atoi(t[2]);
    } else {
        if (equals != 3 || strcmp(t[0], "W") != 0) {
            miss("W line", "malformed");
            return;
        }
        d.foreground_known = true;
        if (strcmp(t[1], "-") == 0)
            d.foreground_none = true;
        else if (strcmp(t[1], "self") == 0)
            d.foreground_self = true;
        else if (!read_rect(t[1], &d.foreground)) {
            miss("W line", "bad foreground rectangle");
            return;
        }
        d.tray_known = true;
        if (strcmp(t[2], "-") == 0)
            d.tray_none = true;
        else if (!read_rect(t[2], &d.tray)) {
            miss("W line", "bad task bar rectangle");
            return;
        }
    }
    model.Tick(d);
    check_tick(model, t + equals + 1, n - equals - 1);
    tick_index++;
}

// "K id region": after the menu entry, the window was cut to the shape of slot `region` (- = not).
void check_shape(mascot::Model& model, const char* want, const char* name) {
    const int got = model.reshaped() ? model.slot() : -1;
    const int w = strcmp(want, "-") == 0 ? -1 : atoi(want);
    char detail[120];
    sprintf(detail, "%s after a menu entry: cut to %d, want %s", name, got, want);
    if (got != w)
        miss("menu entry", detail);
    else
        checked++;
}

// The lines of mascot_steps.txt: the original's helpers called directly.

// "N x0 y0 x1 y1 r = 0|1"
void check_within(char** t, int n) {
    if (n != 7 || strcmp(t[5], "=") != 0) {
        miss("N line", "malformed");
        return;
    }
    withins++;
    const int got = mascot::Within(atoi(t[0]), atoi(t[1]), atoi(t[2]), atoi(t[3]), atoi(t[4])) ? 1 : 0;
    char detail[160];
    sprintf(detail, "within (%s, %s) of (%s, %s), r %s: got %d, want %s", t[0], t[1], t[2], t[3], t[4], got, t[6]);
    if (got != atoi(t[6]))
        miss("within", detail);
    else
        checked++;
}

// "B x y = 0|1"
void check_beside(char** t, int n) {
    if (n != 4 || strcmp(t[2], "=") != 0) {
        miss("B line", "malformed");
        return;
    }
    besides++;
    const int got = mascot::Beside(atoi(t[0]), atoi(t[1])) ? 1 : 0;
    char detail[120];
    sprintf(detail, "beside (%s, %s): got %d, want %s", t[0], t[1], got, t[3]);
    if (got != atoi(t[3]))
        miss("beside", detail);
    else
        checked++;
}

// "T x y angle kase tx ty = x' y' angle' k": one step of a flight set up by hand.
void check_step_line(char** t, int n) {
    if (n != 11 || strcmp(t[6], "=") != 0) {
        miss("T line", "malformed");
        return;
    }
    steps++;
    mascot::Flight f;
    memset(&f, 0, sizeof(f));
    f.x = atoi(t[0]);
    f.y = atoi(t[1]);
    const unsigned bits = strtoul(t[2], NULL, 16);
    f.angle = *reinterpret_cast<const float*>(&bits);
    f.kase = atoi(t[3]);
    const int k = mascot::Step(f, atoi(t[4]), atoi(t[5]));
    char detail[240];
    sprintf(detail, "step from %s %s heading %s case %s to %s %s: got %d %d %08x case %d, want %s %s %s case %s", t[0], t[1],
            t[2], t[3], t[4], t[5], f.x, f.y, float_bits(f.angle), k, t[7], t[8], t[9], t[10]);
    if (f.x != atoi(t[7]) || f.y != atoi(t[8]) || float_bits(f.angle) != strtoul(t[9], NULL, 16) || k != atoi(t[10]))
        miss("step", detail);
    else
        checked++;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 4) {
        printf("usage: mascot_golden_runner.exe <mascot_frames.txt> <mascot_ticks.txt> <mascot_steps.txt>\n");
        return 2;
    }
    FILE* f = fopen(argv[1], "r");
    if (!f) {
        printf("cannot open %s\n", argv[1]);
        return 2;
    }
    int regions = 0;
    char line[8192], * token[1200];
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n' || line[0] == 0)
            continue;
        const int n = split(line, token, 1200);
        if (n == 0)
            continue;
        switch (token[0][0]) {
            case 'S': check_sector(token + 1, n - 1); break;
            case 'F': check_frame(token + 1, n - 1); break;
            case 'R': regions++; break;            // the window regions belong to the screenshot harness
            default: miss("frames line", token[0]); break;
        }
    }
    fclose(f);

    f = fopen(argv[2], "r");
    if (!f) {
        printf("cannot open %s\n", argv[2]);
        return 2;
    }
    mascot::Model model;
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n' || line[0] == 0)
            continue;
        const int n = split(line, token, 40);
        if (n == 0)
            continue;
        switch (token[0][0]) {
            case 'C':
                if (n != 7) {
                    miss("C line", "malformed");
                    break;
                }
                strncpy(flight, token[1], sizeof(flight) - 1);
                flight[sizeof(flight) - 1] = 0;
                tick_index = 0;
                flights++;
                model.Start(atoi(token[2]), atoi(token[3]), static_cast<unsigned>(strtoul(token[4], NULL, 10)), atoi(token[5]),
                            atoi(token[6]));
                break;
            case 'K':
                if (n == 3) {
                    // the entry's own effect on the window's shape, before the tick's
                    model.Command(atoi(token[1]));
                    check_shape(model, token[2], flight);
                } else {
                    miss("K line", "malformed");
                }
                break;
            case 'M':
            case 'W':
                check_step(model, token, n);
                break;
            default: miss("ticks line", token[0]); break;
        }
    }
    fclose(f);

    f = fopen(argv[3], "r");
    if (!f) {
        printf("cannot open %s\n", argv[3]);
        return 2;
    }
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n' || line[0] == 0)
            continue;
        const int n = split(line, token, 40);
        if (n == 0)
            continue;
        switch (token[0][0]) {
            case 'N': check_within(token + 1, n - 1); break;
            case 'B': check_beside(token + 1, n - 1); break;
            case 'T': check_step_line(token + 1, n - 1); break;
            default: miss("steps line", token[0]); break;
        }
    }
    fclose(f);
    printf("mascot golden vectors: %d heading sectors, %d frame ids, %d flights, %d ticks, %d within tests, "
           "%d turn tests, %d steps, %d checks, %d mismatch(es); %d region lines are the screenshot harness's\n",
           sectors, frames, flights, ticks, withins, besides, steps, checked, bad, regions);
    return bad;
}
