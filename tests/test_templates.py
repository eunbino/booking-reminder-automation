from __future__ import annotations

from datetime import datetime

import pytest
from conftest import make_booking

from booking_reminder import templates
from booking_reminder.config import ReminderConfig
from booking_reminder.models import BookingError


@pytest.fixture
def config() -> ReminderConfig:
    return ReminderConfig(place_name="살롱 봄", review_url="https://example.com/review")


def test_day_before_message_contains_key_facts(config):
    text = templates.render("day_before", make_booking(), config)
    assert "홍길동님" in text
    assert "12월 11일 (금)" in text
    assert "10:00" in text
    assert "커트" in text
    assert text.endswith("- 살롱 봄")
    assert "{" not in text and "}" not in text


def test_no_show_and_review_wording(config):
    no_show = templates.render("no_show_followup", make_booking(status="no_show"), config)
    assert "참석하지 못하신" in no_show
    review = templates.render("review_request", make_booking(status="completed"), config)
    assert "https://example.com/review" in review


def test_unknown_kind_raises(config):
    with pytest.raises(BookingError):
        templates.render("birthday", make_booking(), config)


def test_all_kinds_render_within_lms_limit(config):
    for kind in templates.TEMPLATES:
        body = templates.render(kind, make_booking(), config)
        assert templates.sms_byte_length(body) <= templates.LMS_LIMIT


def test_sms_byte_length_counts_korean_as_two_bytes():
    assert templates.sms_byte_length("abc") == 3
    assert templates.sms_byte_length("한글") == 4
    assert templates.sms_byte_length("a한") == 3


def test_message_type_boundary():
    assert templates.message_type("a" * 90) == "SMS"
    assert templates.message_type("a" * 91) == "LMS"
    # 46 Korean characters = 92 bytes -> LMS.
    assert templates.message_type("가" * 45) == "SMS"
    assert templates.message_type("가" * 46) == "LMS"


def test_rendered_reminder_is_lms(config):
    body = templates.render("day_before", make_booking(), config)
    assert templates.message_type(body) == "LMS"


def test_overlong_template_raises(config, monkeypatch):
    monkeypatch.setitem(templates.TEMPLATES, "day_before", "가" * 1500)
    with pytest.raises(templates.MessageTooLong):
        templates.render("day_before", make_booking(), config)


def test_format_date_weekday():
    assert templates.format_date(datetime(2026, 12, 14)) == "12월 14일 (월)"
    assert templates.format_date(datetime(2026, 12, 13)) == "12월 13일 (일)"
