#include "calculator_model.h"
#include "../win_compat.h"

namespace calculator {

namespace {

const char kOpChar[4] = { '+', '-', '*', '/' };

// The original's layouts, read from its code through the emulator (tools/golden_vectors.py, the T and
// K lines of tests/golden/calculator_frames.txt, which the console test checks these against).
const Layout kLayouts[kVariantCount] = {
    {   // CALCULATOR1: 315 x 191, nine characters on the display
        315, 191, 9, 16,
        {
            { 100, 35, 130, 28, 15 }, { 101, 65, 130, 28, 15 }, { 102, 95, 130, 28, 15 }, { 103, 125, 130, 28, 15 },
            { 104, 155, 130, 28, 15 }, { 105, 35, 110, 28, 15 }, { 106, 65, 110, 28, 15 }, { 107, 95, 110, 28, 15 },
            { 108, 125, 110, 28, 15 }, { 109, 155, 110, 28, 15 }, { 110, 218, 150, 61, 15 }, { 111, 218, 130, 28, 15 },
            { 112, 218, 101, 28, 15 }, { 113, 218, 70, 28, 15 }, { 114, 35, 150, 61, 15 }, { 115, 118, 150, 28, 15 },
            { 116, 168, 150, 28, 15 }, { 117, 251, 110, 28, 15 }, { 118, 251, 130, 28, 15 }, { 119, 251, 90, 28, 15 },
            { 120, 251, 70, 28, 15 }, { 121, 185, 130, 28, 15 }, { 122, 185, 110, 28, 15 }, { 130, 250, 174, 38, 14 }
        },
        15,
        232, 21, 39, 18, 22,
        152, 19, 23, 230, 253,
        55, 39, 54, 0, 8, 7,
        40, 74, 10, 17,
        7, 10, 11, 8
    },
    {   // CALCULATOR2: 190 x 115, five characters
        190, 115, 5, 19,
        {
            { 100, 21, 79, 17, 8 }, { 101, 39, 79, 17, 8 }, { 102, 57, 79, 17, 8 }, { 103, 75, 79, 17, 8 },
            { 104, 93, 79, 17, 8 }, { 105, 21, 67, 17, 8 }, { 106, 39, 67, 17, 8 }, { 107, 57, 67, 17, 8 },
            { 108, 75, 67, 17, 8 }, { 109, 93, 67, 17, 8 }, { 110, 132, 91, 37, 8 }, { 111, 132, 79, 17, 8 },
            { 112, 132, 61, 17, 8 }, { 113, 132, 43, 17, 8 }, { 114, 21, 91, 37, 8 }, { 115, 71, 91, 17, 8 },
            { 116, 102, 91, 17, 8 }, { 117, 152, 67, 17, 8 }, { 118, 152, 79, 17, 8 }, { 119, 152, 55, 17, 8 },
            { 120, 152, 43, 17, 8 }, { 121, 111, 79, 17, 8 }, { 122, 111, 67, 17, 8 }, { 130, 151, 105, 23, 9 }
        },
        10,
        142, 13, 24, 10, 13,
        88, 11, 14, 140, 154,
        33, 24, 33, 0, 5, 4,
        26, 46, 5, 9,
        4, 5, 6, 5
    }
};

void Normalize(Decimal* a) {
    while (a->count > 0 && a->digit[a->count - 1] == 0)
        a->count--;                                  // leading zeros
    while (a->count > 1 && a->digit[0] == 0) {       // trailing zeros
        for (int i = 1; i < a->count; i++)
            a->digit[i - 1] = a->digit[i];
        a->count--;
        a->exp++;
    }
    if (a->count == 0) {
        a->neg = 0;
        a->exp = 0;
    }
}

int DigitAt(const Decimal& a, int exp) {
    return exp >= a.exp && exp < a.exp + a.count ? a.digit[exp - a.exp] : 0;
}

int CompareAbs(const Decimal& a, const Decimal& b) {
    if (a.count == 0 || b.count == 0)
        return a.count == b.count ? 0 : a.count == 0 ? -1 : 1;
    const int top_a = a.exp + a.count, top_b = b.exp + b.count;
    if (top_a != top_b)
        return top_a > top_b ? 1 : -1;
    const int low = a.exp < b.exp ? a.exp : b.exp;
    for (int e = top_a - 1; e >= low; e--) {
        const int da = DigitAt(a, e), db = DigitAt(b, e);
        if (da != db)
            return da > db ? 1 : -1;
    }
    return 0;
}

// |a| - |b| with |a| >= |b| and both over the same range of exponents (the division's integers).
void SubAbs(Decimal* out, const Decimal& a, const Decimal& b) {
    int borrow = 0;
    const int high = a.exp + a.count;
    for (int e = a.exp; e < high; e++) {
        int s = DigitAt(a, e) - DigitAt(b, e) - borrow;
        if (s < 0) {
            s += 10;
            borrow = 1;
        } else {
            borrow = 0;
        }
        out->digit[e - a.exp] = static_cast<unsigned char>(s);
    }
    out->count = a.count;
    out->exp = a.exp;
}

bool IsZero(const Decimal& a) {
    return a.count == 0;
}

void Negate(Decimal* a) {
    if (a->count)
        a->neg = !a->neg;
}

}  // namespace

const Layout& LayoutOf(int variant) {
    return kLayouts[variant == 1 ? 0 : 1];
}

int KeyAt(const Layout& layout, int x, int y) {
    for (int i = 0; i < kKeyCount; i++) {
        const KeyRect& k = layout.key[i];
        if (x >= k.x && x < k.x + k.w && y >= k.y && y < k.y + k.h)
            return k.id;
    }
    return 0;
}

int KeyIndex(const Layout& layout, int id) {
    for (int i = 0; i < kKeyCount; i++) {
        if (layout.key[i].id == id)
            return i;
    }
    return -1;
}

int KeyForVk(unsigned vk, bool shift, bool control) {
    // digits: the top row (Shift + 5 is %) and the pad
    if (vk >= '0' && vk <= '9')
        return vk == '5' && shift ? kPercent : kDigit0 + static_cast<int>(vk - '0');
    if (vk >= VK_NUMPAD0 && vk <= VK_NUMPAD9)
        return kDigit0 + static_cast<int>(vk - VK_NUMPAD0);
    if (vk == VK_RETURN)
        return kEquals;
    if (vk == VK_ESCAPE)
        return kAllClear;
    if (vk == VK_DELETE)
        return kClear;
    if (vk == 'C')
        return control ? kMemoryClear : 0;
    if (vk == 'R')
        return control ? kMemoryRecall : 0;
    if (vk == VK_MULTIPLY || (vk == VK_OEM_1 && shift))
        return kTimes;
    if (vk == VK_ADD)
        return control ? kMemoryPlus : kPlus;
    if (vk == VK_SUBTRACT)
        return control ? kMemoryMinus : kMinus;
    if (vk == VK_DECIMAL || vk == VK_OEM_PERIOD)
        return kPoint;
    if (vk == VK_DIVIDE || vk == VK_OEM_2)
        return kDivide;
    if (vk == VK_OEM_PLUS)
        return control ? kMemoryPlus : shift ? kPlus : 0;
    if (vk == VK_OEM_MINUS)
        return control ? kMemoryMinus : shift ? kEquals : kMinus;
    return 0;
}

int GlyphColumn(const Layout& layout, char c) {
    if (c >= '0' && c <= '9')
        return layout.glyph_pitch * (c - '0');
    switch (c) {
        case '.': return layout.glyph_pitch * 10;
        case '+': return layout.glyph_pitch * 11;
        case '-': return layout.glyph_pitch * 12;
        case '*': return layout.glyph_pitch * 13;
        case '/': return layout.glyph_pitch * 14;
        case '=': return layout.glyph_pitch * 15;
        case '%': return layout.glyph_pitch * 16;
        default: return -1;
    }
}

bool BuildPlan(const Layout& L, const char* display, const char* line_b, const char* line_c,
               bool mark_m, bool mark_e, bool powered, Blit* plan, int max_blits, int* count) {
    const int shown = static_cast<int>(strlen(display));
    const int fit_b = static_cast<int>(strlen(line_b)) < L.tape_chars ? static_cast<int>(strlen(line_b)) : L.tape_chars;
    const int fit_c = static_cast<int>(strlen(line_c)) < L.tape_chars ? static_cast<int>(strlen(line_c)) : L.tape_chars;
    const int needed = 2 + (powered ? shown + 2 + 4 * (fit_b + fit_c) : 0);
    if (needed > max_blits)
        return false;
    int n = 0;
    plan[n].x = 0; plan[n].y = 0; plan[n].w = L.width; plan[n].h = L.height;
    plan[n].bmp = powered ? kBody : kStartPicture; plan[n].sx = 0; plan[n].sy = 0; plan[n].rop = kRopSrcCopy;
    n++;
    if (powered) {
        const int length = static_cast<int>(strlen(display));
        int x = L.digit_x, sx = L.sheet_x;
        for (int i = 0; i < length; i++) {                // from the right: character i ...
            const char c = display[length - 1 - i];
            int sy;
            if (c == '.')
                sy = L.point_y;
            else if (c == '-' || c == 'E')
                sy = L.minus_y;
            else if (c >= '0' && c <= '9')
                sy = L.digit_row * (c - '0');
            else
                sy = -1;
            if (sy >= 0) {
                plan[n].x = x; plan[n].y = L.digit_y; plan[n].w = L.digit_w; plan[n].h = L.digit_h;
                plan[n].bmp = kDigitSheet; plan[n].sx = sx; plan[n].sy = sy; plan[n].rop = kRopSrcCopy;
                n++;
            }
            x -= L.digit_dx;
            sx -= L.sheet_dx;
        }
        if (mark_m) {
            plan[n].x = L.mark_x; plan[n].y = L.mark_m_y; plan[n].w = L.mark_size; plan[n].h = L.mark_size;
            plan[n].bmp = kDigitSheet; plan[n].sx = L.mark_m_sx; plan[n].sy = L.point_y; plan[n].rop = kRopSrcCopy;
            n++;
        }
        if (mark_e) {
            plan[n].x = L.mark_x; plan[n].y = L.mark_e_y; plan[n].w = L.mark_size; plan[n].h = L.mark_size;
            plan[n].bmp = kDigitSheet; plan[n].sx = L.mark_e_sx; plan[n].sy = L.point_y; plan[n].rop = kRopSrcCopy;
            n++;
        }
        const char* lines[2] = { line_b, line_c };
        for (int l = 0; l < 2; l++) {
            const int len = static_cast<int>(strlen(lines[l]));
            const int first = len > L.tape_chars ? len - L.tape_chars : 0;     // a long line shows its end
            for (int i = first; i < len; i++) {
                const int column = GlyphColumn(L, lines[l][i]);
                if (column < 0)
                    continue;
                for (int pass = 0; pass < 2; pass++) {                        // the mask, then the ink
                    plan[n].x = L.tape_x + (i - first) * L.tape_dx; plan[n].y = L.tape_y + l * L.tape_dy;
                    plan[n].w = L.glyph_w; plan[n].h = L.glyph_h; plan[n].bmp = kGlyphSheet;
                    plan[n].sx = column; plan[n].sy = pass ? L.glyph_dy : 0;
                    plan[n].rop = pass ? kRopSrcPaint : kRopSrcAnd;
                    n++;
                }
            }
        }
    }
    // the back buffer goes to the window
    plan[n].x = 0; plan[n].y = 0; plan[n].w = L.width; plan[n].h = L.height;
    plan[n].bmp = -1; plan[n].sx = 0; plan[n].sy = 0; plan[n].rop = kRopSrcCopy;
    n++;
    *count = n;
    return true;
}

Blit KeyFace(const Layout& layout, int index, bool pressed) {
    const KeyRect& k = layout.key[index];
    Blit b;
    b.x = k.x; b.y = k.y; b.w = k.w; b.h = k.h;
    if (k.id == kExit) {
        b.bmp = kExitSheet; b.sx = 0; b.sy = pressed ? layout.exit_pressed_y : 0;
    } else {
        b.bmp = pressed ? kBodyPressed : kBody; b.sx = k.x; b.sy = k.y;
    }
    b.rop = kRopSrcCopy;
    return b;
}

// ------------------------------------------------------------------ arithmetic

void Zero(Decimal* out) {
    out->neg = 0;
    out->count = 0;
    out->exp = 0;
    memset(out->digit, 0, sizeof(out->digit));
}

bool FromText(Decimal* out, const char* text) {
    Zero(out);
    const char* p = text;
    if (*p == '-') {
        out->neg = 1;
        p++;
    }
    unsigned char digits[40];
    int count = 0, decimals = -1;
    for (; *p; p++) {
        if (*p == '.') {
            if (decimals >= 0)
                return false;
            decimals = 0;
        } else if (*p >= '0' && *p <= '9') {
            if (count == 40)
                return false;
            digits[count++] = static_cast<unsigned char>(*p - '0');
            if (decimals >= 0)
                decimals++;
        } else {
            return false;
        }
    }
    if (count == 0)
        return false;
    for (int i = 0; i < count; i++)                     // least significant first
        out->digit[i] = digits[count - 1 - i];
    out->count = count;
    out->exp = decimals > 0 ? -decimals : 0;
    Normalize(out);
    return true;
}

// `a` rounded half up so that nothing below the power `min_exp` is left.
void RoundTo(Decimal* out, const Decimal& a, int min_exp) {
    if (a.count == 0 || a.exp >= min_exp) {
        *out = a;
        return;
    }
    const int cut = min_exp - a.exp;                    // digits dropped
    if (cut >= a.count) {                               // nothing of it stays
        const bool up = cut - 1 < a.count && a.digit[cut - 1] >= 5;
        Zero(out);
        if (up) {
            out->digit[0] = 1;
            out->count = 1;
            out->exp = min_exp;
            out->neg = a.neg;
        }
        return;
    }
    *out = a;
    out->count -= cut;
    out->exp = min_exp;
    for (int i = 0; i < out->count; i++)
        out->digit[i] = a.digit[cut + i];
    if (a.digit[cut - 1] >= 5) {
        int i = 0;
        while (i < 40) {
            if (i == out->count) {
                out->digit[i++] = 1;
                out->count++;
                break;
            }
            if (++out->digit[i] < 10)
                break;
            out->digit[i++] = 0;
        }
    }
    Normalize(out);
}

void Round(Decimal* out, const Decimal& a, int digits) {
    if (a.count <= digits) {
        *out = a;
        return;
    }
    Decimal r;
    RoundTo(&r, a, a.exp + (a.count - digits));
    *out = r;
}

bool Add(Decimal* out, const Decimal& a, const Decimal& b) {
    if (a.count == 0) {
        *out = b;
        return true;
    }
    if (b.count == 0) {
        *out = a;
        return true;
    }
    // Both to the lowest exponent either of them uses, as two digit arrays over the same range.
    // More than forty digits below the most significant one are dropped: no operand keeps more
    // than sixteen, so they can never reach the precision (and dropping them only lowers a value,
    // which cannot turn "just below half" into half for a rounding half up).
    int low = a.exp < b.exp ? a.exp : b.exp;
    const int high = a.exp + a.count > b.exp + b.count ? a.exp + a.count : b.exp + b.count;
    if (high - low > 40)
        low = high - 40;
    unsigned char da[40], db[40];
    memset(da, 0, sizeof(da));
    memset(db, 0, sizeof(db));
    for (int k = 0; k < a.count; k++) {
        const int at = a.exp - low + k;
        if (at < 40)
            da[at] = a.digit[k];
    }
    for (int k = 0; k < b.count; k++) {
        const int at = b.exp - low + k;
        if (at < 40)
            db[at] = b.digit[k];
    }
    int n = a.exp + a.count > b.exp + b.count ? a.exp + a.count : b.exp + b.count;
    n -= low;
    if (n > 40)
        n = 40;
    Decimal r;
    Zero(&r);
    if (a.neg == b.neg) {                               // magnitudes added
        int carry = 0;
        for (int i = 0; i < n; i++) {
            const int s = da[i] + db[i] + carry;
            r.digit[i] = static_cast<unsigned char>(s % 10);
            carry = s / 10;
        }
        if (carry) {
            if (n == 40)
                return false;
            r.digit[n++] = static_cast<unsigned char>(carry);
        }
        r.neg = a.neg;
    } else {                                            // the smaller magnitude taken from the greater
        int order = 0;
        for (int i = n - 1; i >= 0 && !order; i--)
            order = da[i] > db[i] ? 1 : da[i] < db[i] ? -1 : 0;
        if (order == 0) {
            Zero(out);                                  // the two cancel
            return true;
        }
        const unsigned char* greater = order > 0 ? da : db;   // (rpcndr.h #defines `small`)
        const unsigned char* lesser = order > 0 ? db : da;
        int borrow = 0;
        for (int i = 0; i < n; i++) {
            int s = greater[i] - lesser[i] - borrow;
            if (s < 0) {
                s += 10;
                borrow = 1;
            } else {
                borrow = 0;
            }
            r.digit[i] = static_cast<unsigned char>(s);
        }
        r.neg = order > 0 ? a.neg : b.neg;
    }
    r.count = n;
    r.exp = low;
    Normalize(&r);
    *out = r;
    return true;
}

bool Multiply(Decimal* out, const Decimal& a, const Decimal& b) {
    Decimal r;
    Zero(&r);
    if (a.count && b.count) {
        if (a.count + b.count > 40)
            return false;
        int acc[41];
        for (int i = 0; i <= a.count + b.count; i++)
            acc[i] = 0;
        for (int i = 0; i < a.count; i++)
            for (int j = 0; j < b.count; j++)
                acc[i + j] += a.digit[i] * b.digit[j];
        for (int i = 0; i < a.count + b.count; i++) {
            acc[i + 1] += acc[i] / 10;
            r.digit[i] = static_cast<unsigned char>(acc[i] % 10);
        }
        r.count = a.count + b.count;
        r.exp = a.exp + b.exp;
        r.neg = a.neg ^ b.neg;
        Normalize(&r);
    }
    *out = r;
    return true;
}

bool Divide(Decimal* out, const Decimal& a, const Decimal& b) {
    if (b.count == 0)
        return false;
    Decimal r;
    Zero(&r);
    if (a.count) {
        // Long division of the mantissas, one quotient digit per step, the dividend followed by zeros
        // and the remainder smaller than the divisor (both plain integers here).  It stops at eighteen
        // significant digits, or earlier when the division ends exactly.  After P steps the digits
        // formed are floor(mantissa(a) * 10^k / mantissa(b)) with k = max(0, P - a.count).
        Decimal divisor = b;
        divisor.exp = 0;
        Decimal rem;
        Zero(&rem);
        int quotient[48];
        int produced = 0, significant = 0;
        const int limit = (a.count > b.count + 18 ? a.count : b.count + 18) + 1;
        for (int p = 0; p < limit && significant < 18; p++) {
            const int next = p < a.count ? a.digit[a.count - 1 - p] : 0;
            if (rem.count) {                            // rem = rem * 10 + next
                for (int i = rem.count; i > 0; i--)
                    rem.digit[i] = rem.digit[i - 1];
                rem.digit[0] = static_cast<unsigned char>(next);
                rem.count++;
            } else if (next) {
                rem.digit[0] = static_cast<unsigned char>(next);
                rem.count = 1;
            }
            int digit = 0;
            while (CompareAbs(rem, divisor) >= 0) {
                SubAbs(&rem, rem, divisor);
                while (rem.count && rem.digit[rem.count - 1] == 0)
                    rem.count--;
                digit++;
            }
            quotient[produced++] = digit;
            if (digit)
                significant++;
            if (rem.count == 0 && p + 1 >= a.count)
                break;                                  // exact: nothing is left to bring down
        }
        const int zeros = produced > a.count ? produced - a.count : 0;
        for (int i = 0; i < produced; i++)
            r.digit[i] = static_cast<unsigned char>(quotient[produced - 1 - i]);
        r.count = produced;
        r.exp = a.exp - b.exp - zeros;                  // power of the last digit
        r.neg = a.neg ^ b.neg;
        Normalize(&r);
    }
    *out = r;
    return true;
}

int Apply(Decimal* out, const Decimal& a, const Decimal& b, int op) {
    Decimal r;
    switch (op) {
        case 0:
            if (!Add(&r, a, b))
                return -1;
            break;
        case 1: {
            Decimal n = b;
            Negate(&n);
            if (!Add(&r, a, n))
                return -1;
            break;
        }
        case 2:
            if (!Multiply(&r, a, b))
                return -1;
            break;
        case 3:
            if (!Divide(&r, a, b))
                return 0;
            break;
        default:
            Zero(&r);
            break;
    }
    Round(out, r, kPrecision);
    return 1;
}

bool ToText(const Decimal& a, int width, char* out, int size) {
    if (size < width + 2)
        return false;
    if (a.count == 0) {
        strcpy(out, "0");
        return true;
    }
    Decimal value = a;                                  // (the text is built from the digits as stored: tidy them)
    Normalize(&value);
    const int budget = width - value.neg;               // characters left for the digits and the point
    const int top = value.exp + value.count - 1;        // power of the leading digit
    if (top + 1 > budget)
        return false;
    // decimal places that fit: "0." takes two of the budget, an integer part of top + 1 digits
    // takes top + 2 with the point
    int places = budget - 2 - (top > 0 ? top : 0);
    if (places < 0)
        places = 0;
    Decimal r;
    RoundTo(&r, value, -places);
    if (r.count == 0) {
        strcpy(out, "0");
        return true;
    }
    const int rtop = r.exp + r.count - 1;
    if (rtop + 1 > budget)
        return false;                                   // rounding carried into one digit too many
    int n = 0;
    if (r.neg)
        out[n++] = '-';
    for (int p = rtop > 0 ? rtop : 0; p >= 0; p--)      // the integer part
        out[n++] = static_cast<char>('0' + DigitAt(r, p));
    if (r.exp < 0) {                                    // the fraction (no trailing zero is stored)
        out[n++] = '.';
        for (int p = -1; p >= r.exp; p--)
            out[n++] = static_cast<char>('0' + DigitAt(r, p));
    }
    out[n] = '\0';
    return n <= width;
}

// ------------------------------------------------------------------ the calculator

Calc::Calc(int digits)
    : digits_(digits), op_(-1), operand_start_(0), pending_(false), has_point_(false), mark_m_(false), mark_e_(false),
      error_(false), mode_(kStart) {
    Zero(&expr_);
    Zero(&result_);
    Zero(&operand_);
    Zero(&memory_);
    entry_ = "0";
    display_ = "0";
}

void Calc::AllClear() {                                  // (the memory and its mark are MC's alone to clear)
    Zero(&expr_);
    Zero(&result_);
    Zero(&operand_);
    entry_ = "0";
    display_ = "0";
    line_b_.clear();
    line_c_.clear();
    op_ = -1;
    operand_start_ = 0;
    pending_ = has_point_ = error_ = mark_e_ = false;
    mode_ = kStart;
}

Decimal Calc::EntryValue() const {
    Decimal v;
    if (!FromText(&v, entry_.c_str()))
        Zero(&v);
    return v;
}

void Calc::FreshLine() {
    line_c_.clear();
    Zero(&expr_);
    op_ = -1;
    operand_start_ = 0;
    pending_ = false;
}

// After a result that is a fresh line.  After a memory key the number before it is finished: with
// an operator waiting the new number is its right operand and takes the old one's place on the tape
// (5 + 3 M+ 4 = is 9), without one it is a fresh line too.
void Calc::StartNumber() {
    if (mode_ == kAfterMemory && pending_)
        line_c_.resize(static_cast<size_t>(operand_start_));
    else
        FreshLine();
    entry_ = "0";
    has_point_ = false;
}

void Calc::Rotate() {
    line_b_ = line_c_;
    line_c_.clear();
}

void Calc::Fail() {
    error_ = true;
    mark_e_ = true;
    display_ = "E";
    entry_ = "0";
    has_point_ = false;
    mode_ = kAfterResult;
}

bool Calc::Show(const Decimal& value) {
    char text[48];
    result_ = value;
    if (!ToText(value, digits_, text, sizeof(text))) {
        Fail();
        return false;
    }
    display_ = text;
    return true;
}

void Calc::Press(int key) {
    if (key == kAllClear || key == kClear) {              // after an error C clears everything, as AC does
        if (key == kAllClear || error_)
            AllClear();
        else
            Clear();
        return;
    }
    if (error_)
        return;                                          // everything else waits for C or AC
    if (key >= kDigit0 && key <= kDigit9) {
        TypeDigit(key - kDigit0);
        return;
    }
    switch (key) {
        case kPoint: TypePoint(); break;
        case kPlus: case kMinus: case kTimes: case kDivide: TypeOperator(key - kPlus); break;
        case kEquals: Equals(); break;
        case kPercent: Percent(); break;
        case kMemoryPlus: case kMemoryMinus: MemoryAdd(key == kMemoryMinus); break;
        case kMemoryRecall: Recall(); break;
        case kMemoryClear:
            Zero(&memory_);
            mark_m_ = false;
            if (mode_ == kEntering)                      // as M+: the number is finished
                mode_ = kAfterMemory;
            break;
        default: break;                                  // EXIT: the window's business
    }
}

void Calc::TypeDigit(int digit) {
    if (mode_ == kAfterResult || mode_ == kAfterMemory)
        StartNumber();
    const char c = static_cast<char>('0' + digit);
    if (entry_ == "0")
        entry_.assign(1, c);
    else if (static_cast<int>(entry_.size()) < digits_)
        entry_ += c;
    else
        return;                                          // the display is full
    line_c_ += c;
    display_ = entry_;
    mode_ = kEntering;
}

void Calc::TypePoint() {
    if (mode_ == kAfterResult || mode_ == kAfterMemory)
        StartNumber();
    if (has_point_ || static_cast<int>(entry_.size()) >= digits_)
        return;                                          // (an entry that fills the display has no room for a point)
    // the tape reads "0.5", not ".5", when the point opens the number
    if (entry_ == "0" && (line_c_.empty() || !isdigit(static_cast<unsigned char>(line_c_[line_c_.size() - 1]))))
        line_c_ += '0';
    entry_ += '.';
    line_c_ += '.';
    has_point_ = true;
    display_ = entry_;
    mode_ = kEntering;
}

void Calc::TypeOperator(int op) {
    if (mode_ == kAfterOperator) {
        // the operator just typed gives way: 5 + * is 5 *
        line_c_[line_c_.size() - 1] = kOpChar[op];
    } else {
        if (mode_ == kAfterResult) {
            expr_ = result_;                             // the result is the left operand, and opens the line
            line_c_ = display_;
        } else if (pending_ && (mode_ == kEntering || mode_ == kAfterMemory)) {
            // the operation waiting is carried out first: 2 + 3 * -> 5 *
            Decimal r;
            char text[48];
            if (Apply(&r, expr_, EntryValue(), op_) != 1 || !ToText(r, digits_, text, sizeof(text))) {
                line_c_ += kOpChar[op];
                Fail();
                return;
            }
            expr_ = r;
            display_ = text;                             // what the display shows is the running result
        } else if (mode_ == kEntering || mode_ == kAfterMemory) {
            expr_ = EntryValue();
        } else {                                         // kStart: the entry is "0"
            Zero(&expr_);
            line_c_ = display_;
        }
        line_c_ += kOpChar[op];
    }
    op_ = op;
    pending_ = true;
    has_point_ = false;
    entry_ = "0";
    operand_start_ = static_cast<int>(line_c_.size());
    mode_ = kAfterOperator;
}

void Calc::Equals() {
    Decimal a, b;
    const char* b_text = operand_text_.c_str();          // (a repeated '=' keeps the operand it repeats)
    if (mode_ == kAfterResult) {                         // '=' again: the last operation, once more
        if (!pending_)
            return;
        a = result_;
        b = operand_;
        line_c_ = display_;                              // the tape shows the sum that is done: 5 + 3 = 8, = -> 8 + 3 =
        line_c_ += kOpChar[op_];
        line_c_ += operand_text_;
    } else if (mode_ == kAfterOperator && pending_) {    // 5 + = -> 5 + 5
        a = expr_;
        b = expr_;
        b_text = display_.c_str();
    } else if ((mode_ == kEntering || mode_ == kAfterMemory) && pending_) {
        a = expr_;
        b = EntryValue();
        b_text = display_.c_str();
    } else {
        return;                                          // nothing to work out
    }
    line_c_ += '=';
    operand_ = b;
    operand_text_ = b_text;
    Rotate();
    Decimal r;
    if (Apply(&r, a, b, op_) != 1) {
        Fail();
        return;
    }
    Show(r);
    has_point_ = false;
    mode_ = kAfterResult;
}

void Calc::Percent() {
    if (mode_ != kEntering && mode_ != kAfterMemory)
        return;
    Decimal v = EntryValue(), hundredth, r;
    FromText(&hundredth, "0.01");
    const bool of_first = pending_ && (op_ == 0 || op_ == 1);
    if (of_first) {                                      // 200 + 10 % -> 200 + 20
        Multiply(&v, expr_, v);
        Round(&v, v, kPrecision);
    }
    Multiply(&v, v, hundredth);
    Round(&v, v, kPrecision);
    char text[48];
    if (!ToText(v, digits_, text, sizeof(text))) {       // a percentage the display could not show
        Fail();
        return;
    }
    line_c_ += '%';
    Rotate();
    if (pending_) {
        if (Apply(&r, expr_, v, op_) != 1) {
            Fail();
            return;
        }
    } else {
        r = v;
    }
    operand_ = v;
    operand_text_ = text;
    Show(r);
    has_point_ = false;
    mode_ = kAfterResult;
}

// M+ / M- work on the value shown - with an operator waiting, on what the line comes to so far
// (5 + 3 M+ keeps 8) - and change nothing else but the memory and its mark.
void Calc::MemoryAdd(bool minus) {
    Decimal v, r, kept;
    if (mode_ == kEntering || mode_ == kAfterMemory) {
        if (pending_) {
            if (Apply(&v, expr_, EntryValue(), op_) != 1) {
                Fail();
                return;
            }
        } else {
            v = EntryValue();
        }
    } else if (mode_ == kAfterOperator) {
        v = expr_;                                       // 5 + M+ keeps 5
    } else if (mode_ == kAfterResult) {
        v = result_;
    } else {
        Zero(&v);
    }
    if (minus)
        Negate(&v);
    Add(&r, memory_, v);
    Round(&kept, r, kPrecision);
    char text[48];
    if (!ToText(kept, digits_, text, sizeof(text))) {    // more than the display could ever recall: not kept
        Fail();
        return;
    }
    memory_ = kept;
    mark_m_ = !IsZero(memory_);
    if (mode_ == kEntering)                              // the number is finished: a digit starts another
        mode_ = kAfterMemory;
}

// MR types the memory's value as a number: after an operator it is the right operand (7 + MR ->
// 7 + 5), with a right operand typed it takes its place (7 + 3 MR -> 7 + 5), otherwise it opens a
// line of its own.
void Calc::Recall() {
    char text[48];
    if (!ToText(memory_, digits_, text, sizeof(text))) {
        Fail();
        return;
    }
    if (mode_ == kAfterOperator) {
        // the memory is the operator's right operand
    } else if ((mode_ == kEntering || mode_ == kAfterMemory) && pending_) {
        line_c_.resize(static_cast<size_t>(operand_start_));
    } else {
        FreshLine();
    }
    line_c_ += text;
    operand_start_ = static_cast<int>(line_c_.size()) - static_cast<int>(strlen(text));
    entry_ = text;
    has_point_ = entry_.find('.') != std::string::npos;
    display_ = entry_;
    mode_ = kAfterMemory;
}

// C drops the expression - the line being typed is closed, it moves up as one ended by '=' does -
// and leaves the memory alone (AC clears the tape with it; MC alone empties the memory).
void Calc::Clear() {
    if (error_) {
        AllClear();
        return;
    }
    if (!line_c_.empty())
        Rotate();
    entry_ = "0";
    display_ = "0";
    has_point_ = false;
    op_ = -1;
    operand_start_ = 0;
    pending_ = false;
    mode_ = kStart;
}

}  // namespace calculator
