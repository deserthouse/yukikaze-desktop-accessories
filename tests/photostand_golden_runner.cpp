// Compares the photo stands' layout, paint plans, EXIT plate and hit test (photostand_model) with the
// vectors recorded from the original PHOTOSTAND1-2.EXE - and, for every picture size recorded, the
// remake's own rule for a picture too large for the opening (the originals let the frame crop it).
// Exit code = number of mismatches (and malformed lines).
//     photostand_golden_runner.exe tests/golden/photostand_frames.txt
#include "../src/accessories/photostand_model.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace {

int bad = 0, checked = 0, layouts = 0, plates = 0, faces = 0, plain = 0, pictured = 0, hits = 0;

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

// "x,y,w,h,bmp,sx,sy,rop"
void read_blit(const char* text, int want[8]) {
    char* p = const_cast<char*>(text);
    for (int k = 0; k < 8; k++) {
        want[k] = static_cast<int>(strtol(p, &p, k == 7 ? 16 : 10));
        if (*p == ',')
            p++;
    }
}

bool same_blit(const photostand::Blit& b, const int want[8]) {
    return b.x == want[0] && b.y == want[1] && b.w == want[2] && b.h == want[3] && b.bmp == want[4] && b.sx == want[5]
           && b.sy == want[6] && b.rop == static_cast<unsigned>(want[7]);
}

bool valid_variant(int variant) {
    return variant == 1 || variant == 2;
}

bool valid_style(int style) {
    return style >= 0 && style < photostand::kStyleCount;
}

// "T v w h strip pitch"
void check_layout(char** t, int n) {
    if (n != 5 || !valid_variant(atoi(t[0]))) {
        miss("T line", "malformed");
        return;
    }
    const photostand::Layout& L = photostand::LayoutOf(atoi(t[0]));
    const int got[4] = { L.width, L.height, L.strip, L.pitch };
    for (int i = 0; i < 4; i++) {
        if (got[i] != atoi(t[i + 1])) {
            char detail[96];
            sprintf(detail, "variant %s field %d: got %d, want %s", t[0], i, got[i], t[i + 1]);
            miss("layout", detail);
            return;
        }
    }
    checked++;
    layouts++;
}

// "R v i x y w h": the EXIT plate's rectangle in style i.
void check_plate(char** t, int n) {
    if (n != 6 || !valid_variant(atoi(t[0])) || !valid_style(atoi(t[1]))) {
        miss("R line", "malformed");
        return;
    }
    const photostand::Layout& L = photostand::LayoutOf(atoi(t[0]));
    const photostand::Rect& p = L.plate[atoi(t[1])];
    if (p.x != atoi(t[2]) || p.y != atoi(t[3]) || p.w != atoi(t[4]) || p.h != atoi(t[5])) {
        char detail[120];
        sprintf(detail, "variant %s style %s: got %d,%d %dx%d, want %s %s %s %s", t[0], t[1], p.x, p.y, p.w, p.h,
                t[2], t[3], t[4], t[5]);
        miss("plate", detail);
        return;
    }
    checked++;
    plates++;
}

// "D v i s blit": the plate's look, s 0 = shown / 1 = pressed, relative to the plate's own window.
void check_face(char** t, int n) {
    if (n != 4 || !valid_variant(atoi(t[0])) || !valid_style(atoi(t[1])) || (atoi(t[2]) != 0 && atoi(t[2]) != 1)) {
        miss("D line", "malformed");
        return;
    }
    const photostand::Layout& L = photostand::LayoutOf(atoi(t[0]));
    const int style = atoi(t[1]), selected = atoi(t[2]);
    int want[8];
    read_blit(t[3], want);
    const photostand::Blit face = photostand::PlateFace(L, style, selected != 0);
    const photostand::Rect& p = L.plate[style];
    const photostand::Blit relative = { face.x - p.x, face.y - p.y, face.w, face.h, face.bmp, face.sx, face.sy, face.rop };
    if (!same_blit(relative, want)) {           // (its place in the window is the R line's to check)
        char detail[160];
        sprintf(detail, "variant %s style %s %s: got %d,%d,%d,%d,%d,%d,%d,%x want %s", t[0], t[1], selected ? "pressed" : "shown",
                face.x, face.y, face.w, face.h, face.bmp, face.sx, face.sy, face.rop, t[3]);
        miss("face", detail);
        return;
    }
    checked++;
    faces++;
}

bool check_plan(const photostand::Layout& L, int style, int w, int h, char** blits, int count, char* detail) {
    photostand::Blit plan[photostand::kMaxPlanBlits];
    const int n = photostand::BuildPlan(L, style, w, h, plan, photostand::kMaxPlanBlits);
    if (n != count) {
        sprintf(detail, "%d blits, want %d", n, count);
        return false;
    }
    for (int i = 0; i < n; i++) {
        int want[8];
        read_blit(blits[i], want);
        if (!same_blit(plan[i], want)) {
            sprintf(detail, "blit %d: got %d,%d,%d,%d,%d,%d,%d,%x want %s", i, plan[i].x, plan[i].y, plan[i].w,
                    plan[i].h, plan[i].bmp, plan[i].sx, plan[i].sy, plan[i].rop, blits[i]);
            return false;
        }
    }
    return true;
}

// "P v i b1 b2 b3 b4": the original's WM_PAINT for style i with no picture.
void check_plain(char** t, int n) {
    if (n != 6 || !valid_variant(atoi(t[0])) || !valid_style(atoi(t[1]))) {
        miss("P line", "malformed");
        return;
    }
    char detail[160];
    if (!check_plan(photostand::LayoutOf(atoi(t[0])), atoi(t[1]), 0, 0, t + 2, 4, detail)) {
        char what[200];
        sprintf(what, "variant %s style %s: %s", t[0], t[1], detail);
        miss("plan", what);
        return;
    }
    checked++;
    plain++;
}

// "Q v i pw ph b0 b1 b2 b3 b4": the original's WM_PAINT with a picture of pw x ph, at its own size;
// and the remake's place for that picture: the same while it fits the opening, inside the opening
// with its proportions kept (within a pixel) otherwise.
void check_pictured(char** t, int n) {
    if (n != 9 || !valid_variant(atoi(t[0])) || !valid_style(atoi(t[1])) || atoi(t[2]) < 1 || atoi(t[3]) < 1) {
        miss("Q line", "malformed");
        return;
    }
    const int variant = atoi(t[0]), style = atoi(t[1]), pw = atoi(t[2]), ph = atoi(t[3]);
    const photostand::Layout& L = photostand::LayoutOf(variant);
    char detail[160];
    if (!check_plan(L, style, pw, ph, t + 4, 5, detail)) {
        char what[220];
        sprintf(what, "variant %d style %d picture %dx%d: %s", variant, style, pw, ph, detail);
        miss("plan", what);
        return;
    }
    const photostand::Rect place = photostand::PlacePicture(L, pw, ph);
    const photostand::Rect opening = photostand::Opening(L);
    const bool fits = pw <= opening.w && ph <= opening.h;
    bool ok = place.x >= opening.x && place.y >= opening.y && place.x + place.w <= opening.x + opening.w
              && place.y + place.h <= opening.y + opening.h && place.w >= 1 && place.h >= 1;
    if (fits) {
        int original[8];
        read_blit(t[4], original);
        ok = ok && place.x == original[0] && place.y == original[1] && place.w == pw && place.h == ph;
    } else {
        const long long skew = static_cast<long long>(place.w) * ph - static_cast<long long>(place.h) * pw;
        ok = ok && (place.w < pw || place.h < ph) && skew < pw && skew > -pw;   // the proportions kept within a pixel
    }
    if (!ok) {
        char what[220];
        sprintf(what, "variant %d style %d picture %dx%d: the remake puts it at %d,%d %dx%d (opening %dx%d)", variant,
                style, pw, ph, place.x, place.y, place.w, place.h, opening.w, opening.h);
        miss("place", what);
        return;
    }
    // ... and the frame is the same around wherever the remake puts it
    photostand::Blit plan[photostand::kMaxPlanBlits];
    const int count = photostand::BuildPlan(L, style, place.w, place.h, plan, photostand::kMaxPlanBlits);
    int strips[4][8];
    for (int i = 0; i < 4; i++)
        read_blit(t[5 + i], strips[i]);
    ok = count == 5 && plan[0].x == place.x && plan[0].y == place.y && plan[0].w == place.w && plan[0].h == place.h;
    for (int i = 0; ok && i < 4; i++)
        ok = same_blit(plan[1 + i], strips[i]);
    if (!ok) {
        char what[220];
        sprintf(what, "variant %d style %d picture %dx%d: the plan around the remake's place differs", variant, style,
                pw, ph);
        miss("place", what);
        return;
    }
    checked += 2;
    pictured++;
}

// "H v x y r": the originals' hit test - 2 inside (dragged by: the plate was a child window), -1 outside.
void check_hit(char** t, int n) {
    if (n != 4 || !valid_variant(atoi(t[0]))) {
        miss("H line", "malformed");
        return;
    }
    const int variant = atoi(t[0]), x = atoi(t[1]), y = atoi(t[2]), want = atoi(t[3]);
    if (want != 2 && want != -1) {
        miss("H line", "not a value the vectors carry");
        return;
    }
    const photostand::Layout& L = photostand::LayoutOf(variant);
    for (int style = 0; style < photostand::kStyleCount; style++) {
        const int got = photostand::HitTest(L, style, x, y);
        if (got != want) {
            char detail[120];
            sprintf(detail, "variant %d style %d at %s,%s: got %d, want %d", variant, style, t[1], t[2], got, want);
            miss("hit test", detail);
            return;
        }
    }
    checked++;
    hits++;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        printf("usage: photostand_golden_runner.exe <photostand_frames.txt>\n");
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
            case 'R': check_plate(token + 1, n - 1); break;
            case 'D': check_face(token + 1, n - 1); break;
            case 'P': check_plain(token + 1, n - 1); break;
            case 'Q': check_pictured(token + 1, n - 1); break;
            case 'H': check_hit(token + 1, n - 1); break;
            default: miss("line", token[0]); break;
        }
    }
    fclose(f);
    printf("photostand golden vectors: %d layouts, %d plates, %d faces, %d plans without a picture, %d with one, "
           "%d hit tests, %d checks, %d mismatch(es)\n", layouts, plates, faces, plain, pictured, hits, checked, bad);
    return bad;
}
