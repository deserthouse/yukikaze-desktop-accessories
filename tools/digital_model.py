"""Transcription of the original DIGITAL0..3 paint logic as read from the disassembly.

A second, independent opinion on what tools/emu.py records from the real code: golden_vectors.py
runs both side by side and refuses to write vectors while they disagree.  The C++ rewrite
(src/accessories/digital_plan.cpp) is then held to the recorded vectors, never to this file.

The original keeps the time it SHOWS in latches and repaints every 50 ms.  After the clock moves on,
each group (hour, minute, second) counts paints 0..3 and only on the fourth one adopts the new value;
meanwhile the digits are drawn from the animation rows of the OLD digit's column, which is the
split-flap animation.  Each digit is one sheet cell: column = digit value, row = animation frame.
"""

K_MASK = (104, 107, 109, 111, 113, 115)       # hour tens / hour ones / minute tens / ... / second ones
K_GLYPH = (102, 106, 108, 110, 112, 114)


class RefClock:
    """One original window.  frame((h, m, s)) = one timer tick plus the repaint it invalidates;
    returns the six digits as (column, row) of their sheets.  State carries over between frames."""

    def __init__(self, start=(0, 0, 0)):
        self.latched = list(start)            # what is on screen: hour, minute, second
        self.count = [0, 0, 0]                # paints since each latch fell behind the clock

    def frame(self, now):
        (H, M, S), (ch, cm, cs), sec = self.latched, self.count, now[2]
        cells = [
            (H // 10, ch if (H % 10 == 9 or H == 23) else 0),          # tens only flap when they change
            (10 if (H, M, S) == (23, 59, 59) else H % 10, 0 if H == sec else ch),   # col 10: the 3 -> 0 flap
            (M // 10, cm if M % 10 == 9 else 0),
            (M % 10, 0 if M == sec else cm),
            (S // 10, cs if S % 10 == 9 else 0),
            (S % 10, 0 if S == sec else cs),
        ]
        for g in range(3):
            if self.latched[g] != now[g]:
                self.count[g] += 1
                if self.count[g] == 4:
                    self.count[g] = 0
                    self.latched[g] = now[g]
        return cells
