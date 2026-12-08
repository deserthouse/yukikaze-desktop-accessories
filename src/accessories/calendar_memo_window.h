// The calendar's memo pad - the original's "memo" window: a sheet of paper with the selected date
// printed on it, a multi-line edit and SAVE / EXIT.  A plain window with a region cut from the paper
// and a real EDIT control in it, not a sprite: the edit has to be a real edit.  The original kept its
// memos in the current directory and lost whatever had been typed unless SAVE was pressed (every
// month it built read the file back over it); here the memo lives in the settings folder and is
// written whenever it changes.
#pragma once
#include "../win_compat.h"
#include "../app/app.h"
#include "../app/gdi.h"
#include "../app/press_state.h"
#include "calendar_model.h"

class MemoWindow {
public:
    MemoWindow(HWND owner, int variant);
    ~MemoWindow();
    HWND hwnd() const { return hwnd_; }
    bool valid() const { return hwnd_ != NULL; }
    // Opens the pad beside its calendar on that day, or - if it is open - on that day; the memo it
    // showed before is saved first.  -> false if the window or its art could not be made.
    bool ShowDay(int year, int month, int day);
    // EXIT: save and close (the calendar is told).  `force` closes even if the memo cannot be saved
    // (the calendar itself is closing); otherwise the user is asked.
    void Close(bool force);
    void Reload();                      // the month's file changed underneath (memos were imported)
    void ScaleChanged();                // the pad is drawn at its calendar's scale

private:
    static LRESULT CALLBACK WndProc(HWND, UINT, WPARAM, LPARAM);
    LRESULT Handle(UINT msg, WPARAM wp, LPARAM lp);
    bool Create();
    void Place();                       // window size, region, edit and font for the current scale
    void Compose();                     // frame_ := paper, date, buttons
    void Draw(int x, int y, int w, int h, const gdi::Bitmap32& src, int sx, int sy);
    void UpdateShown();                 // shown_ := frame_ at the window's scale, opaque
    void Repaint();
    void Paint(HDC dc);
    int ButtonAt(int x, int y) const;   // logical pixels
    void Press(int button);
    void LoadDay();                     // the edit shows the memo of the day
    void FitScrollbar();                // the edit's scroll bar is there only while the memo needs it
    bool Save();                        // writes the memo if it is not on disk; -> it is on disk now
    void Dump() const;

    HWND owner_;
    HWND hwnd_;
    HWND edit_;
    HFONT font_;
    int variant_;
    int year_, month_, day_;            // the day the pad shows (year_ 0 = none yet)
    std::wstring saved_;                // the memo as it was last loaded or written
    bool dirty_;                        // the edit holds something else
    bool broken_;                       // the month's file could not be read: it must never be written
    bool told_;                         // the user has been told of a save or load failure
    app::PressState press_;
    gdi::Bitmap32 paper_;               // BMP104, chroma-keyed: its opaque pixels are the window
    gdi::Bitmap32 digits_;              // BMP108
    gdi::Bitmap32 buttons_;             // BMP107
    gdi::Bitmap32 frame_;               // the composed pad, logical size
    gdi::Bitmap32 shown_;               // the pad at the window's scale, opaque: what WM_PAINT blits
};
