#include "photostand.h"
#include "../app/image_file.h"
#include "../res/resource_ids.h"

namespace {

const int kIconIds[2] = { IDR_PHOTOSTAND1_ICON, IDR_PHOTOSTAND2_ICON };

// The originals' ids
enum { kMenuPick = 40001, kMenuFrameFirst = 40002, kMenuExit = 40005 };

// What the file dialog offers: every format image_file reads
const wchar_t* const kPicturePatterns = L"*.bmp;*.jpg;*.jpeg;*.png;*.gif;*.tif;*.tiff";

// One item of the tray menu: text, a radio dot when `radio`, marked when `checked`.
void AddItem(HMENU menu, const wchar_t* text, int id, bool radio, bool checked) {
    MENUITEMINFOW mi;
    memset(&mi, 0, sizeof(mi));
    mi.cbSize = sizeof(mi);
    mi.fMask = MIIM_FTYPE | MIIM_ID | MIIM_STRING | MIIM_STATE;
    mi.fType = radio ? MFT_RADIOCHECK : MFT_STRING;
    mi.fState = checked ? MFS_CHECKED : MFS_UNCHECKED;
    mi.wID = static_cast<UINT>(id);
    mi.dwTypeData = const_cast<wchar_t*>(text);
    InsertMenuItemW(menu, static_cast<UINT>(-1), TRUE, &mi);
}

}  // namespace

PhotoStand::PhotoStand(int variant)
    : variant_(variant), layout_(photostand::LayoutOf(variant)), style_(0) {
}

PhotoStand::~PhotoStand() {
}

int PhotoStand::icon_res_id() const {
    return kIconIds[variant_ == 1 ? 0 : 1];
}

// Every pixel of the frame is shown (the originals' window was opaque and blitted its strips with
// SRCCOPY): no colour key anywhere.
bool PhotoStand::LoadArt() {
    const int table[2][3] = {
        { IDR_PHOTOSTAND1_BMP101, IDR_PHOTOSTAND1_BMP102, IDR_PHOTOSTAND1_BMP103 },
        { IDR_PHOTOSTAND2_BMP101, IDR_PHOTOSTAND2_BMP102, IDR_PHOTOSTAND2_BMP103 }
    };
    gdi::Bitmap32* bitmaps[3] = { &plate_, &upright_, &across_ };
    for (int i = 0; i < 3; i++) {
        if (!gdi::load_bitmap(*bitmaps[i], table[variant_ == 1 ? 0 : 1][i], CLR_INVALID)) {
            app::Log(L"photostand%d: bitmap %d missing", variant_, photostand::kPlate + i);
            return false;
        }
    }
    // what the frame reads of the sheets: both hold three styles side by side / one below the other,
    // and the across strips are blitted wider than their bitmap (GDI leaves the rest alone)
    const int sheet = layout_.pitch * photostand::kStyleCount;
    if (upright_.width() < sheet || upright_.height() < layout_.height || across_.height() < sheet
            || across_.width() < layout_.width - 2 * layout_.strip) {
        app::Log(L"photostand%d: the sheets are too small for the frame (%dx%d, %dx%d)", variant_, upright_.width(),
                 upright_.height(), across_.width(), across_.height());
        return false;
    }
    return frame_.create(layout_.width, layout_.height);
}

const gdi::Bitmap32& PhotoStand::ArtOf(int bitmap_id) const {
    switch (bitmap_id) {
        case photostand::kStripsUpright: return upright_;
        case photostand::kStripsAcross: return across_;
        default: return plate_;
    }
}

void PhotoStand::Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy) {
    for (int j = 0; j < h; j++) {
        const int ty = y + j, ssy = sy + j;
        if (ty < 0 || ty >= frame_.height() || ssy < 0 || ssy >= src.height())
            continue;
        for (int i = 0; i < w; i++) {
            const int tx = x + i, ssx = sx + i;
            if (tx < 0 || tx >= frame_.width() || ssx < 0 || ssx >= src.width())
                continue;
            frame_.set_pixel(tx, ty, 0xFF000000 | (src.pixel(ssx, ssy) & 0xFFFFFF));
        }
    }
}

// The original's WM_PAINT: the back buffer white, the picture at its place, the four strips of the
// frame over it; the plate, a child window there, painted its own face on top.
void PhotoStand::Compose() {
    if (frame_.empty())
        return;
    uint32_t* pixels = frame_.pixels();
    const int count = frame_.width() * frame_.height();
    for (int i = 0; i < count; i++)
        pixels[i] = 0xFFFFFFFF;
    photostand::Blit plan[photostand::kMaxPlanBlits];
    // (the picture is asked for at the size it is shown: that is its place, as the originals placed
    // one that fitted)
    const int n = photostand::BuildPlan(layout_, style_, picture_.width(), picture_.height(), plan,
                                        photostand::kMaxPlanBlits);
    for (int i = 0; i < n; i++) {
        const photostand::Blit& b = plan[i];
        if (b.bmp == photostand::kPicture)
            Draw(b.x, b.y, b.w, b.h, picture_, b.sx, b.sy);
        else
            Draw(b.x, b.y, b.w, b.h, ArtOf(b.bmp), b.sx, b.sy);
    }
    const photostand::Blit face = photostand::PlateFace(layout_, style_, press_.looks_pressed(photostand::kPlate));
    Draw(face.x, face.y, face.w, face.h, plate_, face.sx, face.sy);
}

void PhotoStand::Refresh() {
    Compose();
    RenderFrame();
    int x = 0, y = 0;
    if (!picture_.empty()) {
        const photostand::Rect place = photostand::PlacePicture(layout_, picture_.width(), picture_.height());
        x = place.x;
        y = place.y;
    }
    app::Log(L"photostand: style=%d picture=%d %dx%d at %d,%d file=\"%s\" plate=%d", style_, picture_.empty() ? 0 : 1,
             picture_.width(), picture_.height(), x, y, file_.c_str(), press_.looks_pressed(photostand::kPlate) ? 1 : 0);
}

// A file that cannot be read leaves the stand white and its path kept - as the originals had it.
bool PhotoStand::ShowPicture() {
    picture_ = gdi::Bitmap32();
    int width = 0, height = 0;
    HRESULT hr = image_file::Probe(file_, &width, &height);
    if (SUCCEEDED(hr)) {
        const photostand::Rect place = photostand::PlacePicture(layout_, width, height);
        hr = image_file::Decode(file_, place.w, place.h, picture_);
    }
    if (FAILED(hr)) {
        app::Log(L"photostand%d: \"%s\" cannot be shown (0x%08lX)", variant_, file_.c_str(), static_cast<unsigned long>(hr));
        return false;
    }
    return true;
}

// The tray menu's pick.  (The Open dialog needs a foreground window, which the screenshot harness's
// private desktop has none of: there the harness starts the stand with --show picture=<path> instead.)
void PhotoStand::PickPicture() {
    std::wstring filter(i18n::Tr(i18n::S_photo_pictures));
    filter += L" (";
    filter += kPicturePatterns;
    filter.append(L")\0", 2);                      // (append with a length: a bare L"\0" would add nothing)
    filter += kPicturePatterns;
    filter.append(L"\0", 1);
    filter += i18n::Tr(i18n::S_photo_all_files);
    filter.append(L" (*.*)\0*.*\0", 11);
    filter.push_back(L'\0');
    std::vector<wchar_t> file(MAX_PATH);           // starts at the folder of the picture shown, if any
    wcsncpy(&file[0], file_.c_str(), MAX_PATH - 1);
    OPENFILENAMEW ofn;
    memset(&ofn, 0, sizeof(ofn));
    ofn.lStructSize = sizeof(ofn);
    ofn.hwndOwner = hwnd();
    ofn.lpstrFilter = filter.c_str();
    ofn.lpstrTitle = i18n::Tr(i18n::S_photo_pick_title);
    ofn.lpstrFile = &file[0];
    ofn.nMaxFile = MAX_PATH;
    ofn.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_HIDEREADONLY;
    if (!GetOpenFileNameW(&ofn))
        return;                                    // cancelled: nothing changes
    file_ = &file[0];
    const bool shown = ShowPicture();
    SavePrefs();
    Refresh();
    if (!shown)                                    // chosen on purpose: say so (a file read at start-up stays silent, as the originals were)
        app::MsgBox(hwnd(), i18n::S_photo_cannot_load, Title(), MB_ICONWARNING | MB_OK);
}

void PhotoStand::SetStyle(int style) {
    if (style < 0 || style >= photostand::kStyleCount || style == style_)
        return;
    style_ = style;
    SavePrefs();
    Refresh();
}

// The originals' keys in [photostand<n>]: type = the frame, file = the picture's path.
void PhotoStand::SavePrefs() {
    settings::SetInt(section().c_str(), L"type", style_);
    settings::SetStr(section().c_str(), L"file", file_);
}

void PhotoStand::OnCreated() {
    wchar_t name[32];
    swprintf(name, L"photostand%d", variant_);
    set_section(name);
    if (!LoadArt())
        return;
    Resize(layout_.width, layout_.height);
    RestorePositionPx(CenterOfScreen(app::S(layout_.width), app::S(layout_.height)));   // the original opened mid-screen
    TrayAttach(Title());
    style_ = settings::GetInt(section().c_str(), L"type", 0);
    if (style_ < 0 || style_ >= photostand::kStyleCount)
        style_ = 0;                               // the original's default frame
    file_ = settings::GetStr(section().c_str(), L"file", L"");
    // The screenshot harness: "--show picture=<path>" shows that file, as the pick does after its dialog
    if (app::opt().show.compare(0, 8, L"picture=") == 0)
        file_ = app::opt().show.substr(8);
    if (!file_.empty())
        ShowPicture();
    Refresh();
}

void PhotoStand::OnScaleChanged() {
    if (!frame_.empty())
        Resize(layout_.width, layout_.height);
}

void PhotoStand::OnPaint(gdi::Bitmap32& target) {
    if (frame_.empty())
        return;
    // composed at the logical size, then resampled as a whole
    if (app::scale().num == app::scale().den)
        target.copy_from(frame_);
    else
        gdi::resample(target, frame_, app::scale());
}

void PhotoStand::OnBuildMenu(HMENU menu, POINT /*screen*/) {
    AddItem(menu, i18n::Tr(i18n::S_photo_pick), kMenuPick, false, false);
    const i18n::StrId frames[photostand::kStyleCount] = { i18n::S_photo_frame1, i18n::S_photo_frame2,
                                                          i18n::S_photo_frame3 };
    for (int s = 0; s < photostand::kStyleCount; s++)
        AddItem(menu, i18n::Tr(frames[s]), kMenuFrameFirst + s, true, s == style_);
    AppendMenuW(menu, MF_SEPARATOR, 0, NULL);
    AddItem(menu, i18n::Tr(i18n::S_common_exit), kMenuExit, false, false);
}

void PhotoStand::OnCommand(int id) {
    if (id == kMenuPick)
        PickPicture();
    else if (id >= kMenuFrameFirst && id < kMenuFrameFirst + photostand::kStyleCount)
        SetStyle(id - kMenuFrameFirst);
    else if (id == kMenuExit)
        Close();
}

// The plate takes clicks; the rest of the frame is dragged by (the originals answered HTCAPTION
// everywhere of their own, the plate being a child window).
int PhotoStand::OnHitTest(POINT logical) {
    if (photostand::HitTest(layout_, style_, logical.x, logical.y) == 1)
        return HTCLIENT;
    return HTCAPTION;
}

bool PhotoStand::OnMessage(UINT msg, WPARAM, LPARAM lp, LRESULT* result) {
    POINT at = { GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
    const POINT p = app::ToLogical(at);
    const bool on_plate = photostand::HitTest(layout_, style_, p.x, p.y) == 1;
    switch (msg) {
    // (a quick second click arrives as WM_LBUTTONDBLCLK: on the plate it is a second press)
    case WM_LBUTTONDOWN:
    case WM_LBUTTONDBLCLK:
        press_.down(on_plate ? photostand::kPlate : 0);
        if (press_.pressed()) {                    // the plate shows pressed until it is released
            SetCapture(hwnd());
            Refresh();
        }
        *result = 0;
        return true;
    case WM_MOUSEMOVE:
        if (press_.move(on_plate ? photostand::kPlate : 0))
            Refresh();
        return false;
    case WM_LBUTTONUP:
        if (press_.pressed()) {
            const int id = press_.up();           // 0 = the cursor had left the plate: no click
            ReleaseCapture();
            Refresh();
            if (id)
                Close();                          // EXIT: the originals' plate destroyed its window
            *result = 0;
            return true;
        }
        return false;
    case WM_CAPTURECHANGED:                        // the capture was taken away mid-press
        if (press_.pressed()) {
            press_.cancel();
            Refresh();
        }
        return false;
    }
    return false;
}
