// Compares the launcher's layout, looks, hit test, menus, launch mapping and drag rule (launcher_model)
// with the vectors recorded from the original LAUNCHER.EXE, and checks what the vectors cannot say - the
// greying of the three buttons whose kinds are not in the archive.  The O lines of the vectors (where the
// original opens) are the screenshot harness's to use against the real window; they are counted, not
// checked, here.
// Exit code = number of mismatches (and malformed lines).
//     launcher_golden_runner.exe tests/golden/launcher_frames.txt
#include "../src/accessories/launcher_model.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace {

int bad = 0, checked = 0, layouts = 0, buttons = 0, paints = 0, faces = 0, hits = 0, radios = 0, commands = 0, launches = 0;
int places = 0, defaults = 0, drags = 0;
bool seen_radio[launcher::kButtons] = {};     // the buttons the R lines were recorded for

void miss(const char* what, const char* detail) {
    checked++;
    if (bad < 25)
        printf("MISMATCH %s: %s\n", what, detail);
    bad++;
}

void good() {
    checked++;
}

// Splits a line at spaces -> tokens; -> how many.
int split(char* line, char** token, int max) {
    int n = 0;
    for (char* p = strtok(line, " \r\n"); p && n < max; p = strtok(NULL, " \r\n"))
        token[n++] = p;
    return n;
}

// "x,y,w,h,bmp,sx,sy,rop"
void read_blit(const char* text, int want[8]) {
    char* p = const_cast<char*>(text);
    for (int k = 0; k < 8; k++) {
        want[k] = static_cast<int>(strtol(p, &p, k == 7 ? 16 : 10));
        if (*p == ',')
            p++;
    }
}

bool same_blit(const launcher::Blit& b, const int want[8]) {
    return b.x == want[0] && b.y == want[1] && b.w == want[2] && b.h == want[3] && b.bmp == want[4] && b.sx == want[5]
           && b.sy == want[6] && b.rop == static_cast<unsigned>(want[7]);
}

bool valid_button(int button) {
    return button >= 0 && button < launcher::kButtons;
}

// "T w h"
void check_layout(char** t, int n) {
    if (n != 2) {
        miss("T line", "malformed");
        return;
    }
    if (launcher::kWidth != atoi(t[0]) || launcher::kHeight != atoi(t[1])) {
        char detail[96];
        sprintf(detail, "got %dx%d, want %s x %s", launcher::kWidth, launcher::kHeight, t[0], t[1]);
        miss("layout", detail);
        return;
    }
    good();
    layouts++;
}

// "B i x y w h id": where button i stands and its control id.
void check_button(char** t, int n) {
    if (n != 6 || !valid_button(atoi(t[0]))) {
        miss("B line", "malformed");
        return;
    }
    const int button = atoi(t[0]);
    const launcher::Rect r = launcher::ButtonRect(button);
    const int id = launcher::kButtonFirst + button;
    if (r.x != atoi(t[1]) || r.y != atoi(t[2]) || r.w != atoi(t[3]) || r.h != atoi(t[4]) || id != atoi(t[5])) {
        char detail[120];
        sprintf(detail, "button %d: got %d,%d %dx%d id %d, want %s %s %s %s %s", button, r.x, r.y, r.w, r.h, id, t[1], t[2],
                t[3], t[4], t[5]);
        miss("button", detail);
        return;
    }
    // ...and the point in the middle of it is that button's, to the hit test and to a lookup alike; past
    // the last column there is no button
    const int x = r.x + r.w / 2, y = r.y + r.h / 2;
    const int past = launcher::ButtonAt(r.x + r.w, y);
    if (launcher::ButtonAt(x, y) != button || launcher::HitTest(x, y) != 1 || (button % 5 == 4 && past != -1)) {
        char detail[120];
        sprintf(detail, "button %d: its middle answers %d / %d, the pixel right of it %d", button, launcher::ButtonAt(x, y),
                launcher::HitTest(x, y), past);
        miss("button", detail);
        return;
    }
    checked += 3;
    buttons++;
}

// "Y i default": the variant selected while [launcher] type<i> is not there.
void check_default(char** t, int n) {
    if (n != 2 || !valid_button(atoi(t[0]))) {
        miss("Y line", "malformed");
        return;
    }
    const int button = atoi(t[0]), want = atoi(t[1]);
    const int got = launcher::DefaultType(button);
    if (got != want || want >= launcher::Variants(button)) {
        char detail[96];
        sprintf(detail, "button %d: got %d, want %d (%d variants)", button, got, want, launcher::Variants(button));
        miss("default variant", detail);
        return;
    }
    good();
    defaults++;
}

// "P blit": the face's WM_PAINT.
void check_paint(char** t, int n) {
    if (n != 1) {
        miss("P line", "malformed");
        return;
    }
    int want[8];
    read_blit(t[0], want);
    const launcher::Blit b = launcher::Background();
    if (!same_blit(b, want)) {
        char detail[120];
        sprintf(detail, "got %d,%d,%d,%d,%d,%d,%d,%x want %s", b.x, b.y, b.w, b.h, b.bmp, b.sx, b.sy, b.rop, t[0]);
        miss("paint", detail);
        return;
    }
    good();
    paints++;
}

// "D i s blit": button i's look while its item state is s, relative to the button.
void check_face(char** t, int n) {
    if (n != 3 || !valid_button(atoi(t[0]))) {
        miss("D line", "malformed");
        return;
    }
    const int button = atoi(t[0]), state = atoi(t[1]);
    int want[8];
    read_blit(t[2], want);
    const bool pressed = launcher::PressedLook(static_cast<unsigned>(state));
    const launcher::Blit face = launcher::Face(button, pressed);
    if (!same_blit(face, want)) {
        char detail[160];
        sprintf(detail, "button %d state %#x: got %d,%d,%d,%d,%d,%d,%d,%x want %s", button, state, face.x, face.y, face.w, face.h,
                face.bmp, face.sx, face.sy, face.rop, t[2]);
        miss("face", detail);
        return;
    }
    // ...and the other look is not the same blit (else the state would not matter)
    if (same_blit(launcher::Face(button, !pressed), want)) {
        miss("face", "pressed and shown are the same blit");
        return;
    }
    checked += 2;
    faces++;
}

// "H x y r": the hit test as the user meets it - 1 on a button, 2 dragged by (HTCAPTION), -1 outside.
void check_hit(char** t, int n) {
    if (n != 3) {
        miss("H line", "malformed");
        return;
    }
    const int x = atoi(t[0]), y = atoi(t[1]), want = atoi(t[2]);
    if (want != 2 && want != 1 && want != -1) {
        miss("H line", "not a value the vectors carry");
        return;
    }
    const int got = launcher::HitTest(x, y);
    if (got != want) {
        char detail[96];
        sprintf(detail, "at %d,%d: got %d, want %d", x, y, got, want);
        miss("hit test", detail);
        return;
    }
    good();
    hits++;
}

// "R i t check": the radio mark's entry while variant t is selected on button i.
void check_radio(char** t, int n) {
    if (n != 3 || !valid_button(atoi(t[0]))) {
        miss("R line", "malformed");
        return;
    }
    const int button = atoi(t[0]), type = atoi(t[1]), want = atoi(t[2]);
    const int got = launcher::RadioEntry(button, type);
    seen_radio[button] = true;
    if (got != want || launcher::MenuCount(button) == 0) {      // a button without a menu is not recorded here
        char detail[120];
        sprintf(detail, "button %d variant %d: got %d (%d entries), want %d", button, type, got, launcher::MenuCount(button), want);
        miss("radio entry", detail);
        return;
    }
    good();
    radios++;
}

// "C i id type": the entry `id` chosen over button i while variant 2 is selected: the variant it keeps.
void check_command(char** t, int n) {
    if (n != 3 || !valid_button(atoi(t[0]))) {
        miss("C line", "malformed");
        return;
    }
    const int button = atoi(t[0]), id = atoi(t[1]), want = atoi(t[2]);
    const int chosen = launcher::TypeOfEntry(button, id);
    const int got = chosen < 0 ? 2 : chosen;
    if (got != want) {
        char detail[120];
        sprintf(detail, "button %d entry %d: got %d, want %d", button, id, got, want);
        miss("menu command", detail);
        return;
    }
    // ...and an entry selects a variant exactly while it is one of the button's menu
    // (the vector cannot tell "selected 2" from "left at 2": both are 2)
    const int first = launcher::MenuFirst(button);
    const bool in_menu = first != 0 && id >= first && id < first + launcher::MenuCount(button);
    if (in_menu != (chosen >= 0)) {
        char detail[120];
        sprintf(detail, "button %d entry %d: selects %d, %s one of its %d entries", button, id, chosen,
                in_menu ? "although it is" : "although it is not", launcher::MenuCount(button));
        miss("menu command", detail);
        return;
    }
    checked += 2;
    commands++;
}

// "L i t file dir": what the original started for that click, and the remake's accessory for it - which is
// the original program's own name, the two puzzles' excepted (slide -> sliding, round -> rounding).
void check_launch(char** t, int n) {
    if (n != 4 || !valid_button(atoi(t[0]))) {
        miss("L line", "malformed");
        return;
    }
    const int button = atoi(t[0]), type = atoi(t[1]);
    std::string file, folder;
    std::wstring name;
    const bool original = launcher::OriginalProgram(button, type, &file, &folder);
    const bool remake = launcher::Accessory(button, type, &name);
    const bool none = strcmp(t[2], "-") == 0;
    if (none != !original || none != !remake) {
        char detail[160];
        sprintf(detail, "button %d variant %d: the original %s, the remake %s, the vectors say %s", button, type,
                original ? "starts something" : "starts nothing", remake ? "starts something" : "starts nothing",
                none ? "nothing" : "something");
        miss("launch", detail);
        return;
    }
    checked++;
    if (none) {
        launches++;
        return;
    }
    if (file != t[2] || folder != t[3]) {
        char detail[200];
        sprintf(detail, "button %d variant %d: got %s in %s, want %s in %s", button, type, file.c_str(), folder.c_str(), t[2], t[3]);
        miss("launch", detail);
        return;
    }
    checked++;
    std::string stem(t[2], strlen(t[2]) - 4);            // without ".exe"
    if (stem == "slide")
        stem = "sliding";
    if (stem == "round")
        stem = "rounding";
    const std::wstring wide(stem.begin(), stem.end());
    if (name != wide) {
        char detail[200];
        sprintf(detail, "button %d variant %d: the remake starts %S for the original's %s", button, type, name.c_str(), t[2]);
        miss("launch", detail);
        return;
    }
    checked++;
    launches++;
}

// "W l t r b sw sh = l t r b": the rectangle the original lets a drag end at on a screen of sw x sh
void check_drag(char** t, int n) {
    if (n != 11 || strcmp(t[6], "=") != 0) {
        miss("W line", "malformed");
        return;
    }
    int want[4];
    for (int k = 0; k < 4; k++)
        want[k] = atoi(t[7 + k]);
    launcher::Edges window = { atoi(t[0]), atoi(t[1]), atoi(t[2]), atoi(t[3]) };
    const launcher::Edges screen = { 0, 0, atoi(t[4]), atoi(t[5]) };
    launcher::Dragged(&window, screen);
    if (window.left != want[0] || window.top != want[1] || window.right != want[2] || window.bottom != want[3]) {
        char detail[160];
        sprintf(detail, "%s %s %s %s on %s x %s: got %d,%d-%d,%d, want %s", t[0], t[1], t[2], t[3], t[4], t[5], window.left,
                window.top, window.right, window.bottom, t[7]);
        miss("drag", detail);
        return;
    }
    good();
    drags++;
}

// What the vectors cannot say - the remake's own terms for the buttons whose kind is not in the archive:
// greyed they are, the rest are not, and a greyed pixel is what the model promises (worked out by hand).
void check_greying() {
    for (int button = 0; button < launcher::kButtons; button++) {
        if (launcher::Greyed(button) != (button >= 7)) {
            char detail[48];
            sprintf(detail, "button %d is %sgreyed", button, launcher::Greyed(button) ? "" : "not ");
            miss("greying", detail);
            continue;
        }
        good();
    }
    // (colour 0xRRGGBB, value): black and white of the face 192 at 45 %; orange 255,102,51 is luminance 142
    // -> 169; the face itself stays; dark red 185,0,0 is luminance 55 -> 130; pure red is 76 -> 140 and pure
    // blue 27 -> 118, which a swapped channel order would not give
    const int cases[][2] = { { 0x000000, 106 }, { 0xFFFFFF, 220 }, { 0xFF6633, 169 }, { 0xC0C0C0, 192 }, { 0xB90000, 130 },
                             { 0xFF0000, 140 }, { 0x0000FF, 118 } };
    for (int k = 0; k < 7; k++) {
        const unsigned got = launcher::GreyedPixel(static_cast<unsigned>(cases[k][0]));
        const int want = cases[k][1];
        if (got != static_cast<unsigned>(want | (want << 8) | (want << 16))) {
            char detail[96];
            sprintf(detail, "colour %06X: got %06X, want %d on every channel", cases[k][0], got, want);
            miss("greyed pixel", detail);
            continue;
        }
        good();
    }
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        printf("usage: launcher_golden_runner.exe <launcher_frames.txt>\n");
        return 2;
    }
    FILE* f = fopen(argv[1], "r");
    if (!f) {
        printf("cannot open %s\n", argv[1]);
        return 2;
    }
    char line[4096], * token[16];
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n' || line[0] == 0)
            continue;
        const int n = split(line, token, 16);
        if (n == 0)
            continue;
        switch (token[0][0]) {
            case 'T': check_layout(token + 1, n - 1); break;
            case 'B': check_button(token + 1, n - 1); break;
            case 'Y': check_default(token + 1, n - 1); break;
            case 'P': check_paint(token + 1, n - 1); break;
            case 'D': check_face(token + 1, n - 1); break;
            case 'H': check_hit(token + 1, n - 1); break;
            case 'R': check_radio(token + 1, n - 1); break;
            case 'C': check_command(token + 1, n - 1); break;
            case 'L': check_launch(token + 1, n - 1); break;
            case 'O': places++; break;                // the harness's: where the real window opens
            case 'W': check_drag(token + 1, n - 1); break;
            default: miss("line", token[0]); break;
        }
    }
    fclose(f);
    // What the vectors must have carried (an empty or cut file must not read as a pass)
    if (layouts != 1 || buttons != launcher::kButtons || defaults != launcher::kButtons || paints != 1
            || faces < launcher::kButtons * 2 || hits < 10 || radios < 25 || commands < 40 || launches < launcher::kButtons * 5
            || drags < 1000) {
        miss("vectors", "incomplete: not every kind of line is there in full");
    }
    // A menu exactly where the original replaced a button's procedure to give it one (the R lines name them)
    for (int button = 0; button < launcher::kButtons; button++) {
        if (seen_radio[button] != (launcher::MenuCount(button) > 0)) {
            char detail[96];
            sprintf(detail, "button %d: %s a menu, the original %s it one", button, launcher::MenuCount(button) ? "offers" : "has no",
                    seen_radio[button] ? "gave" : "did not give");
            miss("menu", detail);
        }
    }
    check_greying();
    printf("launcher golden vectors: %d layout, %d buttons, %d default variants, %d paint, %d faces, %d hit tests, %d radio entries, "
           "%d menu commands, %d launches, %d drags, %d opening places (the harness's), %d checks, "
           "%d mismatch(es)\n", layouts, buttons, defaults, paints, faces, hits, radios, commands, launches, drags, places, checked, bad);
    return bad;
}
