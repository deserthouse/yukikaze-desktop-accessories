// The calculators (original CALCULATOR/CALCULATOR1-2.EXE): the layout of their face and the plan of
// every frame, checked against the originals; plus the arithmetic.  The originals drew their two
// panels from three sheets with plain BitBlts and did their sums on strings, truncating every
// quotient (2 / 3 came out as 0.6666666), failing on some negative results (0 - 0.5 showed E) and
// losing a number stored right after typing it (5 M+ kept 0).  This keeps their look key for key
// and computes correctly: exact decimals with sixteen guard digits, rounded half up to what the
// display holds.
#pragma once
#include <string>

namespace calculator {

// Key ids: the originals' own (the window ids of their buttons).
enum Key {
    kDigit0 = 100, kDigit1, kDigit2, kDigit3, kDigit4, kDigit5, kDigit6, kDigit7, kDigit8, kDigit9,
    kPlus = 110, kMinus = 111, kTimes = 112, kDivide = 113, kEquals = 114,
    kAllClear = 115, kClear = 116, kMemoryPlus = 117, kMemoryMinus = 118, kMemoryRecall = 119, kMemoryClear = 120,
    kPoint = 121, kPercent = 122, kExit = 130
};

enum { kVariantCount = 2, kKeyCount = 24, kMaxDigits = 9, kMaxPlanBlits = 96 };
// Bitmap ids of the original EXE.
enum { kBody = 101, kBodyPressed = 102, kExitSheet = 103, kDigitSheet = 104, kGlyphSheet = 105, kStartPicture = 109 };
enum { kRopSrcCopy = 0xCC0020, kRopSrcAnd = 0x8800C6, kRopSrcPaint = 0xEE0086 };

// One BitBlt of a frame, as the original issued it.
struct Blit {
    int x, y, w, h;
    int bmp;               // -1 = the back buffer presented to the window
    int sx, sy;
    unsigned rop;
};

struct KeyRect {
    int id, x, y, w, h;
};

struct Layout {
    int width, height;         // the window, which is the body bitmap's size
    int digits;                // characters the big display holds (entries and results alike)
    int tape_chars;            // characters a tape line holds (a longer one shows its end)
    KeyRect key[kKeyCount];    // the keys in the originals' order
    int exit_pressed_y;        // EXIT's pressed face: (0, this) of the exit sheet (released: (0, 0))
    // the big display: character i from the right is the cell at (digit_x - i * digit_dx, digit_y) ...
    int digit_x, digit_dx, digit_y, digit_w, digit_h;
    // ... read from the digit sheet at (sheet_x - i * sheet_dx, row): digit d sits in row d * digit_row,
    // the point in row point_y, and the minus in row minus_y (whose last column holds the E)
    int sheet_x, sheet_dx, digit_row, point_y, minus_y;
    int mark_x, mark_m_y, mark_e_y;         // the M and E marks (top left corners)
    int mark_m_sx, mark_e_sx, mark_size;    // ... read from the digit sheet's point row
    // the tape: two lines of small glyphs from the glyph sheet, each glyph a mask (SRCAND, row 0) ...
    int tape_x, tape_y, tape_dx, tape_dy;
    // ... and an ink pass (SRCPAINT, row glyph_dy); glyphs are glyph_pitch apart, '.' at column 10
    int glyph_w, glyph_h, glyph_dy, glyph_pitch;
};

const Layout& LayoutOf(int variant);

// The key under a point of the window (0 = none: there the face is dragged by).
int KeyAt(const Layout& layout, int x, int y);
// Where a key id sits in the layout's order (-1 = no such key).
int KeyIndex(const Layout& layout, int id);
// The key an original clicked for a virtual key (0 = it answered nothing to it).
int KeyForVk(unsigned vk, bool shift, bool control);
// The original's WM_PAINT, blit for blit, for what the panels show -> [plan, plan + *count).
// (powered = false: the start-up picture is still up and nothing else is drawn.)
// -> false = the plan does not fit in `max_blits`.
bool BuildPlan(const Layout& layout, const char* display, const char* line_b, const char* line_c,
               bool mark_m, bool mark_e, bool powered, Blit* plan, int max_blits, int* count);
// The face of key number `index` of the layout (the keys were the originals' own child windows,
// each painting itself): released, or pressed as a click left it.
Blit KeyFace(const Layout& layout, int index, bool pressed);

// ------------------------------------------------------------------ arithmetic
// A finite decimal: sign * digits * 10^exp, digits least significant first, no leading zero digit and
// no trailing zero digit (the zero has count 0).
struct Decimal {
    int neg;                  // 1 = negative
    int count;                // digits (0 = the value is zero)
    int exp;
    unsigned char digit[40];
};

enum { kPrecision = 16 };     // significant digits kept between operations

void Zero(Decimal* out);
bool FromText(Decimal* out, const char* text);
void Round(Decimal* out, const Decimal& a, int digits);          // half up, to `digits` significant digits
bool Add(Decimal* out, const Decimal& a, const Decimal& b);
bool Multiply(Decimal* out, const Decimal& a, const Decimal& b);
bool Divide(Decimal* out, const Decimal& a, const Decimal& b);   // false = division by zero
// a <op> b (op 0..3 = + - * /) rounded to the precision: -> 1 = fine, 0 = division by zero, -1 = out of range
int Apply(Decimal* out, const Decimal& a, const Decimal& b, int op);
// The value in at most `width` characters (rounded half up to what fits); -> false = it does not fit.
bool ToText(const Decimal& a, int width, char* out, int size);

// ------------------------------------------------------------------ the calculator
// What the originals' keys do, done right.  Entries are up to `digits` characters; an operator
// carries out the operation waiting before it and the display shows that running result; '='
// pressed again repeats the last operation; '%' is the percentage of the first operand for + and -
// and a plain hundredth for the rest; the memory keys work on the value shown (5 M+ keeps 5, 5 + 3
// M+ keeps 8) and finish the number being typed; C drops the expression, AC clears the tape with it
// - both keep the memory, as the originals did (MC alone empties it); a result that cannot be shown
// (too large) or a division by zero shows E and lights the E mark until C or AC.
class Calc {
public:
    explicit Calc(int digits);
    void Press(int key);                     // one of enum Key (kExit is not handled here)
    void AllClear();

    const char* display() const { return display_.c_str(); }
    const char* line_b() const { return line_b_.c_str(); }     // the tape's upper line
    const char* line_c() const { return line_c_.c_str(); }     // the tape's lower line (being typed)
    bool mark_m() const { return mark_m_; }
    bool mark_e() const { return mark_e_; }
    bool error() const { return error_; }

private:
    enum Mode { kStart, kEntering, kAfterOperator, kAfterResult, kAfterMemory };

    Decimal EntryValue() const;
    void FreshLine();                         // a new expression line: nothing waits any more
    void StartNumber();                       // after a result or a memory key: a number starts
    void Rotate();                            // the tape: the line being typed moves up
    void Fail();                              // E on the display
    void TypeDigit(int digit);
    void TypePoint();
    void TypeOperator(int op);
    void Equals();
    void Percent();
    void MemoryAdd(bool minus);
    void Recall();
    void Clear();
    bool Show(const Decimal& value);          // result := value, display := its text; false = E

    int digits_;
    Decimal expr_;                            // the left operand of the operator waiting
    Decimal result_;                          // the last result
    Decimal operand_;                         // the right operand the last '=' used (for a repeated '=')
    Decimal memory_;
    std::string entry_, display_, line_b_, line_c_;
    std::string operand_text_;                // the operand as shown on the tape (for a repeated '=')
    int op_;                                  // 0..3 = + - * /, -1 = none
    int operand_start_;                       // where the right operand's text begins on the line being typed
    bool pending_;                            // an operator waits for its right operand
    bool has_point_;                          // the entry already has its point
    bool mark_m_, mark_e_, error_;
    Mode mode_;
};

}  // namespace calculator
