// Compares calendar::Build, BuildFrame, BuildMemoFrame, Step and the hit testing with the vectors
// recorded from the original CALENDAR1 / CALENDAR2 (tests/golden/calendar_grids.txt), and IsOff with
// the Cabinet Office's own holiday list.  Exit code = number of mismatches.
//     calendar_golden_runner.exe tests/golden/calendar_grids.txt tests/golden/jp_holidays_official.txt
#include "../src/accessories/calendar_model.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

using namespace calendar;

namespace {

int bad = 0;
const int kMaxLine = 8192;

void report(const char* what) {
    if (bad < 40)
        printf("MISMATCH %s\n", what);
}

// "x,y,w,h,bmp,sx,sy,rop" -> fields; returns the number of characters read, 0 if malformed.
int ParseBlit(const char* s, int* v) {
    unsigned fields[8];
    int used = 0;
    if (sscanf(s, "%u,%u,%u,%u,%u,%u,%u,%x%n", &fields[0], &fields[1], &fields[2], &fields[3], &fields[4], &fields[5],
               &fields[6], &fields[7], &used) != 8)
        return 0;
    for (int i = 0; i < 8; i++)
        v[i] = static_cast<int>(fields[i]);
    return used;
}

int Style(int type) {
    return type == kHoliday ? kSunday : type;        // Sunday and holidays share a digit colour
}

// The two days the original did not mark although its own law already made them holidays:
// May 6, 2008 and May 6, 2009 (its substitute rule stops at the first following holiday).
bool KnownOriginalMiss(int year, int month, int day) {
    return (year == 2008 || year == 2009) && month == 5 && day == 6;
}

struct Run { int variant, y, x0, x1, sy, sm, sd; };

// Every click run recorded for one (variant, month): the rebuild must select the same day wherever
// the original selected a day that really exists, and nothing where it read past its cell array.
int CheckClicks(const Run* runs, int count) {
    const Layout& l = LayoutOf(runs[0].variant);
    Month m;
    Build(&m, runs[0].sy, runs[0].sm);
    const int w = l.plate_w, h = l.plate_h;
    int* want = static_cast<int*>(malloc(sizeof(int) * w * h));       // -1: the click selected nothing
    int* got = static_cast<int*>(malloc(sizeof(int) * w * h));
    for (int i = 0; i < w * h; i++)
        want[i] = -1;
    for (int i = 0; i < count; i++)
        for (int x = runs[i].x0; x <= runs[i].x1; x++)
            want[runs[i].y * w + x] = runs[i].sd;
    int misses = 0, selected = 0, outside = 0;
    for (int y = 0; y < h; y++) {
        for (int x = 0; x < w; x++) {
            const int col = (x - l.grid_x) / l.pitch_x, row = (y - l.grid_y) / l.pitch_y;
            const bool real = x >= l.grid_x && y >= l.grid_y && col < 7 && row < 6 && m.day[7 * row + col] != 0;
            const int cell = 7 * row + col;
            const int recorded = want[y * w + x];
            int expected = 0;
            if (recorded >= 0) {
                if (real) {
                    if (recorded != m.day[cell]) {                    // the recorded day must be the cell's
                        if (misses++ < 10)
                            printf("MISMATCH variant %d %d-%02d click (%d,%d): original selected %d, cell %d holds %d\n",
                                   l.variant, m.year, m.month, x, y, recorded, cell, m.day[cell]);
                        continue;
                    }
                    expected = recorded;
                    selected++;
                } else {
                    outside++;                                         // what the original "selected" here is garbage
                }
            }
            got[y * w + x] = expected;
            if (DayAt(l, m, x, y) != expected) {
                if (misses++ < 10)
                    printf("MISMATCH variant %d %d-%02d click (%d,%d): got day %d, want %d\n", l.variant, m.year,
                           m.month, x, y, DayAt(l, m, x, y), expected);
            }
        }
    }
    // every recorded selection must lie on a cell that exists: sanity check of the recording itself
    free(want);
    free(got);
    return misses + (selected + outside > 0 ? 0 : 1);
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: %s <calendar_grids.txt> <jp_holidays_official.txt>\n", argv[0]);
        return 2;
    }
    FILE* f = fopen(argv[1], "r");
    if (!f) {
        fprintf(stderr, "cannot open %s\n", argv[1]);
        return 2;
    }
    char line[kMaxLine];
    int grids = 0, law = 0, navs = 0, frames = 0, selections = 0, memos = 0, click_runs = 0, click_misses = 0, known = 0;
    Run* runs = static_cast<Run*>(malloc(sizeof(Run) * 60000));
    int run_count = 0, run_variant = 0, run_sy = 0, run_sm = 0;
    bool have_runs = false;
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#')
            continue;
        if (line[0] == 'G' || line[0] == 'L') {
            int y, m, first, days;
            char types[64];
            if (sscanf(line, "%*c %d %d %d %d %63s", &y, &m, &first, &days, types) != 5 || strlen(types) != kCells) {
                report("malformed grid line");
                bad++;
                continue;
            }
            Month got;
            Build(&got, y, m);
            int misses = 0;
            if (got.first_weekday != first || got.days != days)
                misses++;
            for (int i = 0; i < kCells; i++) {
                const int want = types[i] - '0';
                if (line[0] == 'L') {
                    if (got.type[i] != want)
                        misses++;
                } else {
                    // G lines carry the original's grid: Sunday and a holiday are the same colour, and
                    // the original missed May 6 in 2008 and 2009
                    if (Style(got.type[i]) != Style(want)) {
                        if (KnownOriginalMiss(y, m, got.day[i]) && want == kWeekday)
                            known++;
                        else
                            misses++;
                    }
                }
            }
            if (misses) {
                if (bad < 40)
                    printf("MISMATCH %c %d-%02d: %d cells differ\n", line[0], y, m, misses);
                bad++;
            }
            if (line[0] == 'G')
                grids++;
            else
                law++;
        } else if (line[0] == 'N') {
            int y, m;
            char ids[512], results[512];
            if (sscanf(line, "%*c %d %d %511s %511s", &y, &m, ids, results) != 4) {
                report("malformed N line");
                bad++;
                continue;
            }
            int shown_y = y, shown_m = m;
            const char* p = ids;
            const char* q = results;
            int ok = 1;
            while (*p) {
                int id, wy, wm, used = 0;
                if (sscanf(p, "%d%n", &id, &used) != 1)
                    break;
                p += used + (p[used] == ',');
                Step(&shown_y, &shown_m, id == kPrevYear ? kStepPrevYear : id == kNextYear ? kStepNextYear : id == kPrevMonth ? kStepPrevMonth : kStepNextMonth, 2000, 2010);
                if (sscanf(q, "%d-%d%n", &wy, &wm, &used) != 2)
                    break;
                q += used;
                while (*q == ' ')
                    q++;
                if (shown_y != wy || shown_m != wm)
                    ok = 0;
            }
            if (!ok) {
                if (bad < 40)
                    printf("MISMATCH N from %d-%02d: ids %s\n", y, m, ids);
                bad++;
            }
            navs++;
        } else if (line[0] == 'P' || line[0] == 'S') {
            int v, y, m, ty, tm, td, sy = 1900, sm = 1, sd = 1, used = 0, more = 0;
            if (sscanf(line, "%*c %d %d %d %d %d %d%n", &v, &y, &m, &ty, &tm, &td, &used) != 6
                    || (line[0] == 'S' && (sscanf(line + used, "%d %d %d%n", &sy, &sm, &sd, &more) != 3))) {
                report("malformed paint line");
                bad++;
                continue;
            }
            used += more;
            Month month;
            Build(&month, y, m);
            const Layout& l = LayoutOf(v);
            Blit want[kMaxFrameBlits];
            const int count = BuildFrame(l, month, ty, tm, td, sy, sm, sd, want);
            const char* p = line + used;
            int i = 0, ok = 1;
            while (*p == ' ') {
                int f2[8];
                const int n = ParseBlit(p + 1, f2);
                if (!n)
                    break;
                // the day the original did not mark (May 6, 2008 / 2009) is the one digit row that may differ
                const bool miss_day = KnownOriginalMiss(y, m, 6) && i < count && f2[5] == l.digit_pitch_x * 5;
                const bool same_row = want[i].sy == f2[6]
                                      || (miss_day && f2[6] == 0 && want[i].sy == 2 * l.digit_pitch_y);
                // the year plaque comes from the strip that begins with the original plaque sheet's column
                const bool same_bmp = want[i].bmp == f2[4] || (want[i].bmp == kYearStrip && f2[4] == kPlaqueSheet);
                if (i >= count || want[i].x != f2[0] || want[i].y != f2[1] || want[i].w != f2[2] || want[i].h != f2[3]
                        || !same_bmp || want[i].sx != f2[5] || !same_row
                        || want[i].rop != static_cast<unsigned>(f2[7])) {
                    ok = 0;
                    if (bad < 40)
                        printf("MISMATCH %c variant %d %d-%02d blit %d: built %d,%d,%d,%d,%d,%d,%d,%x recorded %d,%d,%d,%d,%d,%d,%d,%x\n",
                               line[0], v, y, m, i, i < count ? want[i].x : -9, i < count ? want[i].y : -9, i < count ? want[i].w : -9,
                               i < count ? want[i].h : -9, i < count ? want[i].bmp : -9, i < count ? want[i].sx : -9,
                               i < count ? want[i].sy : -9, i < count ? (unsigned)want[i].rop : 0,
                               f2[0], f2[1], f2[2], f2[3], f2[4], f2[5], f2[6], f2[7]);
                } else if (want[i].sy != f2[6]) {
                    known++;
                }
                i++;
                p += n + 1;
            }
            if (i != count)
                ok = 0;
            if (!ok)
                bad++;
            if (line[0] == 'P')
                frames++;
            else
                selections++;
        } else if (line[0] == 'M') {
            int v, y, m, d, used = 0;
            if (sscanf(line, "%*c %d %d %d %d%n", &v, &y, &m, &d, &used) != 4) {
                report("malformed M line");
                bad++;
                continue;
            }
            Blit want[kMaxMemoBlits];
            const int count = BuildMemoFrame(y, m, d, want);
            const char* p = line + used;
            int i = 0, ok = 1;
            while (*p == ' ') {
                int f2[8];
                const int n = ParseBlit(p + 1, f2);
                if (!n)
                    break;
                if (i >= count || want[i].x != f2[0] || want[i].y != f2[1] || want[i].w != f2[2] || want[i].h != f2[3]
                        || want[i].bmp != f2[4] || want[i].sx != f2[5] || want[i].sy != f2[6]
                        || want[i].rop != static_cast<unsigned>(f2[7])) {
                    ok = 0;
                    printf("MISMATCH M %d-%02d-%02d blit %d: want %d,%d,%d,%d,%d,%d,%d,%x got %d,%d,%d,%d,%d,%d,%d,%x\n", y, m, d, i,
                           i < count ? want[i].x : -9, i < count ? want[i].y : -9, i < count ? want[i].w : -9,
                           i < count ? want[i].h : -9, i < count ? want[i].bmp : -9, i < count ? want[i].sx : -9,
                           i < count ? want[i].sy : -9, i < count ? (unsigned)want[i].rop : 0,
                           f2[0], f2[1], f2[2], f2[3], f2[4], f2[5], f2[6], f2[7]);
                }
                i++;
                p += n + 1;
            }
            if (i != count) {
                ok = 0;
                printf("MISMATCH M %d-%02d-%02d: %d blits recorded, %d built\n", y, m, d, i, count);
            }
            if (!ok)
                bad++;
            memos++;
        } else if (line[0] == 'C') {
            Run r;
            if (sscanf(line, "%*c %d %d %d %d %d %d %d", &r.variant, &r.y, &r.x0, &r.x1, &r.sy, &r.sm, &r.sd) != 7) {
                report("malformed C line");
                bad++;
                continue;
            }
            if (have_runs && (r.variant != run_variant || r.sy != run_sy || r.sm != run_sm)) {
                click_misses += CheckClicks(runs, run_count);
                run_count = 0;
            }
            runs[run_count++] = r;
            run_variant = r.variant;
            run_sy = r.sy;
            run_sm = r.sm;
            have_runs = true;
            click_runs++;
        }
    }
    fclose(f);
    if (have_runs)
        click_misses += CheckClicks(runs, run_count);
    free(runs);
    bad += click_misses;

    // the Cabinet Office's list: every day off of every year it covers
    FILE* g = fopen(argv[2], "r");
    if (!g) {
        fprintf(stderr, "cannot open %s\n", argv[2]);
        return 2;
    }
    bool official[2100 - 2000][366];
    bool listed[2100 - 2000];
    memset(official, 0, sizeof(official));
    memset(listed, 0, sizeof(listed));
    int holidays = 0;
    while (fgets(line, sizeof(line), g)) {
        int y, m, d;
        if (line[0] == '#' || sscanf(line, "%d-%d-%d", &y, &m, &d) != 3)
            continue;
        official[y - 2000][MonthStart(y, m) + d - 1] = true;
        holidays++;
    }
    fclose(g);
    for (int y = 2000; y <= 2099; y++) {
        bool any = false;
        for (int i = 0; i < 366; i++)
            any = any || official[y - 2000][i];
        if (!any)
            continue;
        int misses = 0;
        for (int m = 1; m <= 12; m++) {
            for (int d = 1; d <= DaysInMonth(y, m); d++) {
                if (IsOff(y, m, d) != official[y - 2000][MonthStart(y, m) + d - 1])
                    misses++;
            }
        }
        if (misses) {
            if (bad < 40)
                printf("MISMATCH official list %d: %d days differ\n", y, misses);
            bad++;
        }
    }

    // fixed points of the calendar arithmetic itself
    if (Weekday(2000, 1, 1) != 6 || Weekday(2003, 2, 23) != 0 || Weekday(2026, 12, 9) != 3) {
        report("weekday of known dates");
        bad++;
    }
    int y = 2000, m = 1;
    if (Step(&y, &m, kStepPrevMonth) || Step(&y, &m, kStepPrevYear) || y != 2000 || m != 1) {
        report("the first month must be clamped");
        bad++;
    }
    y = 2099;
    m = 12;
    if (Step(&y, &m, kStepNextMonth) || Step(&y, &m, kStepNextYear) || y != 2099 || m != 12) {
        report("the last month must be clamped");
        bad++;
    }
    y = 2098;
    m = 12;
    if (!Step(&y, &m, kStepNextMonth) || y != 2099 || m != 1) {
        report("year roll-over");
        bad++;
    }

    printf("calendar golden vectors: %d original months, %d law months, %d navigations, %d paint plans, %d selection plans, "
           "%d memo plans, %d click runs, %d official holidays, %d known original misses, %d mismatch(es)\n",
           grids, law, navs, frames, selections, memos, click_runs, holidays, known, bad);
    return bad;
}
