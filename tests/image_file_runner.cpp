// The photo stands' picture reading (src/app/image_file.*) against pictures made from nothing
// (tests/pictures.py): BMP, PNG and JPEG at their own size and shrunk; JPEG turned by the EXIF
// orientation stored in it; transparent pixels on white; a BMP never transparent; what is no picture
// refused; never enlarged.
//     image_file_runner.exe <folder> <spec.txt>
// The spec names a picture, its tolerance per channel and the colours of its blocks as they must be
// SEEN (rows x columns of 8-pixel blocks) - fixed by tests/pictures.py from the EXIF definition, so
// that what this asks of the reader does not come from the reader's own table.
// Exit code = number of failed checks.
#include "../src/app/image_file.h"
#include <stdio.h>
#include <stdlib.h>
#include <string>
#include <vector>

namespace {

int bad = 0, checks = 0;

void check(bool ok, const std::string& what, const std::string& detail = std::string()) {
    checks++;
    if (!ok) {
        bad++;
        printf("MISMATCH %s: %s\n", what.c_str(), detail.c_str());
    }
}

bool close_enough(const gdi::Bitmap32& bmp, int x, int y, const std::string& colour, int tol) {
    const unsigned p = bmp.pixel(x, y);
    const int c[3] = { static_cast<int>((p >> 16) & 0xFF), static_cast<int>((p >> 8) & 0xFF), static_cast<int>(p & 0xFF) };
    const int want[3] = { atoi(colour.c_str()), atoi(strchr(colour.c_str(), ',') + 1),
                          atoi(strrchr(colour.c_str(), ',') + 1) };
    if ((p >> 24) != 255)
        return false;                              // opaque: the stand's back is white and shows nothing else
    for (int i = 0; i < 3; i++) {
        if (c[i] < want[i] - tol || c[i] > want[i] + tol)
            return false;
    }
    return true;
}

// The centre of every block of a grid picture drawn with `side` pixels per block.
bool blocks_shown(const gdi::Bitmap32& bmp, int side, int cols, const std::vector<std::string>& colours, int tol,
                  std::string* where) {
    for (size_t i = 0; i < colours.size(); i++) {
        const int x = static_cast<int>(i % cols) * side + side / 2, y = static_cast<int>(i / cols) * side + side / 2;
        if (!close_enough(bmp, x, y, colours[i], tol)) {
            char line[160];
            const unsigned p = bmp.pixel(x, y);
            sprintf(line, "block %d at (%d,%d) is %02x%02x%02x%02x, want %s", static_cast<int>(i), x, y,
                    (p >> 24) & 0xFF, (p >> 16) & 0xFF, (p >> 8) & 0xFF, p & 0xFF, colours[i].c_str());
            *where = line;
            return false;
        }
    }
    return true;
}

std::wstring wide(const char* utf8) {
    const int n = MultiByteToWideChar(CP_UTF8, 0, utf8, -1, NULL, 0);
    std::wstring s(n > 0 ? n - 1 : 0, L'\0');
    if (n > 1)
        MultiByteToWideChar(CP_UTF8, 0, utf8, -1, &s[0], n);
    return s;
}

// One picture of the spec at its own size, halved, quartered - and refused enlarged or stretched.
void check_picture(const std::wstring& folder, const std::string& name, int tol, int cols, int rows,
                   const std::vector<std::string>& colours) {
    const std::wstring path = folder + L"\\" + wide(name.c_str());
    const std::string what = name;
    int w = 0, h = 0;
    const HRESULT probed = image_file::Probe(path, &w, &h);
    char line[160];
    sprintf(line, "Probe returned 0x%08lX", static_cast<unsigned long>(probed));
    check(probed == S_OK, what + ": probing", line);
    if (probed != S_OK)
        return;
    sprintf(line, "%d x %d", w, h);
    check(w == cols * 8 && h == rows * 8, what + ": its size as it will be seen", line);
    std::string where;
    for (int part = 1; part <= 4; part++) {
        const int side = 8 / part, cw = cols * side, ch = rows * side;
        gdi::Bitmap32 bmp;
        const HRESULT hr = image_file::Decode(path, cw, ch, bmp);
        sprintf(line, "Decode to %d x %d returned 0x%08lX", cw, ch, static_cast<unsigned long>(hr));
        check(hr == S_OK && bmp.width() == cw && bmp.height() == ch, what + ": decoding", line);
        if (hr != S_OK)
            continue;
        check(blocks_shown(bmp, side, cols, colours, tol, &where), what + ": the blocks as they must be seen", where);
    }
    gdi::Bitmap32 refuse;
    const HRESULT enlarged = image_file::Decode(path, w * 2, h * 2, refuse);
    const HRESULT stretched = image_file::Decode(path, w + 1, h, refuse);
    sprintf(line, "enlarged: 0x%08lX, stretched: 0x%08lX", static_cast<unsigned long>(enlarged),
            static_cast<unsigned long>(stretched));
    check(enlarged == E_INVALIDARG && stretched == E_INVALIDARG && image_file::Decode(path, 0, h, refuse) == E_INVALIDARG,
          what + ": enlarged, stretched or to nothing must be refused", line);
}

// alpha.png (tests/pictures.py): the transparent half on white, the opaque pixels as they are.
void check_alpha_png(const std::wstring& folder) {
    gdi::Bitmap32 bmp;
    const std::wstring path = folder + L"\\alpha.png";
    const HRESULT hr = image_file::Decode(path, 32, 32, bmp);
    check(hr == S_OK, "alpha.png: decoding");
    if (hr != S_OK)
        return;
    bool left_white = true, right_blue = true;
    for (int y = 0; y < 32; y++) {
        for (int x = 0; x < 16; x++)                            // (the green pixel at (8, 16) excepted)
            left_white = left_white && bmp.pixel(x, y) == ((x == 8 && y == 16) ? 0xFF00FF00 : 0xFFFFFFFF);
        for (int x = 16; x < 32; x++)
            right_blue = right_blue && bmp.pixel(x, y) == 0xFF0000FF;
    }
    check(left_white, "alpha.png: the transparent half is white (its own colour must not show)");
    check(right_blue, "alpha.png: the opaque half is its own blue");
    check(bmp.pixel(8, 16) == 0xFF00FF00, "alpha.png: the one opaque pixel inside the transparent half is green");
}

// alpha.bmp and alpha_v4.bmp: red, transparent by its alpha byte (the second by a mask that makes the
// byte official) - GDI never looked at a BMP's alpha, and nor does the remake.
void check_alpha_bmp(const std::wstring& folder) {
    const wchar_t* const names[2] = { L"alpha.bmp", L"alpha_v4.bmp" };
    for (const wchar_t* name : names) {
        gdi::Bitmap32 bmp;
        const HRESULT hr = image_file::Decode(folder + L"\\" + name, 32, 32, bmp);
        check(hr == S_OK, std::string("a BMP with alpha: decoding ") + (name[5] ? "alpha_v4.bmp" : "alpha.bmp"));
        if (hr != S_OK)
            continue;
        bool red = true;
        for (int y = 0; y < 32; y++)
            for (int x = 0; x < 32; x++)
                red = red && bmp.pixel(x, y) == 0xFFFF0000;
        check(red, std::string("a BMP with alpha: opaque red everywhere, its alpha ignored - ")
                         + (name[5] ? "alpha_v4.bmp" : "alpha.bmp"));
    }
}

void check_refused(const std::wstring& path, const std::string& what) {
    int w = 0, h = 0;
    gdi::Bitmap32 bmp;
    check(FAILED(image_file::Probe(path, &w, &h)), what + ": probing must fail");
    check(FAILED(image_file::Decode(path, 8, 8, bmp)), what + ": decoding must fail");
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 3) {
        printf("usage: image_file_runner.exe <folder> <spec.txt>\n");
        return 2;
    }
    const std::wstring folder = wide(argv[1]);
    FILE* f = fopen(argv[2], "r");
    if (!f) {
        printf("cannot open %s\n", argv[2]);
        return 2;
    }
    char line[4096];
    int pictures = 0;
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '#' || line[0] == '\r' || line[0] == '\n')
            continue;
        char* name = strtok(line, " \r\n");
        char* tol_s = strtok(NULL, " \r\n");
        char* rows_s = strtok(NULL, " \r\n");
        char* cols_s = strtok(NULL, " \r\n");
        if (!name || !tol_s || !rows_s || !cols_s) {
            check(false, "spec line", "malformed");
            continue;
        }
        const int rows = atoi(rows_s), cols = atoi(cols_s);
        std::vector<std::string> colours;
        for (char* c = strtok(NULL, " \r\n"); c; c = strtok(NULL, " \r\n"))
            colours.push_back(c);
        check(static_cast<int>(colours.size()) == rows * cols, std::string(name) + ": the spec's block count");
        if (static_cast<int>(colours.size()) == rows * cols) {
            check_picture(folder, name, atoi(tol_s), cols, rows, colours);
            pictures++;
        }
    }
    fclose(f);
    check_alpha_png(folder);
    check_alpha_bmp(folder);
    check_refused(folder + L"\\notpicture.txt", "notpicture.txt");
    check_refused(folder + L"\\no-such-picture.png", "a missing file");
    printf("image files: %d pictures, %d checks, %d failure(s)\n", pictures, checks, bad);
    return bad;
}
