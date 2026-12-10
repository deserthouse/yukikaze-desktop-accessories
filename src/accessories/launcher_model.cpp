#include "launcher_model.h"
#include <stdio.h>
#include <sstream>

namespace launcher {

namespace {

const KindInfo kKinds[kButtons] = {
    { L"analog", "analog%d.exe", "clock", 4, 0 },
    { L"digital", "digital%d.exe", "clock", 4, 0 },
    { L"calendar", "calendar%d.exe", "calendar", 2, 1 },
    { L"calculator", "calculator%d.exe", "calculator", 2, 1 },
    { L"mailcheck", "mailcheck.exe", "mailcheck", 0, -1 },
    { L"mascot", "mascot.exe", "mascot", 0, -1 },
    { L"photostand", "photostand%d.exe", "photostand", 2, 1 },
    { L"wallpaper", "wallpaper.exe", "wallpaper", 0, -1 },
    { L"sliding", "slide.exe", "puzzle", 0, -1 },
    { L"rounding", "round.exe", "puzzle", 0, -1 },
};

// Where each button reads its tile in the two 240 x 24 sheets
const int kTileX[kButtons] = { 0, 24, 48, 72, 168, 144, 96, 120, 192, 216 };

bool valid(int button) {
    return button >= 0 && button < kButtons;
}

}  // namespace

const KindInfo& Info(int button) {
    return kKinds[valid(button) ? button : 0];
}

Rect ButtonRect(int button) {
    Rect r = { 25 + kButton * (button % 5), 5 + kButton * (button / 5), kButton, kButton };
    return r;
}

int ButtonAt(int x, int y) {
    for (int i = 0; i < kButtons; i++) {
        const Rect r = ButtonRect(i);
        if (x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h)
            return i;
    }
    return -1;
}

int HitTest(int x, int y) {
    if (x < 0 || y < 0 || x >= kWidth || y >= kHeight)
        return -1;
    return ButtonAt(x, y) >= 0 ? 1 : 2;
}

Blit Background() {
    const Blit b = { 0, 0, kWidth, kHeight, kBackground, 0, 0, kRopSrcCopy };
    return b;
}

bool PressedLook(unsigned item_state) {
    return (item_state & (kOdsSelected | kOdsFocus)) == (kOdsSelected | kOdsFocus);
}

Blit Face(int button, bool pressed) {
    const Blit b = { 0, 0, kButton, kButton, pressed ? kPressed : kShown, kTileX[button], 0, kRopSrcCopy };
    return b;
}

int Variants(int button) {
    const int n = Info(button).variants;
    return n > 0 ? n : 1;
}

int DefaultType(int button) {
    return Info(button).variants == 4 ? 2 : 0;
}

int MenuFirst(int button) {
    const int n = Info(button).variants;
    return n == 4 ? kMenuSizeFirst : n == 2 ? kMenuBigFirst : 0;
}

int MenuCount(int button) {
    const int first = MenuFirst(button);
    return first ? Info(button).variants : 0;
}

int RadioEntry(int button, int type) {
    const int first = MenuFirst(button);
    return first ? first + type : 0;
}

int TypeOfEntry(int button, int id) {
    const int first = MenuFirst(button);
    if (!first || id < first)
        return -1;
    const int type = id - first;
    return type < Info(button).variants ? type : -1;
}

bool OriginalProgram(int button, int type, std::string* file, std::string* folder) {
    const KindInfo& k = Info(button);
    if (k.variants > 0 && (type < 0 || type >= k.variants))
        return false;
    char text[64];
    if (k.numbered >= 0)
        snprintf(text, sizeof(text), k.program, k.numbered + type);
    else
        snprintf(text, sizeof(text), "%s", k.program);
    *file = text;
    *folder = k.folder;
    return true;
}

bool Accessory(int button, int type, std::wstring* name) {
    const KindInfo& k = Info(button);
    if (k.variants > 0 && (type < 0 || type >= k.variants))
        return false;
    *name = k.name;
    if (k.numbered >= 0) {                   // (this MinGW's library has no std::to_wstring)
        std::wostringstream out;
        out << (k.numbered + type);
        *name += out.str();
    }
    return true;
}

bool InArchive(int button) {
    return button >= 0 && button <= kPhotoStand;
}

bool Greyed(int button) {
    return !InArchive(button);
}

namespace {

// x * num / den, halves rounded away from zero (as MulDiv rounds)
int scaled(int x, int num, int den) {
    const int sign = x < 0 ? -1 : 1;
    return sign * (x * sign * num + den / 2) / den;
}

}  // namespace

unsigned GreyedPixel(unsigned colour) {
    const int red = (colour >> 16) & 0xFF, green = (colour >> 8) & 0xFF, blue = colour & 0xFF;
    const int lum = (77 * red + 151 * green + 28 * blue) >> 8;          // the weights add up to 256
    const int face = kButtonFace & 0xFF;
    const int value = face + scaled(lum - face, kGreyedContrast, 100);
    return static_cast<unsigned>(value | (value << 8) | (value << 16));
}

void Dragged(Edges* window, const Edges& bounds, int margin) {
    if (window->left < bounds.left + margin) {
        window->right += bounds.left - window->left;
        window->left = bounds.left;
    }
    if (window->top < bounds.top + margin) {
        window->bottom += bounds.top - window->top;
        window->top = bounds.top;
    }
    if (window->right > bounds.right - margin) {
        window->left += bounds.right - window->right;
        window->right = bounds.right;
    }
    if (window->bottom > bounds.bottom - margin) {
        window->top += bounds.bottom - window->bottom;
        window->bottom = bounds.bottom;
    }
}

}  // namespace launcher
