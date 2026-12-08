#include "analog.h"
#include "../res/resource_ids.h"

namespace {
const int kDialIds[analog::VariantCount] = { IDR_ANALOG0_BMP103, IDR_ANALOG1_BMP103, IDR_ANALOG2_BMP103, IDR_ANALOG3_BMP103 };
const int kIconIds[analog::VariantCount] = { IDR_ANALOG0_ICON, IDR_ANALOG1_ICON, IDR_ANALOG2_ICON, IDR_ANALOG3_ICON };
enum { kMenuSettings = 40005, kMenuExit = 40006, kTimerTick = 1 };     // the original's ids
}

AnalogClock::AnalogClock(int variant)
    : variant_(variant), shown_(-1), fired_(-1) {
}

int AnalogClock::icon_res_id() const {
    return kIconIds[variant_];
}

void AnalogClock::LoadDial() {
    if (gdi::load_bitmap(dial_, kDialIds[variant_], CLR_DEFAULT) && !dial_.empty()) {
        frame_.create(dial_.width(), dial_.height());
        canvas_.create(dial_.width(), dial_.height());
    }
}

// The original started in the bottom-right corner of the work area; keep that as the default.
POINT AnalogClock::DefaultPosition() const {
    RECT work;
    if (!SystemParametersInfoW(SPI_GETWORKAREA, 0, &work, 0)) {
        work.left = work.top = 0;
        work.right = GetSystemMetrics(SM_CXSCREEN);
        work.bottom = GetSystemMetrics(SM_CYSCREEN);
    }
    POINT p = { work.right - app::S(dial_.width()), work.bottom - app::S(dial_.height()) };
    return p;
}

void AnalogClock::OnCreated() {
    wchar_t name[32];
    swprintf(name, L"analog%d", variant_);
    set_section(name);
    prefs_.topmost = settings::GetInt(section().c_str(), L"topmost", 0) != 0;
    prefs_.alarm = settings::GetInt(section().c_str(), L"alarm", 0) != 0;
    prefs_.sound = settings::GetInt(section().c_str(), L"sound", 0);
    prefs_.hour = settings::GetInt(section().c_str(), L"hour", 15);
    prefs_.minute = settings::GetInt(section().c_str(), L"minute", 0);
    LoadDial();
    if (dial_.empty())
        return;
    Resize(dial_.width(), dial_.height());
    RestorePositionPx(DefaultPosition());
    SetTopmost(prefs_.topmost);
    TrayAttach(Title());
    SetTimerMs(kTimerTick, 1000);
    RenderFrame();
    if (app::opt().show == L"settings")
        OpenSettings(false);                 // screenshot harness: modeless copy
}

void AnalogClock::OnScaleChanged() {
    if (!dial_.empty())
        Resize(dial_.width(), dial_.height());
}

void AnalogClock::DrawHand(analog::Hand hand, int deg, bool outlined) {
    POINT p[4];
    analog::ComputeHand(variant_, hand, deg, p);
    // hour and minute needles: white outline + black fill; the second needle is all black
    gdi::Pen pen(CreatePen(PS_SOLID, 1, outlined ? RGB(255, 255, 255) : RGB(0, 0, 0)));
    gdi::Brush brush(CreateSolidBrush(RGB(0, 0, 0)));
    gdi::ScopedSelect<HPEN> select_pen(canvas_.dc(), pen);
    gdi::ScopedSelect<HBRUSH> select_brush(canvas_.dc(), brush);
    const int old_mode = SetPolyFillMode(canvas_.dc(), WINDING);
    Polygon(canvas_.dc(), p, 4);
    SetPolyFillMode(canvas_.dc(), old_mode);
}

void AnalogClock::OnPaint(gdi::Bitmap32& target) {
    const SYSTEMTIME t = app::now();
    // composed at the logical size, then resampled as a whole: face and needles scale identically
    canvas_.copy_rgb_from(dial_);
    DrawHand(analog::HandHour, analog::HourDeg(t.wHour, t.wMinute), true);
    DrawHand(analog::HandMinute, analog::MinuteDeg(t.wMinute), true);
    DrawHand(analog::HandSecond, analog::MinuteDeg(t.wSecond), false);
    canvas_.commit(frame_, dial_);
    if (app::scale().num == app::scale().den)
        target.copy_from(frame_);
    else
        gdi::resample(target, frame_, app::scale());
    shown_ = (t.wHour << 16) | (t.wMinute << 8) | t.wSecond;
}

void AnalogClock::OnTimer(int id) {
    if (id != kTimerTick)
        return;
    const SYSTEMTIME t = app::now();
    if (((t.wHour << 16) | (t.wMinute << 8) | t.wSecond) != shown_)
        RenderFrame();
    // fires once during the alarm minute however the 1 s timer drifts (the original needed a tick
    // to land exactly on second 0)
    if (prefs_.alarm && t.wHour == prefs_.hour && t.wMinute == prefs_.minute) {
        const int minute = (t.wHour << 8) | t.wMinute;
        if (fired_ != minute) {
            fired_ = minute;
            clock_settings::Play(prefs_.sound);
        }
    }
}

void AnalogClock::OnBuildMenu(HMENU menu, POINT /*screen*/) {
    AppendMenuW(menu, MF_STRING, kMenuSettings, i18n::Tr(i18n::S_common_settings));
    AppendMenuW(menu, MF_SEPARATOR, 0, NULL);
    AppendMenuW(menu, MF_STRING, kMenuExit, i18n::Tr(i18n::S_common_exit));
}

void AnalogClock::OnCommand(int id) {
    if (id == kMenuSettings) {
        OpenSettings(true);
    } else if (id == kMenuExit) {
        Close();
    }
}

void AnalogClock::SavePrefs() {
    settings::SetInt(section().c_str(), L"topmost", prefs_.topmost ? 1 : 0);
    settings::SetInt(section().c_str(), L"alarm", prefs_.alarm ? 1 : 0);
    settings::SetInt(section().c_str(), L"sound", prefs_.sound);
    settings::SetInt(section().c_str(), L"hour", prefs_.hour);
    settings::SetInt(section().c_str(), L"minute", prefs_.minute);
}

void AnalogClock::OpenSettings(bool modal) {
    clock_settings::Prefs prefs = prefs_;
    if (clock_settings::Show(hwnd(), modal, &prefs)) {
        prefs_ = prefs;
        SavePrefs();
        SetTopmost(prefs_.topmost);
    }
}
