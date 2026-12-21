"""Korean message templates and SMS/LMS length rules.

Templates are plain strings with ``{placeholders}`` so a shop owner can edit the
wording without touching the scheduling code. Rendering is pure: the same inputs
always produce the same text, which keeps the tests deterministic.
"""

from __future__ import annotations

from datetime import datetime

from .config import ReminderConfig
from .models import Booking, BookingError

WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")

#: Standard Korean mobile text limits (EUC-KR bytes for SMS, characters for LMS).
SMS_LIMIT = 90
LMS_LIMIT = 2000

TEMPLATES: dict[str, str] = {
    "confirm_request": (
        "{name}님, {date} {time} {service} 예약 신청이 접수되었습니다. "
        "확정을 위해 이 문자에 회신 부탁드립니다. - {place}"
    ),
    "day_before": (
        "{name}님, 내일 {date} {time}에 {service} 예약이 있습니다. "
        "방문이 어려우시면 오늘 안에 연락 주세요. - {place}"
    ),
    "same_day": (
        "{name}님, 오늘 {time} {service} 예약 안내드립니다. "
        "10분 전까지 도착 부탁드립니다. - {place}"
    ),
    "no_show_followup": (
        "{name}님, 오늘 {time} 예약에 참석하지 못하신 것 같아 연락드립니다. "
        "다음 방문을 원하시면 편하게 답장 주세요. - {place}"
    ),
    "review_request": (
        "{name}님, 어제 {service} 이용 감사했습니다. "
        "짧은 후기 남겨 주시면 큰 힘이 됩니다: {review_url} - {place}"
    ),
}


class MessageTooLong(BookingError):
    """The rendered message cannot be sent as a single LMS."""


def format_date(value: datetime) -> str:
    return f"{value.month}월 {value.day}일 ({WEEKDAYS[value.weekday()]})"


def format_time(value: datetime) -> str:
    return value.strftime("%H:%M")


def building_context(booking: Booking, config: ReminderConfig) -> dict[str, str]:
    return {
        "name": booking.customer_name,
        "date": format_date(booking.start_at),
        "time": format_time(booking.start_at),
        "service": booking.service,
        "place": config.place_name,
        "party": str(booking.party),
        "review_url": config.review_url,
    }


def render(kind: str, booking: Booking, config: ReminderConfig) -> str:
    """Render the message body for one booking."""
    try:
        template = TEMPLATES[kind]
    except KeyError as exc:
        raise BookingError(f"unknown message kind: {kind!r}") from exc
    body = " ".join(template.format(**building_context(booking, config)).split())
    if sms_byte_length(body) > LMS_LIMIT:
        raise MessageTooLong(f"message exceeds the LMS limit ({LMS_LIMIT} chars): {kind}")
    return body


def sms_byte_length(body: str) -> int:
    """Byte length using the EUC-KR convention (2 bytes per non-ASCII character)."""
    return sum(1 if ord(ch) < 128 else 2 for ch in body)


def message_type(body: str) -> str:
    """'SMS' when the text fits in 90 bytes, otherwise 'LMS'."""
    return "SMS" if sms_byte_length(body) <= SMS_LIMIT else "LMS"
