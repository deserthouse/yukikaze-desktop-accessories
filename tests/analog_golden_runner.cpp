// Compares analog::ComputeHand() with the vectors recorded from the original ANALOG0..3.EXE.
// Exit code = number of mismatching rows.
//     analog_golden_runner.exe tests/golden/analog_hands.txt
#include "../src/accessories/analog_hands.h"
#include <stdio.h>

int main(int argc, char** argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s <analog_hands.txt>\n", argv[0]);
        return 2;
    }
    FILE* f = fopen(argv[1], "r");
    if (!f) {
        fprintf(stderr, "cannot open %s\n", argv[1]);
        return 2;
    }
    int bad = 0, total = 0;
    for (char line[256]; fgets(line, sizeof(line), f);) {
        if (line[0] == '#' || line[0] == '\n')
            continue;
        int v[11];
        if (sscanf(line, "%d %d %d %d %d %d %d %d %d %d %d", v, v + 1, v + 2, v + 3, v + 4, v + 5, v + 6, v + 7,
                   v + 8, v + 9, v + 10) != 11) {
            fprintf(stderr, "bad line: %s", line);
            bad++;
            continue;
        }
        total++;
        POINT p[4];
        analog::ComputeHand(v[0], static_cast<analog::Hand>(v[1]), v[2], p);
        const int got[8] = { p[0].x, p[0].y, p[1].x, p[1].y, p[2].x, p[2].y, p[3].x, p[3].y };
        bool same = true;
        for (int i = 0; i < 8; i++)
            same = same && got[i] == v[3 + i];
        if (!same) {
            if (bad < 20)
                printf("MISMATCH variant %d hand %d deg %d: got %d %d %d %d %d %d %d %d want %d %d %d %d %d %d %d %d\n",
                       v[0], v[1], v[2], got[0], got[1], got[2], got[3], got[4], got[5], got[6], got[7],
                       v[3], v[4], v[5], v[6], v[7], v[8], v[9], v[10]);
            bad++;
        }
    }
    fclose(f);
    printf("analog golden vectors: %d rows, %d mismatch(es)\n", total, bad);
    return bad;
}
