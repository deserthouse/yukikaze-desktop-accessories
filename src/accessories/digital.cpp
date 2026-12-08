#include "digital.h"
#include "../res/resource_ids.h"

namespace {

const int kIconIds[digital::VariantCount] = { IDR_DIGITAL0_ICON, IDR_DIGITAL1_ICON, IDR_DIGITAL2_ICON, IDR_DIGITAL3_ICON };

// Bitmap ids of the original EXE, in order 101 102 104 106 107 ... 116, mapped to this build's resources.
#define DIGITAL_ROW(v) { IDR_DIGITAL##v##_BMP101, IDR_DIGITAL##v##_BMP102, IDR_DIGITAL##v##_BMP104, IDR_DIGITAL##v##_BMP106, \
                         IDR_DIGITAL##v##_BMP107, IDR_DIGITAL##v##_BMP108, IDR_DIGITAL##v##_BMP109, IDR_DIGITAL##v##_BMP110, \
                         IDR_DIGITAL##v##_BMP111, IDR_DIGITAL##v##_BMP112, IDR_DIGITAL##v##_BMP113, IDR_DIGITAL##v##_BMP114, \
                         IDR_DIGITAL##v##_BMP115, IDR_DIGITAL##v##_BMP116 }
const int kBitmapIds[digital::VariantCount][14] = { DIGITAL_ROW(0), DIGITAL_ROW(1), DIGITAL_ROW(2), DIGITAL_ROW(3) };
// columns of each digit sheet: the tens only ever show 0..2 / 0..5, the ones 0..9 (+ the day flap)
const int kSheetColumns[digital::DigitCount] = { 3, 11, 6, 10, 6, 10 };

enum { kMenuSettings = 40002, kMenuExit = 40001, kTimerTick = 1 };     // the original's ids
const UINT kTimerMs = 50;                                              // the original's timer period

// Original bitmap id -> resource id.  The ids are not contiguous (101 102 104 106 107 ... 116), so
// one explicit table beats arithmetic - an off-by-one here showed a mask where a glyph belongs.
int bitmap_res_id(int variant, int id) {
    static const int index_of[17] = { -1, 0, 1, -1, 2, -1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13 };   // by id 100..116
    const int index = id >= 100 && id <= 116 ? index_of[id - 100] : -1;
    return index < 0 ? 0 : kBitmapIds[variant][index];
}

}  // namespace

DigitalClock::DigitalClock(int variant)
    : variant_(variant), clock_(variant), has_frame_(false), fired_(-1) {
}

int DigitalClock::icon_res_id() const {
    return kIconIds[variant_];
}

// The plate is chroma-keyed like every sprite; the colon and the twelve digit sheets are opaque
// sources of the original's AND / OR blits.  Anything missing or of the wrong size leaves the
// window unshown rather than garbled.
bool DigitalClock::LoadArt() {
    const digital::Layout& layout = digital::LayoutOf(variant_);
    if (!gdi::load_bitmap(plate_, bitmap_res_id(variant_, 101), CLR_DEFAULT)
            || !gdi::load_bitmap(colon_, bitmap_res_id(variant_, 116), CLR_INVALID))
        return false;
    if (plate_.width() != layout.plate_w || plate_.height() != layout.plate_h
            || colon_.width() != layout.colon_w || colon_.height() != layout.colon_h)
        return false;
    for (int d = 0; d < digital::DigitCount; d++) {
        gdi::Bitmap32& mask = sheets_[2 * d];
        gdi::Bitmap32& glyph = sheets_[2 * d + 1];
        if (!gdi::load_bitmap(mask, bitmap_res_id(variant_, digital::kMaskIds[d]), CLR_INVALID)
                || !gdi::load_bitmap(glyph, bitmap_res_id(variant_, digital::kGlyphIds[d]), CLR_INVALID))
            return false;
        if (mask.width() != kSheetColumns[d] * layout.cell_w || mask.height() != 4 * layout.cell_h
                || glyph.width() != mask.width() || glyph.height() != mask.height())
            return false;
    }
    return frame_.create(plate_.width(), plate_.height());
}

// Exactly the original's frame: plate, colon (SRCCOPY), then per digit (destination AND mask) OR
// glyph.  The window region of the original was cut from the plate alone, so nothing is ever drawn
// onto a transparent plate pixel.
void DigitalClock::Compose(const digital::Plan& plan) {
    const digital::Layout& layout = digital::LayoutOf(variant_);
    frame_.copy_from(plate_);
    for (int j = 0; j < layout.colon_h; j++) {
        uint32_t* row = frame_.pixels() + static_cast<size_t>(layout.colon_y + j) * frame_.width() + layout.colon_x;
        for (int i = 0; i < layout.colon_w; i++)
            if (row[i] >> 24)
                row[i] = 0xFF000000 | (colon_.pixel(i, j) & 0xFFFFFF);
    }
    for (int d = 0; d < digital::DigitCount; d++) {
        const digital::Cell& c = plan.cell[d];
        const gdi::Bitmap32& mask = sheets_[2 * d];
        const gdi::Bitmap32& glyph = sheets_[2 * d + 1];
        for (int j = 0; j < c.h; j++) {
            uint32_t* row = frame_.pixels() + static_cast<size_t>(c.y + j) * frame_.width() + c.x;
            const uint32_t* m = mask.pixels() + static_cast<size_t>(c.sy + j) * mask.width() + c.sx;
            const uint32_t* g = glyph.pixels() + static_cast<size_t>(c.sy + j) * glyph.width() + c.sx;
            for (int i = 0; i < c.w; i++) {
                if (row[i] >> 24)
                    row[i] = 0xFF000000 | ((row[i] & m[i]) | g[i]);
            }
        }
    }
    has_frame_ = true;
}

void DigitalClock::PresentPlan(const digital::Plan& plan) {
    shown_ = plan;
    Compose(plan);
    RenderFrame();
}

void DigitalClock::OnCreated() {
    wchar_t name[32];
    swprintf(name, L"digital%d", variant_);
    set_section(name);
    // The original saved these into analog.dat but read digital.dat, so its settings never came
    // back; every accessory here keeps its own section.
    prefs_.topmost = settings::GetInt(section().c_str(), L"topmost", 0) != 0;
    prefs_.alarm = settings::GetInt(section().c_str(), L"alarm", 0) != 0;
    prefs_.sound = settings::GetInt(section().c_str(), L"sound", 0);
    prefs_.hour = settings::GetInt(section().c_str(), L"hour", 15);
    prefs_.minute = settings::GetInt(section().c_str(), L"minute", 0);
    if (!LoadArt()) {
        app::Log(L"digital%d: art missing or not of the expected size", variant_);
        return;
    }
    Resize(plate_.width(), plate_.height());
    RestorePositionPx(BottomRightOfWorkArea(app::S(plate_.width()), app::S(plate_.height())));
    SetTopmost(prefs_.topmost);
    TrayAttach(Title());

    SYSTEMTIME t = app::now();
    if (app::opt().fixed_frame >= 0) {
        // screenshot harness: freeze what the screen shows `fixed_frame` repaints (0..3) after the
        // clock reached `t` - still the previous second, its digits that far into their flap.
        SYSTEMTIME before = t;
        app::AddSeconds(&before, -1);
        clock_.Reset(before.wHour, before.wMinute, before.wSecond);
        for (int i = 0; i < app::opt().fixed_frame; i++)
            clock_.Frame(t.wHour, t.wMinute, t.wSecond);        // advance the counters, show nothing
        PresentPlan(clock_.Frame(t.wHour, t.wMinute, t.wSecond));
        return;
    }
    clock_.Reset(t.wHour, t.wMinute, t.wSecond);
    SetTimerMs(kTimerTick, kTimerMs);
    PresentPlan(clock_.Frame(t.wHour, t.wMinute, t.wSecond));
    if (app::opt().show == L"settings")
        OpenSettings(false);                 // screenshot harness: modeless copy
}

void DigitalClock::OnScaleChanged() {
    if (!plate_.empty())
        Resize(plate_.width(), plate_.height());
}

void DigitalClock::OnPaint(gdi::Bitmap32& target) {
    if (!has_frame_)
        return;
    // composed at the logical size, then resampled as a whole
    if (app::scale().num == app::scale().den)
        target.copy_from(frame_);
    else
        gdi::resample(target, frame_, app::scale());
}

void DigitalClock::OnTimer(int id) {
    if (id != kTimerTick)
        return;
    const SYSTEMTIME t = app::now();
    // the original repainted 20 times a second regardless; only a changing digit is worth a frame
    const digital::Plan& plan = clock_.Frame(t.wHour, t.wMinute, t.wSecond);
    if (!plan.Equals(shown_))
        PresentPlan(plan);
    // fires once during the alarm minute (the original restarted the wave file on every 50 ms tick
    // of that minute's first second)
    if (prefs_.alarm && t.wHour == prefs_.hour && t.wMinute == prefs_.minute) {
        const int minute = (t.wHour << 8) | t.wMinute;
        if (fired_ != minute) {
            fired_ = minute;
            clock_settings::Play(prefs_.sound);
        }
    }
}

void DigitalClock::OnBuildMenu(HMENU menu, POINT /*screen*/) {
    AppendMenuW(menu, MF_STRING, kMenuSettings, i18n::Tr(i18n::S_common_settings));
    AppendMenuW(menu, MF_SEPARATOR, 0, NULL);
    AppendMenuW(menu, MF_STRING, kMenuExit, i18n::Tr(i18n::S_common_exit));
}

void DigitalClock::OnCommand(int id) {
    if (id == kMenuSettings) {
        OpenSettings(true);
    } else if (id == kMenuExit) {
        Close();
    }
}

void DigitalClock::SavePrefs() {
    settings::SetInt(section().c_str(), L"topmost", prefs_.topmost ? 1 : 0);
    settings::SetInt(section().c_str(), L"alarm", prefs_.alarm ? 1 : 0);
    settings::SetInt(section().c_str(), L"sound", prefs_.sound);
    settings::SetInt(section().c_str(), L"hour", prefs_.hour);
    settings::SetInt(section().c_str(), L"minute", prefs_.minute);
}

void DigitalClock::OpenSettings(bool modal) {
    clock_settings::Prefs prefs = prefs_;
    if (clock_settings::Show(hwnd(), modal, &prefs)) {
        prefs_ = prefs;
        SavePrefs();
        SetTopmost(prefs_.topmost);
    }
}
