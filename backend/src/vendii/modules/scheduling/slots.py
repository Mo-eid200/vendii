"""Pure: the weekly viewing hours of a listing turned into bookable slots, and the checks on a chosen time.

Weekdays count from Monday (0) to Sunday (6), like `date.weekday()`. Hours are wall-clock times in the listing's
time zone, so a slot at 10:00 stays at 10:00 across a daylight-saving change. All datetimes going in and out are
timezone-aware; the API speaks UTC.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

UTC = ZoneInfo("UTC")

# When the seller has not set hours: Monday to Saturday, 09:00 to 19:00.
DEFAULT_HOURS: tuple[tuple[int, time, time], ...] = tuple((wd, time(9), time(19)) for wd in range(6))
MAX_ROWS = 21


@dataclass(frozen=True, slots=True)
class Rules:
    tz: str
    slot_minutes: int
    horizon_days: int
    notice_hours: int


def check_hours(rows: Sequence[tuple[int, time, time]]) -> list[tuple[int, time, time]]:
    """Sorted, with no overlaps inside a day; raises ValueError with a short code otherwise."""
    if len(rows) > MAX_ROWS:
        raise ValueError("too_many_hours")
    out = sorted(rows)
    for wd, start, end in out:
        if not 0 <= wd <= 6:
            raise ValueError("bad_weekday")
        if end <= start:
            raise ValueError("end_before_start")
    for a, b in pairwise(out):
        if a[0] == b[0] and b[1] < a[2]:
            raise ValueError("hours_overlap")
    return out


def _local(d: date, t: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(d, t, tzinfo=tz)


def _overlaps(start: datetime, end: datetime, busy: Iterable[tuple[datetime, datetime]]) -> bool:
    return any(start < b_end and b_start < end for b_start, b_end in busy)


def open_slots(now: datetime, rules: Rules, hours: Sequence[tuple[int, time, time]],
               busy: Sequence[tuple[datetime, datetime]]) -> list[dict[str, object]]:
    """Days from today (in the listing's zone) through the horizon, each with its slots: start and end in UTC and
    whether it is still free. Slots before the notice period are left out; days with no slot at all too."""
    tz = ZoneInfo(rules.tz)
    step = timedelta(minutes=rules.slot_minutes)
    earliest = now + timedelta(hours=rules.notice_hours)
    today = now.astimezone(tz).date()
    days: list[dict[str, object]] = []
    for i in range(rules.horizon_days + 1):
        d = today + timedelta(days=i)
        slots: list[dict[str, object]] = []
        for wd, start, end in hours:
            if wd != d.weekday():
                continue
            cur, stop = _local(d, start, tz), _local(d, end, tz)
            while cur + step <= stop:
                if cur >= earliest:
                    s_utc, e_utc = cur.astimezone(UTC), (cur + step).astimezone(UTC)
                    slots.append({"start": s_utc, "end": e_utc, "free": not _overlaps(s_utc, e_utc, busy)})
                cur += step
        if slots:
            days.append({"date": d.isoformat(), "slots": slots})
    return days


def offered(start: datetime, now: datetime, rules: Rules, hours: Sequence[tuple[int, time, time]]) -> bool:
    """Is this exact start one of the listing's slots right now (inside its hours, on the grid, after the notice
    period and before the horizon)? Being free is checked separately, against the database."""
    if start.tzinfo is None:
        return False
    tz = ZoneInfo(rules.tz)
    local = start.astimezone(tz)
    if start < now + timedelta(hours=rules.notice_hours):
        return False
    if local.date() > now.astimezone(tz).date() + timedelta(days=rules.horizon_days):
        return False
    step = timedelta(minutes=rules.slot_minutes)
    for wd, h_start, h_end in hours:
        if wd != local.weekday():
            continue
        first, stop = _local(local.date(), h_start, tz), _local(local.date(), h_end, tz)
        if first <= local and local + step <= stop and (local - first) % step == timedelta(0):
            return True
    return False


def shift_ok(start: datetime, now: datetime, *, max_days: int = 60) -> bool:
    """A time the seller proposes freely: at least an hour from now, at most `max_days` ahead, on a 5-minute mark."""
    if start.tzinfo is None:
        return False
    return (now + timedelta(hours=1) <= start <= now + timedelta(days=max_days)
            and start.second == 0 and start.microsecond == 0 and start.minute % 5 == 0)
