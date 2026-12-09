// Compares the calculators' layout, paint plans and keyboard map (calculator_model) with the vectors
// recorded from the original CALCULATOR1-2.EXE, and their arithmetic with the vectors of its
// specification (tools/golden_vectors.py, RefCalc).
// Exit code = number of mismatches (and malformed lines).
//     calculator_golden_runner.exe tests/golden/calculator_frames.txt tests/golden/calculator_keys.txt
#include "../src/accessories/calculator_model.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <string>

namespace {

int bad = 0, checked = 0;

void miss(const char* what, const char* detail) {
    checked++;
    if (bad < 25)
        printf("MISMATCH %s: %s\n", what, detail);
    bad++;
}

// Splits a line at spaces -> tokens (a token is at most 4095 long); -> how many.
int split(char* line, char** token, int max) {
    int n = 0;
    for (char* p = strtok(line, " \r\n"); p && n < max; p = strtok(NULL, " \r\n"))
        token[n++] = p;
    return n;
}

bool same(const char* got, const char* want) {          // "_" in the vectors = the empty string
    return strcmp(got, want[0] == '_' && want[1] == 0 ? "" : want) == 0;
}

// "T v w h digits tape_chars exit_pressed_y" + the paint's 24 constants.
void check_template(char** t, int n) {
    if (n != 30) {
        miss("T line", "malformed");
        return;
    }
    int v[30];
    for (int i = 0; i < 30; i++)
        v[i] = atoi(t[i]);
    const calculator::Layout& L = calculator::LayoutOf(v[0]);
    const int got[29] = { L.width, L.height, L.digits, L.tape_chars, L.exit_pressed_y,
                          L.digit_x, L.digit_dx, L.digit_y, L.digit_w, L.digit_h, L.sheet_x, L.sheet_dx, L.digit_row,
                          L.point_y, L.minus_y, L.mark_x, L.mark_m_y, L.mark_e_y, L.mark_m_sx, L.mark_e_sx, L.mark_size,
                          L.tape_x, L.tape_y, L.tape_dx, L.tape_dy, L.glyph_w, L.glyph_h, L.glyph_dy, L.glyph_pitch };
    for (int i = 0; i < 29; i++) {
        if (got[i] != v[i + 1]) {
            char detail[96];
            sprintf(detail, "variant %d field %d: got %d, want %d", v[0], i, got[i], v[i + 1]);
            miss("template", detail);
            return;
        }
    }
    checked++;
}

// "K v id x y w h": key number `seen` of its variant, at its rectangle, with both faces.
void check_key(char** t, int n, int seen[calculator::kVariantCount + 1]) {
    int v[6];
    for (int i = 0; i < 6 && i < n; i++)
        v[i] = atoi(t[i]);
    if (n != 6 || v[0] < 1 || v[0] > calculator::kVariantCount || seen[v[0]] >= calculator::kKeyCount) {
        miss("K line", "malformed");
        return;
    }
    const calculator::Layout& L = calculator::LayoutOf(v[0]);
    const calculator::KeyRect& k = L.key[seen[v[0]]];
    const calculator::Blit up = calculator::KeyFace(L, seen[v[0]], false), down = calculator::KeyFace(L, seen[v[0]], true);
    char detail[160];
    if (k.id != v[1] || k.x != v[2] || k.y != v[3] || k.w != v[4] || k.h != v[5]) {
        sprintf(detail, "variant %d key %d: got id %d at (%d,%d %dx%d)", v[0], seen[v[0]], k.id, k.x, k.y, k.w, k.h);
        miss("key", detail);
    } else if (calculator::KeyAt(L, k.x + k.w / 2, k.y + k.h / 2) != k.id || calculator::KeyAt(L, k.x - 1, k.y) != 0
               || calculator::KeyAt(L, k.x + k.w, k.y) != 0) {
        sprintf(detail, "variant %d key %d: KeyAt disagrees with its rectangle", v[0], k.id);
        miss("key", detail);
    } else {
        const bool exit = k.id == calculator::kExit;
        const int up_bmp = exit ? calculator::kExitSheet : calculator::kBody;
        const int down_bmp = exit ? calculator::kExitSheet : calculator::kBodyPressed;
        if (up.x != k.x || up.y != k.y || up.w != k.w || up.h != k.h || up.bmp != up_bmp || up.sx != (exit ? 0 : k.x)
                || up.sy != (exit ? 0 : k.y) || up.rop != calculator::kRopSrcCopy || down.x != k.x || down.y != k.y
                || down.w != k.w || down.h != k.h || down.bmp != down_bmp || down.sx != (exit ? 0 : k.x)
                || down.sy != (exit ? L.exit_pressed_y : k.y) || down.rop != calculator::kRopSrcCopy) {
            sprintf(detail, "variant %d key %d: faces (released %d at %d,%d; pressed %d at %d,%d)", v[0], k.id, up.bmp,
                    up.sx, up.sy, down.bmp, down.sx, down.sy);
            miss("key", detail);
        }
    }
    seen[v[0]]++;
}

// "D vk shift ctrl id": the key a virtual key clicks.
void check_keyboard(char** t, int n) {
    if (n != 4) {
        miss("D line", "malformed");
        return;
    }
    const int got = calculator::KeyForVk(static_cast<unsigned>(atoi(t[0])), atoi(t[1]) != 0, atoi(t[2]) != 0);
    if (got != atoi(t[3])) {
        char detail[96];
        sprintf(detail, "vk %s shift %s ctrl %s: got %d, want %s", t[0], t[1], t[2], got, t[3]);
        miss("keyboard", detail);
    }
    checked++;
}

// "P v display line_b line_c flag_m flag_e show" + the blits: the plan the original drew for that state.
void check_plan(char** t, int n) {
    if (n < 8 || atoi(t[0]) < 1 || atoi(t[0]) > calculator::kVariantCount) {
        miss("P line", "malformed");
        return;
    }
    const int variant = atoi(t[0]), flag_m = atoi(t[4]), flag_e = atoi(t[5]), show = atoi(t[6]);
    const calculator::Layout& L = calculator::LayoutOf(variant);
    const char* display = same(t[1], "_") ? "" : t[1];
    const char* line_b = same(t[2], "_") ? "" : t[2];
    const char* line_c = same(t[3], "_") ? "" : t[3];
    calculator::Blit plan[calculator::kMaxPlanBlits];
    int count = 0;
    if (!calculator::BuildPlan(L, display, line_b, line_c, flag_m != 0, flag_e != 255, show != 0, plan,
                               calculator::kMaxPlanBlits, &count)) {
        miss("plan", "does not fit");
        return;
    }
    if (count != n - 7 + 1) {                            // + the present of the back buffer
        char detail[96];
        sprintf(detail, "variant %d display %s: %d blits, want %d", variant, t[1], count - 1, n - 7);
        miss("plan", detail);
        return;
    }
    for (int i = 0; i < count - 1; i++) {
        int want[8];
        char* p = t[7 + i];
        for (int k = 0; k < 8; k++) {
            want[k] = static_cast<int>(strtol(p, &p, k == 7 ? 16 : 10));
            if (*p == ',')
                p++;
        }
        const calculator::Blit& b = plan[i];
        if (b.x != want[0] || b.y != want[1] || b.w != want[2] || b.h != want[3] || b.bmp != want[4] || b.sx != want[5]
                || b.sy != want[6] || b.rop != static_cast<unsigned>(want[7])) {
            char detail[160];
            sprintf(detail, "variant %d display %s lines %s / %s blit %d: got %d,%d,%d,%d,%d,%d,%d,%x want %s", variant, t[1],
                    t[2], t[3], i, b.x, b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop, t[7 + i]);
            miss("plan", detail);
            return;
        }
    }
    checked++;
}

// "S w keys display line_b line_c m e": the state after the keys (comma separated), at display width w.
// The lines of one sequence follow each other, each one key longer than the last.
void check_keys(char** t, int n) {
    static calculator::Calc* calc[2] = { NULL, NULL };
    static std::string pressed[2];
    const int w = n > 1 ? atoi(t[1]) : 0;
    const int slot = w == 9 ? 0 : 1;
    if (n != 8 || (w != 9 && w != 5)) {
        miss("S line", "malformed");
        return;
    }
    const std::string keys = t[2];
    bool fresh = !calc[slot];
    if (calc[slot]) {                                    // one key further than the last line, or another sequence
        const size_t cut = pressed[slot].size() + 1;
        const std::string rest = keys.size() > cut && keys.compare(0, cut - 1, pressed[slot]) == 0 && keys[cut - 1] == ','
                                 ? keys.substr(cut) : std::string();
        fresh = rest.empty() || rest.find(',') != std::string::npos;
    }
    if (fresh) {
        delete calc[slot];
        calc[slot] = new calculator::Calc(w);
        pressed[slot].clear();
    }
    size_t start = fresh ? 0 : pressed[slot].size() + 1;
    while (start <= keys.size()) {
        size_t end = keys.find(',', start);
        if (end == std::string::npos)
            end = keys.size();
        const std::string key = keys.substr(start, end - start);
        int id = 0;
        if (key.size() == 1 && key[0] >= '0' && key[0] <= '9')
            id = calculator::kDigit0 + (key[0] - '0');
        else if (key == "+") id = calculator::kPlus;
        else if (key == "-") id = calculator::kMinus;
        else if (key == "*") id = calculator::kTimes;
        else if (key == "/") id = calculator::kDivide;
        else if (key == "=") id = calculator::kEquals;
        else if (key == "AC") id = calculator::kAllClear;
        else if (key == "C") id = calculator::kClear;
        else if (key == "M+") id = calculator::kMemoryPlus;
        else if (key == "M-") id = calculator::kMemoryMinus;
        else if (key == "MR") id = calculator::kMemoryRecall;
        else if (key == "MC") id = calculator::kMemoryClear;
        else if (key == ".") id = calculator::kPoint;
        else if (key == "%") id = calculator::kPercent;
        if (!id) {
            char detail[96];
            sprintf(detail, "no such key '%s'", key.c_str());
            miss("keys", detail);
            delete calc[slot];
            calc[slot] = NULL;
            return;
        }
        calc[slot]->Press(id);
        start = end + 1;
    }
    pressed[slot] = keys;
    if (!same(calc[slot]->display(), t[3]) || !same(calc[slot]->line_b(), t[4]) || !same(calc[slot]->line_c(), t[5])
            || calc[slot]->mark_m() != (atoi(t[6]) != 0) || calc[slot]->mark_e() != (atoi(t[7]) != 0)) {
        char detail[220];
        sprintf(detail, "width %d keys %s: got display '%s' lines '%s' / '%s' M %d E %d, want %s %s %s %s %s", w, keys.c_str(),
                calc[slot]->display(), calc[slot]->line_b(), calc[slot]->line_c(), calc[slot]->mark_m() ? 1 : 0,
                calc[slot]->mark_e() ? 1 : 0, t[3], t[4], t[5], t[6], t[7]);
        miss("keys", detail);
    }
    checked++;
}

// "F w mantissa exponent text": mantissa * 10^exponent in at most w characters.
void check_text(char** t, int n) {
    if (n != 5) {
        miss("F line", "malformed");
        return;
    }
    const int width = atoi(t[1]);
    char digits[64];
    strcpy(digits, t[2]);
    const bool negative = digits[0] == '-';
    char* magnitude = negative ? digits + 1 : digits;
    const int exponent = atoi(t[3]);
    char text[128];
    if (exponent >= 0) {
        sprintf(text, "%s%s", magnitude, std::string(exponent, '0').c_str());
    } else if (-exponent >= static_cast<int>(strlen(magnitude))) {
        sprintf(text, "0.%s%s", std::string(-exponent - strlen(magnitude), '0').c_str(), magnitude);
    } else {
        const size_t point = strlen(magnitude) + exponent;
        sprintf(text, "%.*s.%s", static_cast<int>(point), magnitude, magnitude + point);
    }
    calculator::Decimal value;
    char signed_text[160];
    sprintf(signed_text, "%s%s", negative ? "-" : "", text);
    if (!calculator::FromText(&value, signed_text)) {
        miss("text", "the value does not parse");
        return;
    }
    char got[48];
    const bool fits = calculator::ToText(value, width, got, sizeof(got));
    if (fits != (strcmp(t[4], "E") != 0) || fits && !same(got, t[4])) {
        char detail[160];
        sprintf(detail, "width %d value %se%d: got %s, want %s", width, t[2], exponent, fits ? got : "E", t[4]);
        miss("text", detail);
        return;
    }
    checked++;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: %s <calculator_frames.txt> <calculator_keys.txt>\n", argv[0]);
        return 2;
    }
    int layouts = 0, plans = 0, keys_lines = 0, text_lines = 0, keyboard = 0;
    int key_seen[calculator::kVariantCount + 1] = { 0, 0, 0 };
    for (int file = 1; file <= 2; file++) {
        FILE* f = fopen(argv[file], "r");
        if (!f) {
            fprintf(stderr, "cannot open %s\n", argv[file]);
            return 2;
        }
        static char line[16384];
        for (; fgets(line, sizeof(line), f);) {
            if (line[0] == '#' || line[0] == '\n' || line[0] == '\r')
                continue;
            char* token[128];
            const int n = split(line, token, 128);
            if (n == 0)
                continue;
            if (strcmp(token[0], "T") == 0) {
                layouts++;
                check_template(token + 1, n - 1);
            } else if (strcmp(token[0], "K") == 0) {
                check_key(token + 1, n - 1, key_seen);
            } else if (strcmp(token[0], "D") == 0) {
                keyboard++;
                check_keyboard(token + 1, n - 1);
            } else if (strcmp(token[0], "H") == 0) {
                continue;                                // (the window's hit test is checked by the screenshots)
            } else if (strcmp(token[0], "P") == 0) {
                plans++;
                check_plan(token + 1, n - 1);
            } else if (strcmp(token[0], "S") == 0) {
                keys_lines++;
                check_keys(token, n);
            } else if (strcmp(token[0], "F") == 0) {
                text_lines++;
                check_text(token, n);
            } else {
                fprintf(stderr, "unknown line: %.60s\n", line);
                bad++;
            }
        }
        fclose(f);
    }
    printf("calculator golden vectors: %d layouts, %d keys, %d keyboard keys, %d paint plans, %d key sequences, %d texts, "
           "%d checks, %d mismatch(es)\n", layouts, calculator::kKeyCount * calculator::kVariantCount, keyboard, plans,
           keys_lines, text_lines, checked, bad);
    return bad;
}
