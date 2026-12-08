"""Two calendar models in Python, both used as second opinions for vectors recorded elsewhere.

`grid_original` transcribes the grid builder of the ORIGINAL calendars (CALENDAR1 / CALENDAR2, the
function at 0x401210 with its helpers at 0x4014C0 weekday and 0x401540 holiday) from the
disassembly.  The golden vectors are recorded from the emulator; this transcription must agree with
them on every month of 2000..2010, which is how both are checked.

`grid_law` is the law itself (Kokumin no Shukujitsu ni kansuru Horitsu, art. 2 and 3, as amended -
every change between 2000 and 2026 included), for the rebuild: it must reproduce the Cabinet Office's
own list for every year that list covers, and may differ from the original where the original was
wrong.

Shared conventions: weekday 0 = Sunday .. 6 = Saturday; day type 0 weekday, 1 Saturday,
2 Sunday, 3 holiday; 42 cells, column = weekday, row = week.
"""
import datetime

WEEKDAY, SATURDAY, SUNDAY, HOLIDAY = 0, 1, 2, 3
MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def days_in_month(y, m):
    return MONTH_DAYS[m - 1] + (1 if m == 2 and leap(y) else 0)


def weekday(y, m, d):
    """Zeller as the original computes it (January and February belong to the previous year)."""
    if m < 3:
        m, y = m + 12, y - 1
    return (d + (13 * m + 8) // 5 + y + y // 4 - y // 100 + y // 400) % 7


def nth_weekday(y, m, wd, n):
    """Day of month of the n-th `wd` (0 = Sunday)."""
    return 1 + (wd - weekday(y, m, 1)) % 7 + 7 * (n - 1)


# the original's constants (0x40A1B0, 0x40A1A8, 0x40A1A0): trunc((y - 2000) * K + C - (y - 2000) / 4)
K, VERNAL, AUTUMN = 0.242194, 20.69115, 23.09


def vernal_equinox(y):
    n = y - 2000
    return int(n * K + VERNAL - n // 4)


def autumn_equinox(y):
    n = y - 2000
    return int(n * K + AUTUMN - n // 4)


# ---------------------------------------------------------------------- the original, transcribed
def holiday_original(y, m, d, day):
    """0x401540: the named holidays as the original knew them.  `day` is the month's day array, from
    which it reads its 2nd and 3rd Mondays (cell 8 / 15 when the month starts on Sunday or Monday,
    15 / 22 otherwise)."""
    second_monday = day[8] if day[1] else day[15]
    third_monday = day[15] if day[1] else day[22]
    if m == 1:
        return d == 1 or d == second_monday
    if m == 2:
        return d == 11
    if m == 3:
        return d == vernal_equinox(y)
    if m == 4:
        return d == 29
    if m == 5:
        return d in (3, 5)
    if m == 7:
        return (d == 20 and y <= 2002) or (y >= 2003 and d == third_monday)   # 海の日 on a fixed date until 2002
    if m == 9:
        if d == 15 and y <= 2002:                 # 敬老の日 on a fixed date until 2002
            return True
        if y >= 2003 and d == third_monday:
            return True
        return d == autumn_equinox(y)
    if m == 10:
        return d == second_monday
    if m == 11:
        return d in (3, 23)
    if m == 12:
        return d == 23
    return False


def grid_original(y, m):
    """(first weekday, days, day[42], type[42]) or None outside 2000..2010 (the original answers FALSE)."""
    if not 2000 <= y <= 2010:
        return None
    first, days = weekday(y, m, 1), days_in_month(y, m)
    day = [0] * 42
    for d in range(1, days + 1):
        day[first + d - 1] = d
    type_ = [0] * 42
    for i in range(42):
        if day[i] == 0:
            continue
        if holiday_original(y, m, day[i], day):
            type_[i] = HOLIDAY
        elif i % 7 == 0:
            type_[i] = SUNDAY
        elif i % 7 == 6:
            type_[i] = SATURDAY
    for i in range(40):               # a holiday on a Sunday moves to the next day - unless that is a holiday too
        if type_[i] == HOLIDAY and i % 7 == 0 and type_[i + 1] <= 1:
            type_[i + 1] = HOLIDAY
    for i in range(1, 41):            # a weekday between two holidays
        if type_[i - 1] == HOLIDAY and type_[i] <= 1 and type_[i + 1] == HOLIDAY:
            type_[i] = HOLIDAY
    return first, days, day, type_


# ---------------------------------------------------------------------- the law
def named_holidays(y):
    """{(month, day)} of the holidays named in art. 2 for the year, as the law stood in that year."""
    if y < 2000:
        raise ValueError("the model starts in 2000 (the year the Happy Monday law took effect)")
    out = {(1, 1), (2, 11), (4, 29), (5, 3), (5, 5), (11, 3), (11, 23),
           (1, nth_weekday(y, 1, 1, 2)),                       # 成人の日, 2nd Monday of January
           (3, vernal_equinox(y)), (9, autumn_equinox(y)),
           (10, nth_weekday(y, 10, 1, 2))}                     # 体育の日, スポーツの日 since 2020
    if y >= 2003:                                               # 海の日 / 敬老の日 became Mondays
        sea, respect = (7, nth_weekday(y, 7, 1, 3)), (9, nth_weekday(y, 9, 1, 3))
    else:
        sea, respect = (7, 20), (9, 15)
    out |= {sea, respect}
    if y <= 2018:                                               # 天皇誕生日: 12/23 for Akihito ...
        out.add((12, 23))
    elif y >= 2020:                                             # ... 2/23 for Naruhito; none in 2019 itself
        out.add((2, 23))
    if y >= 2007:
        out.add((5, 4))                                         # みどりの日 (4/29 became 昭和の日)
    if y >= 2016:
        out.add((8, 11))                                        # 山の日
    if y == 2019:                                               # 即位の日, 即位礼正殿の節(の節会)
        out |= {(5, 1), (10, 22)}
    if y in (2020, 2021):                                       # moved for the Tokyo Games
        out -= {sea, (8, 11), (10, nth_weekday(y, 10, 1, 2))}
        out |= {((7, 23) if y == 2020 else (7, 22)), ((8, 10) if y == 2020 else (8, 8)),
                ((7, 24) if y == 2020 else (7, 23))}
    return out


def holidays_of_year(y):
    """Every day that is a day off (date objects): art. 2, plus art. 3(3) days sandwiched between two
    named holidays, plus art. 3(2) substitutes for those that fall on a Sunday."""
    named = {datetime.date(y, m, d) for m, d in named_holidays(y)}
    days = {datetime.date(y, m, d) for m in range(1, 13) for d in range(1, days_in_month(y, m) + 1)}
    all_days = sorted(days)
    off = set(named)
    for i in range(1, len(all_days) - 1):                      # art. 3(3): between two named holidays
        between = all_days[i - 1] in named and all_days[i + 1] in named
        # the text in force until みどりの日 moved to May 4 excluded Sundays (May 4, 2003 was a working Sunday);
        # from 2007 on no Sunday can sit between two named holidays, so the later rewording changes nothing
        if between and (y >= 2007 or all_days[i].weekday() != 6):
            off.add(all_days[i])
    for h in sorted(off):                                       # art. 3(2): a holiday on a Sunday moves to the
        if h.weekday() == 6:                                    # nearest later day that is not a day off itself
            nxt = h + datetime.timedelta(days=1)
            while nxt in off or nxt in named:
                nxt += datetime.timedelta(days=1)
            off.add(nxt)
    return off


def grid_law(y, m):
    """(first weekday, days, day[42], type[42]) by the law in force in that year."""
    first, days = weekday(y, m, 1), days_in_month(y, m)
    off = holidays_of_year(y)
    day, type_ = [0] * 42, [0] * 42
    for d in range(1, days + 1):
        date = datetime.date(y, m, d)
        day[first + d - 1] = d
        if date in off:
            type_[first + d - 1] = HOLIDAY
        else:
            type_[first + d - 1] = SATURDAY if date.weekday() == 5 else (SUNDAY if date.weekday() == 6 else WEEKDAY)
    return first, days, day, type_
