// Resource ids of the calendars' bitmaps (CALENDAR1 / CALENDAR2): the original per-EXE ids, which
// collide between the seventeen EXEs, mapped into this build's id space by tools/export_assets.py.
// The model (calendar_model.h) speaks of the original ids only, so that the console tests can compare
// it with the recorded vectors without any resources; this is the one place the two meet.
#pragma once
#include "../app/i18n.h"
#include "../res/resource_ids.h"
#include "calendar_model.h"

namespace calendar_art {

// The plate and the plaque sheet carry English words - SUN..SAT over the day columns, JANUARY..
// DECEMBER on the month plaques - which the Japanese and the English UI show as they are (that is how
// the 2003 version showed them too).  The Simplified Chinese UI shows the two exports with the words
// in Chinese, same size, same key colour, same blit plans (tools/localize_calendar.py: id + 200).
inline int res_id(int variant, int bitmap_id) {
    static const int kIds[2][7] = {
        { IDR_CALENDAR1_BMP101, IDR_CALENDAR1_BMP102, IDR_CALENDAR1_BMP103, IDR_CALENDAR1_BMP104,
          IDR_CALENDAR1_BMP107, IDR_CALENDAR1_BMP108, IDR_CALENDAR1_BMP150 },
        { IDR_CALENDAR2_BMP101, IDR_CALENDAR2_BMP102, IDR_CALENDAR2_BMP103, IDR_CALENDAR2_BMP104,
          IDR_CALENDAR2_BMP107, IDR_CALENDAR2_BMP108, IDR_CALENDAR2_BMP150 },
    };
    static const int kChinese[2][7] = {             // 0: nothing of theirs is in Chinese
        { IDR_CALENDAR1_BMP301, 0, IDR_CALENDAR1_BMP303, 0, 0, 0, 0 },
        { IDR_CALENDAR2_BMP301, 0, IDR_CALENDAR2_BMP303, 0, 0, 0, 0 },
    };
    const int row = variant == 2 ? 1 : 0;          // the variants are numbered 1 and 2
    int i = 0;
    switch (bitmap_id) {
        case calendar::kPlate: i = 0; break;
        case calendar::kDigitSheet: i = 1; break;
        case calendar::kPlaqueSheet: i = 2; break;
        case calendar::kMemoPaper: i = 3; break;
        case calendar::kMemoButtons: i = 4; break;
        case calendar::kMemoDigits: i = 5; break;
        case calendar::kYearStrip: return kIds[row][6];               // not an original resource: 2000..2099
        default: return 0;
    }
    if (i18n::Current() == i18n::SimplifiedChinese && kChinese[row][i])
        return kChinese[row][i];
    return kIds[row][i];
}

inline int icon_id(int variant) {
    return variant == 2 ? IDR_CALENDAR2_ICON : IDR_CALENDAR1_ICON;
}

}  // namespace calendar_art
