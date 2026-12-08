// What the drawn buttons of a window that is its own hit tester remember between mouse messages:
// which button the left button went down on, whether the cursor is still over it (only then does it
// look pressed, like a real button) and so whether releasing it there counts as a click.
#pragma once

namespace app {

class PressState {
public:
    PressState() : id_(0), over_(false) {}
    int pressed() const { return id_; }                       // button being held, 0 = none
    bool looks_pressed(int id) const { return id != 0 && id == id_ && over_; }
    void down(int id) { id_ = id; over_ = id != 0; }
    // The cursor moved onto `id_under_cursor` (0 = no button); -> true if a button's look changed.
    bool move(int id_under_cursor) {
        if (!id_)
            return false;
        const bool over = id_under_cursor == id_;
        if (over == over_)
            return false;
        over_ = over;
        return true;
    }
    // The left button was released; -> the button to act on (0 = the cursor had left it).
    int up() {
        const int id = over_ ? id_ : 0;
        id_ = 0;
        return id;
    }
    void cancel() { id_ = 0; }                                // the capture was lost mid-press

private:
    int id_;
    bool over_;
};

}  // namespace app
