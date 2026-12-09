#include "calculator.h"
#include "../res/resource_ids.h"

namespace {

const int kIconIds[calculator::kVariantCount] = { IDR_CALCULATOR1_ICON, IDR_CALCULATOR2_ICON };

// Original bitmap id -> this build's resource.  The ids are not contiguous (101 .. 105, 109), so
// one explicit step beats arithmetic.
int bitmap_res_id(int variant, int id) {
    const int table[calculator::kVariantCount][6] = {
        { IDR_CALCULATOR1_BMP101, IDR_CALCULATOR1_BMP102, IDR_CALCULATOR1_BMP103, IDR_CALCULATOR1_BMP104,
          IDR_CALCULATOR1_BMP105, IDR_CALCULATOR1_BMP109 },
        { IDR_CALCULATOR2_BMP101, IDR_CALCULATOR2_BMP102, IDR_CALCULATOR2_BMP103, IDR_CALCULATOR2_BMP104,
          IDR_CALCULATOR2_BMP105, IDR_CALCULATOR2_BMP109 }
    };
    int index;
    switch (id) {
        case calculator::kBody: index = 0; break;
        case calculator::kBodyPressed: index = 1; break;
        case calculator::kExitSheet: index = 2; break;
        case calculator::kDigitSheet: index = 3; break;
        case calculator::kGlyphSheet: index = 4; break;
        case calculator::kStartPicture: index = 5; break;
        default: return 0;
    }
    return table[variant == 1 ? 0 : 1][index];
}

enum { kMenuExit = 40001, kTimerPowerOn = 1, kTimerKey = 2 };    // the exit id is the original's
const UINT kPowerOnMs = 1000;                                    // the original: one second of the start-up picture
const UINT kKeyMs = 50;                                          // ... and a keyboard press held this long

}  // namespace

Calculator::Calculator(int variant)
    : variant_(variant), layout_(calculator::LayoutOf(variant)), calc_(calculator::LayoutOf(variant).digits), key_down_(0),
      powered_(false) {
}

Calculator::~Calculator() {
}

int Calculator::icon_res_id() const {
    return kIconIds[variant_ == 1 ? 0 : 1];
}

// The body and the start-up picture are chroma-keyed (exactly the pixels equal to (0, 0) vanish, as
// the originals' regions were cut); the sheets are opaque sources.  The originals cut the window
// region from the START-UP picture, so wherever that is keyed the face lies outside the window too
// (thirteen stray pixels of CALCULATOR1's body, among them one isolated speck).
bool Calculator::LoadArt() {
    struct Piece {
        int id;
        gdi::Bitmap32* bmp;
        COLORREF key;
    } pieces[] = {
        { calculator::kBody, &body_, CLR_DEFAULT }, { calculator::kBodyPressed, &body_pressed_, CLR_INVALID },
        { calculator::kExitSheet, &exit_sheet_, CLR_INVALID }, { calculator::kDigitSheet, &digits_, CLR_INVALID },
        { calculator::kGlyphSheet, &glyphs_, CLR_INVALID }, { calculator::kStartPicture, &start_, CLR_DEFAULT }
    };
    for (int i = 0; i < 6; i++) {
        if (!gdi::load_bitmap(*pieces[i].bmp, bitmap_res_id(variant_, pieces[i].id), pieces[i].key)) {
            app::Log(L"calculator%d: bitmap %d missing", variant_, pieces[i].id);
            return false;
        }
    }
    if (body_.width() != layout_.width || body_.height() != layout_.height
            || body_pressed_.width() != layout_.width || body_pressed_.height() != layout_.height
            || start_.width() != layout_.width || start_.height() != layout_.height) {
        app::Log(L"calculator%d: the face is not %dx%d (body %dx%d, pressed %dx%d, start picture %dx%d)", variant_,
                 layout_.width, layout_.height, body_.width(), body_.height(), body_pressed_.width(), body_pressed_.height(),
                 start_.width(), start_.height());
        return false;
    }
    for (int y = 0; y < layout_.height; y++) {
        for (int x = 0; x < layout_.width; x++) {
            if (!start_.opaque(x, y))
                body_.set_pixel(x, y, 0);
        }
    }
    return frame_.create(layout_.width, layout_.height);
}

const gdi::Bitmap32& Calculator::ArtOf(int bitmap_id) const {
    switch (bitmap_id) {
        case calculator::kBodyPressed: return body_pressed_;
        case calculator::kExitSheet: return exit_sheet_;
        case calculator::kDigitSheet: return digits_;
        case calculator::kGlyphSheet: return glyphs_;
        default: return body_;
    }
}

void Calculator::Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy, unsigned rop) {
    for (int j = 0; j < h; j++) {
        const int ty = y + j, ssy = sy + j;
        if (ty < 0 || ty >= frame_.height() || ssy < 0 || ssy >= src.height())
            continue;
        for (int i = 0; i < w; i++) {
            const int tx = x + i, ssx = sx + i;
            if (tx < 0 || tx >= frame_.width() || ssx < 0 || ssx >= src.width() || !frame_.opaque(tx, ty))
                continue;
            uint32_t c = frame_.pixel(tx, ty) & 0xFFFFFF, s = src.pixel(ssx, ssy) & 0xFFFFFF;
            if (rop == calculator::kRopSrcCopy)
                c = s;
            else if (rop == calculator::kRopSrcAnd)
                c &= s;
            else
                c |= s;
            frame_.set_pixel(tx, ty, 0xFF000000 | c);
        }
    }
}

// The original's frame: its back buffer was the face (or the start-up picture) and the plan was
// blitted onto it; the keys, child windows there, painted their own faces on top.
void Calculator::Compose() {
    if (frame_.empty())
        return;
    frame_.copy_from(powered_ ? body_ : start_);
    calculator::Blit plan[calculator::kMaxPlanBlits];
    int count = 0;
    calculator::BuildPlan(layout_, calc_.display(), calc_.line_b(), calc_.line_c(), calc_.mark_m(), calc_.mark_e(), powered_,
                          plan, calculator::kMaxPlanBlits, &count);
    // (plan[0] is the picture itself, already there; plan[count - 1] is the present, which is not a blit)
    for (int i = 1; i + 1 < count; i++) {
        const calculator::Blit& b = plan[i];
        Draw(b.x, b.y, b.w, b.h, ArtOf(b.bmp), b.sx, b.sy, b.rop);
    }
    for (int i = 0; i < calculator::kKeyCount; i++) {
        const bool held = press_.looks_pressed(layout_.key[i].id) || key_down_ == layout_.key[i].id;
        if (powered_) {
            const calculator::Blit face = calculator::KeyFace(layout_, i, held);
            Draw(face.x, face.y, face.w, face.h, ArtOf(face.bmp), face.sx, face.sy, face.rop);
        } else if (layout_.key[i].id == calculator::kExit) {
            // under the start-up picture only EXIT keeps its own face; no key looks pressed, none answers
            const calculator::Blit face = calculator::KeyFace(layout_, i, false);
            Draw(face.x, face.y, face.w, face.h, exit_sheet_, face.sx, face.sy, face.rop);
        }
    }
}

void Calculator::Refresh() {
    Compose();
    RenderFrame();
    app::Log(L"calculator: powered=%d display=\"%S\" b=\"%S\" c=\"%S\" m=%d e=%d held=%d press=%d", powered_ ? 1 : 0,
             calc_.display(), calc_.line_b(), calc_.line_c(), calc_.mark_m() ? 1 : 0, calc_.mark_e() ? 1 : 0, key_down_,
             press_.pressed());                      // (press: the key under the mouse, for the screenshot harness)
}

void Calculator::Press(int key_id) {
    if (key_id == calculator::kExit) {              // (EXIT answered under the start-up picture too)
        Close();
        return;
    }
    if (!powered_)
        return;
    calc_.Press(key_id);
    Refresh();
}

void Calculator::OnCreated() {
    wchar_t name[32];
    swprintf(name, L"calculator%d", variant_);
    set_section(name);
    if (!LoadArt())
        return;
    Resize(layout_.width, layout_.height);
    RestorePositionPx(CenterOfScreen(app::S(layout_.width), app::S(layout_.height)));   // the original opened mid-screen
    TrayAttach(Title());
    if (app::opt().show == L"on") {                 // screenshot harness: no start-up picture
        powered_ = true;
    } else if (app::opt().show != L"splash") {      // ... or nothing but the start-up picture
        SetTimerMs(kTimerPowerOn, kPowerOnMs);
    }
    Refresh();
}

void Calculator::OnScaleChanged() {
    if (!frame_.empty())
        Resize(layout_.width, layout_.height);
}

void Calculator::OnPaint(gdi::Bitmap32& target) {
    if (frame_.empty())
        return;
    // composed at the logical size, then resampled as a whole
    if (app::scale().num == app::scale().den)
        target.copy_from(frame_);
    else
        gdi::resample(target, frame_, app::scale());
}

void Calculator::OnTimer(int id) {
    if (id == kTimerPowerOn) {
        KillTimerId(kTimerPowerOn);
        powered_ = true;
        Refresh();
    } else if (id == kTimerKey && key_down_) {
        const int key = key_down_;                  // a keyboard press showed for its moment: now it acts
        key_down_ = 0;
        Refresh();
        Press(key);
    }
}

void Calculator::OnBuildMenu(HMENU menu, POINT /*screen*/) {
    AppendMenuW(menu, MF_STRING, kMenuExit, i18n::Tr(i18n::S_common_exit));
}

void Calculator::OnCommand(int id) {
    if (id == kMenuExit)
        Close();
}

// The keys take clicks; the rest of the face is dragged by (the originals' window answered
// HTCAPTION everywhere of its own, the keys being child windows).
int Calculator::OnHitTest(POINT logical) {
    if (powered_ && calculator::KeyAt(layout_, logical.x, logical.y))
        return HTCLIENT;
    return HTCAPTION;
}

bool Calculator::OnMessage(UINT msg, WPARAM wp, LPARAM lp, LRESULT* result) {
    POINT at = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
    const POINT p = app::ToLogical(at);
    switch (msg) {
    case WM_KEYDOWN: {
        if (key_down_)
            return false;                           // one press at a time (auto-repeat included)
        const int key = calculator::KeyForVk(static_cast<unsigned>(wp), GetKeyState(VK_SHIFT) < 0,
                                             GetKeyState(VK_CONTROL) < 0);
        if (!key)
            return false;
        key_down_ = key;
        Refresh();
        SetTimerMs(kTimerKey, kKeyMs);
        *result = 0;
        return true;
    }
    case WM_KILLFOCUS:
        if (key_down_) {                            // the window lost the focus mid-press: let go
            key_down_ = 0;
            Refresh();
        }
        return false;
    // (a quick second click arrives as WM_LBUTTONDBLCLK: on a key it is a second press)
    case WM_LBUTTONDOWN:
    case WM_LBUTTONDBLCLK:
        press_.down(powered_ ? calculator::KeyAt(layout_, p.x, p.y) : 0);
        if (press_.pressed()) {                     // the key shows pressed until it is released
            SetCapture(hwnd());
            Refresh();
        }
        *result = 0;
        return true;
    case WM_MOUSEMOVE:
        if (press_.move(powered_ ? calculator::KeyAt(layout_, p.x, p.y) : 0)) {   // a pressed key follows the cursor
            Refresh();
        }
        return false;
    case WM_LBUTTONUP:
        if (press_.pressed()) {
            const int id = press_.up();             // 0 = the cursor had left the key
            ReleaseCapture();
            Refresh();
            if (id)
                Press(id);
            *result = 0;
            return true;
        }
        return false;
    case WM_CAPTURECHANGED:                         // the capture was taken away mid-press
        if (press_.pressed()) {
            press_.cancel();
            Refresh();
        }
        return false;
    }
    return false;
}
