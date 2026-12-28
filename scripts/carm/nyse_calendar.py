#!/usr/bin/env python3
"""NYSE trading-day helpers. Weekends and full-day exchange holidays only."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def now_et():
    return datetime.now(ET)


def _nth_weekday(year, month, weekday, n):
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year, month, weekday):
    if month == 12:
        d = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        d = date(year, month + 1, 1) - timedelta(days=1)
    d -= timedelta(days=(d.weekday() - weekday) % 7)
    return d


def _easter(year):
    """Anonymous Gregorian algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _observed(d, saturday_friday=True):
    if d.weekday() == 5 and saturday_friday:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def nyse_holidays(year):
    """Full-day NYSE holidays for a calendar year, including observed dates."""
    hol = set()
    ny = date(year, 1, 1)
    # New Year's Day: Sunday -> Monday. Saturday is NOT observed on the prior Friday.
    if ny.weekday() == 6:
        hol.add(date(year, 1, 2))
    elif ny.weekday() != 5:
        hol.add(ny)
    hol.add(_nth_weekday(year, 1, 0, 3))   # MLK
    hol.add(_nth_weekday(year, 2, 0, 3))   # Presidents
    hol.add(_easter(year) - timedelta(days=2))  # Good Friday
    hol.add(_last_weekday(year, 5, 0))     # Memorial Day
    if year >= 2022:
        hol.add(_observed(date(year, 6, 19)))  # Juneteenth
    hol.add(_observed(date(year, 7, 4)))
    hol.add(_nth_weekday(year, 9, 0, 1))   # Labor Day
    hol.add(_nth_weekday(year, 11, 3, 4))  # Thanksgiving
    hol.add(_observed(date(year, 12, 25)))
    # If next New Year's Day is Saturday, NYSE is closed Friday Dec 31.
    nxt = date(year + 1, 1, 1)
    if nxt.weekday() == 5:
        hol.add(date(year, 12, 31))
    return hol


def is_nyse_holiday(d):
    if isinstance(d, datetime):
        d = d.date()
    return d in nyse_holidays(d.year)


def is_trading_day(d):
    if isinstance(d, datetime):
        d = d.date()
    return d.weekday() < 5 and not is_nyse_holiday(d)


def skip_reason(d=None):
    d = d or now_et().date()
    if d.weekday() >= 5:
        return f"{d.isoformat()} is a weekend"
    if is_nyse_holiday(d):
        return f"{d.isoformat()} is an NYSE holiday"
    return None
