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

// A picture another encoder wrote (tests/real_pictures.ps1: GDI+), at its own size, against what GDI+
// itself reads back from the file - "<name>.raw": BGRA rows, for a turned picture those of the file
// after GDI+'s own turn - of exactly `width` x `height` (97 x 61 and 61 x 97 must not pass for each
// other: they hold as many bytes).  A reader is judged by a decoder that is not its own.  (Transparent
// pixels count as white, as the stand shows them.)
void check_against_reader(const std::wstring& folder, const std::string& name, int width, int height, int tol) {
    const std::string what = name + ": what the reader shows against what GDI+ reads";
    const std::wstring path = folder + L"\\" + wide(name.c_str());
    FILE* f = _wfopen((path + L".raw").c_str(), L"rb");
    if (!f) {
        check(false, what, "no .raw beside it");
        return;
    }
    std::vector<unsigned char> raw;
    unsigned char chunk[4096];
    size_t got = 0;
    while ((got = fread(chunk, 1, sizeof(chunk), f)) > 0)
        raw.insert(raw.end(), chunk, chunk + got);
    fclose(f);
    int w = 0, h = 0;
    gdi::Bitmap32 bmp;
    HRESULT hr = image_file::Probe(path, &w, &h);
    if (SUCCEEDED(hr))
        hr = image_file::Decode(path, w, h, bmp);
    char text[240];
    if (FAILED(hr)) {
        sprintf(text, "decoding returned 0x%08lX", static_cast<unsigned long>(hr));
        check(false, what, text);
        return;
    }
    if (w != width || h != height || raw.size() != static_cast<size_t>(w) * h * 4) {
        sprintf(text, "the picture is %d x %d and its .raw holds %u bytes; GDI+ shows %d x %d", w, h,
                static_cast<unsigned>(raw.size()), width, height);
        check(false, what, text);
        return;
    }
    int differing = 0, not_opaque = 0;
    for (int i = 0; i < w * h; i++) {
        const unsigned char* p = &raw[i * 4];                     // B, G, R, A as GDI+ has it
        const uint32_t mine = bmp.pixels()[i];
        const unsigned have[3] = { mine & 0xFF, (mine >> 8) & 0xFF, (mine >> 16) & 0xFF };
        not_opaque += (mine >> 24) != 255;
        for (int c = 0; c < 3; c++) {
            // what the stand shows: opaque as it is, transparent on white (a half-transparent pixel on white too)
            const unsigned want = p[3] == 255 ? p[c] : (p[3] == 0 ? 255 : (p[c] * p[3] + 127) / 255 + 255 - p[3]);
            const int d = static_cast<int>(have[c]) - static_cast<int>(want);
            if (d < -tol || d > tol) {
                if (differing == 0)
                    sprintf(text, "pixel (%d,%d) is %02x%02x%02x, GDI+ reads %02x%02x%02x alpha %u there", i % w, i / w,
                            (mine >> 16) & 0xFF, (mine >> 8) & 0xFF, mine & 0xFF, p[2], p[1], p[0], p[3]);
                differing++;
            }
        }
    }
    if (differing > 1)
        sprintf(text + strlen(text), " (and %d more channels differ)", differing - 1);
    if (not_opaque)
        sprintf(text + strlen(text), "%s%d pixels are not opaque", differing ? "; " : "", not_opaque);
    check(differing == 0 && not_opaque == 0, what, text);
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
    int pictures = 0, others = 0;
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
    // raw.txt: "<name> <width> <height> <tolerance>" of the pictures written by another encoder
    const std::wstring raw_list = folder + L"\\raw.txt";
    if (GetFileAttributesW(raw_list.c_str()) != INVALID_FILE_ATTRIBUTES) {
        FILE* r = _wfopen(raw_list.c_str(), L"r");
        while (fgets(line, sizeof(line), r)) {
            char* name = strtok(line, " \r\n");
            char* w_s = name ? strtok(NULL, " \r\n") : NULL;
            char* h_s = name ? strtok(NULL, " \r\n") : NULL;
            char* tol_s = name ? strtok(NULL, " \r\n") : NULL;
            if (name && w_s && h_s && tol_s) {
                check_against_reader(folder, name, atoi(w_s), atoi(h_s), atoi(tol_s));
                others++;
            }
        }
        fclose(r);
    }
    check_alpha_png(folder);
    check_alpha_bmp(folder);
    check_refused(folder + L"\\notpicture.txt", "notpicture.txt");
    check_refused(folder + L"\\no-such-picture.png", "a missing file");
    printf("image files: %d pictures, %d written by another encoder, %d checks, %d failure(s)\n", pictures, others, checks,
           bad);
    return bad;
}
