// Resource ids of the calendars' bitmaps (CALENDAR1 / CALENDAR2): the original per-EXE ids, which
// collide between the seventeen EXEs, mapped into this build's id space by tools/export_assets.py.
// The model (calendar_model.h) speaks of the original ids only, so that the console tests can compare
// it with the recorded vectors without any resources; this is the one place the two meet.
#pragma once
#include "../res/resource_ids.h"
#include "calendar_model.h"

namespace calendar_art {

inline int res_id(int variant, int bitmap_id) {
    static const int kIds[2][7] = {
        { IDR_CALENDAR1_BMP101, IDR_CALENDAR1_BMP102, IDR_CALENDAR1_BMP103, IDR_CALENDAR1_BMP104,
          IDR_CALENDAR1_BMP107, IDR_CALENDAR1_BMP108, IDR_CALENDAR1_BMP150 },
        { IDR_CALENDAR2_BMP101, IDR_CALENDAR2_BMP102, IDR_CALENDAR2_BMP103, IDR_CALENDAR2_BMP104,
          IDR_CALENDAR2_BMP107, IDR_CALENDAR2_BMP108, IDR_CALENDAR2_BMP150 },
    };
    const int row = variant == 2 ? 1 : 0;          // the variants are numbered 1 and 2
    switch (bitmap_id) {
        case calendar::kPlate: return kIds[row][0];
        case calendar::kDigitSheet: return kIds[row][1];
        case calendar::kPlaqueSheet: return kIds[row][2];
        case calendar::kMemoPaper: return kIds[row][3];
        case calendar::kMemoButtons: return kIds[row][4];
        case calendar::kMemoDigits: return kIds[row][5];
        case calendar::kYearStrip: return kIds[row][6];              // not an original resource: 2000..2099
        default: return 0;
    }
}

inline int icon_id(int variant) {
    return variant == 2 ? IDR_CALENDAR2_ICON : IDR_CALENDAR1_ICON;
}

}  // namespace calendar_art
