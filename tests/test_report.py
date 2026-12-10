from __future__ import annotations

from datetime import datetime

from conftest import make_booking

from booking_reminder import report
from booking_reminder.config import ReminderConfig
from booking_reminder.scheduler import Planner


def test_no_show_rate_ignores_open_bookings():
    bookings = [
        make_booking(booking_id="1", status="completed"),
        make_booking(booking_id="2", status="no_show"),
        make_booking(booking_id="3", status="confirmed"),
        make_booking(booking_id="4", status="cancelled"),
    ]
    assert report.no_show_rate(bookings) == 0.5
    assert report.no_show_rate([bookings[2]]) is None


def test_status_breakdown_counts_all_states():
    bookings = [
        make_booking(booking_id="1", status="confirmed"),
        make_booking(booking_id="2", status="confirmed"),
        make_booking(booking_id="3", status="no_show"),
    ]
    assert report.status_breakdown(bookings) == {
        "pending": 0,
        "confirmed": 2,
        "completed": 0,
        "cancelled": 0,
        "no_show": 1,
    }


def test_markdown_report_has_every_section():
    now = datetime(2026, 12, 10, 20, 0)
    bookings = [
        make_booking(booking_id="B-1", status="completed", start_at=datetime(2026, 12, 9, 11, 0)),
        make_booking(booking_id="B-2", status="no_show", start_at=datetime(2026, 12, 9, 15, 0)),
        make_booking(booking_id="B-3", status="confirmed", start_at=datetime(2026, 12, 12, 10, 0)),
        make_booking(booking_id="B-4", status="confirmed", start_at=datetime(2026, 12, 12, 14, 0)),
    ]
    plan = Planner(ReminderConfig(place_name="테스트 살롱")).build(bookings)
    markdown = report.render_markdown(bookings, plan, now, ReminderConfig(place_name="테스트 살롱"))

    assert markdown.startswith("# 테스트 살롱 예약·리마인드 리포트")
    for heading in ("## 발송 메시지", "## 향후 7일 예약량", "## 노쇼 위험 상위", "## 향후 발송 일정"):
        assert heading in markdown
    assert "노쇼율: **50.0%**" in markdown
    assert "| 2026-12-12 | 2 | 2 |" in markdown


def test_upcoming_schedule_excludes_past_messages():
    now = datetime(2026, 12, 10, 20, 0)
    bookings = [make_booking(booking_id="B-9", start_at=datetime(2026, 12, 12, 10, 0))]
    plan = Planner(ReminderConfig()).build(bookings)
    markdown = report.render_markdown(bookings, plan, now)
    schedule = markdown.split("## 향후 발송 일정", 1)[1]
    assert "12-11 18:00" in schedule
    assert "12-12 09:00" in schedule


def test_daily_load_skips_cancelled():
    now = datetime(2026, 12, 10, 0, 0)
    bookings = [
        make_booking(booking_id="1", start_at=datetime(2026, 12, 10, 10, 0), party=2),
        make_booking(booking_id="2", start_at=datetime(2026, 12, 10, 12, 0), status="cancelled"),
        make_booking(booking_id="3", start_at=datetime(2026, 12, 11, 12, 0), party=3),
    ]
    rows = report.daily_load(bookings, now, days=2)
    assert rows == [("2026-12-10", 1, 2), ("2026-12-11", 1, 3)]
