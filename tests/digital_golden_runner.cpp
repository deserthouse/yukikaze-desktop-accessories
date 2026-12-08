// Compares digital::FlipClock with the frames recorded from the original DIGITAL0..3.EXE.
// Exit code = number of mismatching frames (and malformed / out-of-order lines).
//     digital_golden_runner.exe tests/golden/digital_frames.txt
#include "../src/accessories/digital_plan.h"
#include <stdio.h>
#include <string.h>

namespace {

const int kMaskIds[6] = { 104, 107, 109, 111, 113, 115 };
const int kGlyphIds[6] = { 102, 106, 108, 110, 112, 114 };

// "T v" + 20 numbers: plate, colon, cell size and the six digit rectangles of one variant.
bool check_layout(const int* v) {
    const digital::Layout& l = digital::LayoutOf(v[0]);
    const int got[21] = { v[0], l.plate_w, l.plate_h, l.colon_x, l.colon_y, l.colon_w, l.colon_h, l.cell_w, l.cell_h,
                          l.digits[0].x, l.digits[0].y, l.digits[1].x, l.digits[1].y, l.digits[2].x, l.digits[2].y,
                          l.digits[3].x, l.digits[3].y, l.digits[4].x, l.digits[4].y, l.digits[5].x, l.digits[5].y };
    for (int i = 0; i < 21; i++) {
        if (got[i] != v[i]) {
            printf("MISMATCH layout of variant %d, field %d: got %d, want %d\n", v[0], i, got[i], v[i]);
            return false;
        }
    }
    return true;
}

// "P v h m s" + six cells (column * 4 + row).  Returns the number of digits that differ.
int check_frame(digital::FlipClock& clock, const int* v, int& bad) {
    const digital::Layout& l = digital::LayoutOf(v[0]);
    const digital::Plan& plan = clock.Frame(v[1], v[2], v[3]);
    int misses = 0;
    for (int d = 0; d < digital::DigitCount; d++) {
        const digital::Cell& c = plan.cell[d];
        const int want_col = v[4 + d] / 4, want_row = v[4 + d] % 4;
        if (c.sx != want_col * l.cell_w || c.sy != want_row * l.cell_h || c.mask != kMaskIds[d] || c.glyph != kGlyphIds[d]
                || c.x != l.digits[d].x || c.y != l.digits[d].y || c.w != l.cell_w - 1 || c.h != l.cell_h - 1) {
            if (bad + misses < 20)
                printf("MISMATCH variant %d frame %02d:%02d:%02d digit %d: got col %d row %d bmp %d/%d at (%d,%d %dx%d), "
                       "want col %d row %d\n", v[0], v[1], v[2], v[3], d, c.sx / l.cell_w, c.sy / l.cell_h, c.mask, c.glyph,
                       c.x, c.y, c.w, c.h, want_col, want_row);
            misses++;
        }
    }
    return misses;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s <digital_frames.txt>\n", argv[0]);
        return 2;
    }
    FILE* f = fopen(argv[1], "r");
    if (!f) {
        fprintf(stderr, "cannot open %s\n", argv[1]);
        return 2;
    }
    digital::FlipClock* clocks[digital::VariantCount] = { NULL, NULL, NULL, NULL };
    bool layout_seen[digital::VariantCount] = { false, false, false, false };
    int bad = 0, total = 0, resets = 0, layouts = 0;
    for (char line[512]; fgets(line, sizeof(line), f);) {
        if (line[0] == '#' || line[0] == '\n')
            continue;
        char tag[8];
        int v[32];
        if (sscanf(line, "%7s", tag) != 1) {
            tag[0] = 0;
        }
        if (strcmp(tag, "I") == 0 && sscanf(line, "I %d %d %d %d", v, v + 1, v + 2, v + 3) == 4
                && v[0] >= 0 && v[0] < digital::VariantCount) {
            delete clocks[v[0]];
            clocks[v[0]] = new digital::FlipClock(v[0]);
            clocks[v[0]]->Reset(v[1], v[2], v[3]);
            resets++;
        } else if (strcmp(tag, "T") == 0 && sscanf(line, "T %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d",
                                                    v, v + 1, v + 2, v + 3, v + 4, v + 5, v + 6, v + 7, v + 8, v + 9, v + 10,
                                                    v + 11, v + 12, v + 13, v + 14, v + 15, v + 16, v + 17, v + 18, v + 19, v + 20) == 21
                && v[0] >= 0 && v[0] < digital::VariantCount) {
            layouts++;
            if (check_layout(v))
                layout_seen[v[0]] = true;
            else
                bad++;
        } else if (strcmp(tag, "P") == 0 && sscanf(line, "P %d %d %d %d %d %d %d %d %d %d", v, v + 1, v + 2, v + 3, v + 4,
                                                    v + 5, v + 6, v + 7, v + 8, v + 9) == 10
                   && v[0] >= 0 && v[0] < digital::VariantCount && clocks[v[0]] && layout_seen[v[0]]) {
            total++;
            bad += check_frame(*clocks[v[0]], v, bad);
        } else {
            fprintf(stderr, "bad or out-of-order line: %s", line);
            bad++;
        }
    }
    fclose(f);
    for (int i = 0; i < digital::VariantCount; i++)
        delete clocks[i];
    printf("digital golden vectors: %d resets, %d layouts, %d frames, %d mismatch(es)\n", resets, layouts, total, bad);
    return bad;
}
