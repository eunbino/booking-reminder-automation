"""Markdown / plain-text reports for the shop owner."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Sequence

from . import risk as risk_mod
from .config import ReminderConfig
from .models import KIND_LABELS, Booking, Message
from .scheduler import summarise

STATUS_LABELS = {
    "pending": "미확정",
    "confirmed": "확정",
    "completed": "완료",
    "cancelled": "취소",
    "no_show": "노쇼",
}


def status_breakdown(bookings: Sequence[Booking]) -> dict[str, int]:
    counter = Counter(b.status for b in bookings)
    return {status: counter.get(status, 0) for status in STATUS_LABELS}


def no_show_rate(bookings: Sequence[Booking]) -> float | None:
    """No-shows divided by finished reservations (completed + no-show)."""
    finished = [b for b in bookings if b.status in ("completed", "no_show")]
    if not finished:
        return None
    missed = sum(1 for b in finished if b.status == "no_show")
    return missed / len(finished)


def daily_load(bookings: Sequence[Booking], start: datetime, days: int = 7) -> list[tuple[str, int, int]]:
    """(date, reservation count, total party) for the next ``days`` days."""
    rows = []
    for offset in range(days):
        day = (start + timedelta(days=offset)).date()
        todays = [b for b in bookings if b.start_at.date() == day and b.status != "cancelled"]
        rows.append((day.isoformat(), len(todays), sum(b.party for b in todays)))
    return rows


def top_risk(bookings: Sequence[Booking], limit: int = 3, now: datetime | None = None) -> list[tuple[Booking, int, str]]:
    scored = []
    for booking in bookings:
        if not booking.is_active:
            continue
        assessment = risk_mod.assess(booking, now=now)
        scored.append((booking, assessment.score, assessment.label))
    scored.sort(key=lambda item: (-item[1], item[0].start_at))
    return scored[:limit]


def _md_cell(text: str) -> str:
    return text.replace("|", "\\|")


def render_markdown(
    bookings: Sequence[Booking],
    messages: Sequence[Message],
    now: datetime,
    config: ReminderConfig | None = None,
) -> str:
    config = config or ReminderConfig()
    stats = status_breakdown(bookings)
    rate = no_show_rate(bookings)
    upcoming = [b for b in bookings if b.start_at >= now and b.status != "cancelled"]
    due_now = [m for m in messages if m.due_at <= now]
    counts = summarise(messages)

    lines: list[str] = []
    lines.append(f"# {config.place_name} 예약·리마인드 리포트")
    lines.append("")
    lines.append(f"- 기준 시각: **{now:%Y-%m-%d %H:%M}**")
    lines.append(f"- 전체 예약: **{len(bookings)}건** (앞으로 예정 {len(upcoming)}건)")
    lines.append(
        "- 상태: " + " · ".join(f"{label} {stats[key]}건" for key, label in STATUS_LABELS.items())
    )
    rate_text = "계산 불가 (완료·노쇼 이력 없음)" if rate is None else f"{rate * 100:.1f}%"
    lines.append(f"- 노쇼율: **{rate_text}**")
    lines.append("")

    lines.append("## 발송 메시지")
    lines.append("")
    lines.append(f"- 전체 예정: **{len(messages)}건** · 이미 발송 시각 지남: **{len(due_now)}건**")
    lines.append("- 종류별: " + " · ".join(f"{KIND_LABELS[k]} {counts[k]}건" for k in counts))
    lines.append("")

    lines.append("## 향후 7일 예약량")
    lines.append("")
    lines.append("| 날짜 | 예약 | 인원 |")
    lines.append("| --- | ---: | ---: |")
    for day, count, party in daily_load(bookings, now):
        lines.append(f"| {day} | {count} | {party} |")
    lines.append("")

    risky = top_risk(bookings, limit=5, now=now)
    lines.append("## 노쇼 위험 상위")
    lines.append("")
    if not risky:
        lines.append("_예정된 예약이 없습니다._")
    else:
        lines.append("| 예약 | 고객 | 일시 | 위험도 |")
        lines.append("| --- | --- | --- | --- |")
        for booking, score, label in risky:
            lines.append(
                f"| {_md_cell(booking.booking_id)} | {_md_cell(booking.customer_name)} "
                f"| {booking.start_at:%m-%d %H:%M} | {label} ({score}) |"
            )
    lines.append("")

    lines.append("## 향후 발송 일정")
    lines.append("")
    upcoming_messages = [m for m in sorted(messages, key=lambda m: m.due_at) if m.due_at >= now][:10]
    if not upcoming_messages:
        lines.append("_예정된 메시지가 없습니다._")
    else:
        lines.append("| 발송 시각 | 종류 | 고객 | 서비스 |")
        lines.append("| --- | --- | --- | --- |")
        for message in upcoming_messages:
            lines.append(
                f"| {message.due_at:%m-%d %H:%M} | {message.label} "
                f"| {_md_cell(message.customer_name)} | {_md_cell(message.service)} |"
            )
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("_이 리포트는 예약 CSV/JSON에서 자동 생성되었습니다. 고객 연락처는 마스킹되어 표시됩니다._")
    return "\n".join(lines)

