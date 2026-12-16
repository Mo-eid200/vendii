"""Viewing slots, calendar files and showcase links: the pure parts."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

import pytest

from vendii.modules.listing.showcase import link_out, parse_link
from vendii.modules.scheduling import ics
from vendii.modules.scheduling import slots as sl

RULES = sl.Rules(tz="Europe/Tirane", slot_minutes=30, horizon_days=14, notice_hours=12)
# Wednesday 16 Dec 2026, 08:00 UTC = 09:00 in Tirana.
NOW = datetime(2026, 12, 16, 8, 0, tzinfo=UTC)


def test_default_hours_are_monday_to_saturday_nine_to_seven() -> None:
    assert [h[0] for h in sl.DEFAULT_HOURS] == [0, 1, 2, 3, 4, 5]
    assert all(h[1] == time(9) and h[2] == time(19) for h in sl.DEFAULT_HOURS)


def test_check_hours_sorts_and_refuses_bad_rows() -> None:
    assert sl.check_hours([(2, time(14), time(16)), (0, time(9), time(12))])[0][0] == 0
    with pytest.raises(ValueError, match="end_before_start"):
        sl.check_hours([(1, time(12), time(11))])
    with pytest.raises(ValueError, match="hours_overlap"):
        sl.check_hours([(1, time(9), time(12)), (1, time(11), time(13))])
    with pytest.raises(ValueError, match="too_many_hours"):
        sl.check_hours([(0, time(h), time(h, 30)) for h in range(22)])
    # back to back is fine
    assert len(sl.check_hours([(1, time(9), time(12)), (1, time(12), time(13))])) == 2


def test_open_slots_respect_notice_zone_and_busy_times() -> None:
    hours = [(2, time(10), time(12)), (3, time(10), time(11))]  # Wednesday, Thursday
    busy_start = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)  # Thursday 10:00 Tirana
    days = sl.open_slots(NOW, RULES, hours, [(busy_start, busy_start + timedelta(minutes=30))])
    # Wednesday's slots all fall inside the 12-hour notice: that day is left out
    assert days[0]["date"] == "2026-12-17"
    thursday = days[0]["slots"]
    assert [s["start"] for s in thursday] == [busy_start, busy_start + timedelta(minutes=30)]  # type: ignore[index]
    assert [s["free"] for s in thursday] == [False, True]  # type: ignore[index]
    # the next Wednesday is inside the 14-day horizon
    assert "2026-12-23" in [d["date"] for d in days]


def test_slots_follow_wall_clock_across_daylight_saving() -> None:
    rules = sl.Rules(tz="Europe/Tirane", slot_minutes=60, horizon_days=10, notice_hours=0)
    now = datetime(2027, 3, 25, 6, 0, tzinfo=UTC)  # clocks go forward on Sunday 28 March 2027
    days = sl.open_slots(now, rules, [(4, time(10), time(11)), (0, time(10), time(11))], [])
    starts = {d["date"]: d["slots"][0]["start"] for d in days}  # type: ignore[index]
    assert starts["2027-03-26"].hour == 9   # UTC+1 in winter
    assert starts["2027-03-29"].hour == 8   # UTC+2 in summer: still 10:00 in Tirana


def test_offered_checks_grid_hours_notice_and_horizon() -> None:
    hours = [(3, time(10), time(12))]
    thursday_10 = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
    assert sl.offered(thursday_10, NOW, RULES, hours)
    assert sl.offered(thursday_10 + timedelta(minutes=90), NOW, RULES, hours)
    assert not sl.offered(thursday_10 + timedelta(minutes=120), NOW, RULES, hours)  # would end after 12:00
    assert not sl.offered(thursday_10 + timedelta(minutes=10), NOW, RULES, hours)   # off the grid
    assert not sl.offered(thursday_10 - timedelta(days=7), NOW, RULES, hours)       # in the past
    assert not sl.offered(thursday_10 + timedelta(days=21), NOW, RULES, hours)      # past the horizon
    assert not sl.offered(thursday_10.replace(tzinfo=None), NOW, RULES, hours)      # no zone


def test_seller_can_shift_freely_but_sensibly() -> None:
    assert sl.shift_ok(NOW + timedelta(hours=2), NOW)
    assert not sl.shift_ok(NOW + timedelta(minutes=20), NOW)
    assert not sl.shift_ok(NOW + timedelta(days=90), NOW)
    assert not sl.shift_ok(NOW + timedelta(hours=2, minutes=3), NOW)


def test_calendar_file_is_valid_and_escaped() -> None:
    start = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
    body = ics.event(uid="abc@vendii", start=start, end=start + timedelta(minutes=30), summary="Viewing: Flat, Blloku; 2+1",
                     description="https://vendii.al/en/l/X1", location="Rruga e Durrësit " * 8, now=start)
    lines = body.split("\r\n")
    assert lines[0] == "BEGIN:VCALENDAR" and body.endswith("END:VCALENDAR\r\n")
    assert "DTSTART:20261217T090000Z" in lines and "DTEND:20261217T093000Z" in lines
    assert "SUMMARY:Viewing: Flat\\, Blloku\\; 2+1" in lines
    assert all(len(x.encode()) <= 75 for x in lines)
    assert any(x.startswith(" ") for x in lines)  # the long location was folded
    assert "STATUS:CANCELLED" in ics.event(uid="x", start=start, end=start, summary="s", cancelled=True)


@pytest.mark.parametrize(("raw", "kind", "provider", "url"), [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10", "video", "youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("youtu.be/dQw4w9WgXcQ", "video", "youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://youtube.com/shorts/dQw4w9WgXcQ", "video", "youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://vimeo.com/123456789", "video", "vimeo", "https://vimeo.com/123456789"),
    ("https://player.vimeo.com/video/123456789?h=x", "video", "vimeo", "https://vimeo.com/123456789"),
    ("https://my.matterport.com/show/?m=SxQL3iGyoDo", "tour", "matterport", "https://my.matterport.com/show/?m=SxQL3iGyoDo"),
    ("https://kuula.co/share/collection/7lVcW?fs=1", "tour", "kuula", "https://kuula.co/share/collection/7lVcW"),
    ("https://kuula.co/share/N1rXs", "tour", "kuula", "https://kuula.co/share/N1rXs"),
    ("https://www.klapty.com/tour/4Q8ZqYbCdA", "tour", "klapty", "https://www.klapty.com/tour/4Q8ZqYbCdA"),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "tour", "youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
])
def test_known_links_are_rebuilt_from_their_id(raw: str, kind: str, provider: str, url: str) -> None:
    got = parse_link(raw, kind)  # type: ignore[arg-type]
    assert (got.provider, got.url) == (provider, url)
    assert got.embed.startswith("https://")


@pytest.mark.parametrize(("raw", "kind"), [
    ("https://evil.example/watch?v=dQw4w9WgXcQ", "video"),
    ("https://www.youtube.com.evil.example/watch?v=dQw4w9WgXcQ", "video"),
    ("https://user:pw@www.youtube.com/watch?v=dQw4w9WgXcQ", "video"),
    ("https://www.youtube.com/watch?v=short", "video"),
    ("javascript:alert(1)", "video"),
    ("https://vimeo.com/123456789", "tour"),          # Vimeo is not a 3D tour provider
    ("https://my.matterport.com/show/?m=<script>", "tour"),
    ("https://kuula.co/profile/someone", "tour"),
    ("", "tour"),
])
def test_anything_else_is_refused(raw: str, kind: str) -> None:
    with pytest.raises(ValueError, match="unsupported_link"):
        parse_link(raw, kind)  # type: ignore[arg-type]


def test_embeds_never_track_more_than_needed() -> None:
    assert parse_link("https://youtu.be/dQw4w9WgXcQ", "video").embed.startswith("https://www.youtube-nocookie.com/embed/")
    assert "dnt=1" in parse_link("https://vimeo.com/123456789", "video").embed
    assert link_out("https://old.example/x", "tour") is None
    assert link_out(None, "video") is None
