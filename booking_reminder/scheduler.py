"""Turn bookings into scheduled reminder messages.

The scheduler is a pure planner: it reads bookings and a configuration and returns
:class:`~booking_reminder.models.Message` objects with a ``due_at`` timestamp.
Nothing is sent here - :mod:`booking_reminder.outbox` handles delivery and the
idempotency log, and the CLI decides whether a run is a dry run or a commit.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Iterable, Sequence

from . import risk, templates
from .config import ReminderConfig
from .models import KIND_LABELS, Booking, Message


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour=hour, minute=minute))


class Planner:
    """Builds the reminder plan for a list of bookings."""

    def __init__(self, config: ReminderConfig | None = None) -> None:
        self.config = config or ReminderConfig()

    # -- quiet hours ---------------------------------------------------
    def shift_into_quiet_hours(self, due: datetime) -> datetime:
        """Move a timestamp forward until it lands inside customer-facing hours."""
        start_hour, end_hour = self.config.quiet_hours
        if start_hour <= due.hour < end_hour:
            return due
        if due.hour >= end_hour:
            return _at(due.date() + timedelta(days=1), start_hour)
        return _at(due.date(), start_hour)

    # -- per-booking candidate messages --------------------------------
    def candidates(self, booking: Booking) -> list[Message]:
        cfg = self.config
        assessment = risk.assess(booking)
        planned: list[tuple[str, datetime]] = []

        if booking.is_active:
            if booking.status == "pending" and booking.created_at is not None:
                due = self.shift_into_quiet_hours(
                    booking.created_at + timedelta(hours=cfg.pending_confirm_delay_hours)
                )
                if due < booking.start_at:
                    planned.append(("confirm_request", due))

            if booking.status == "confirmed":
                due = self.shift_into_quiet_hours(
                    _at(booking.start_at.date() - timedelta(days=1), cfg.day_before_hour)
                )
                if due < booking.start_at:
                    planned.append(("day_before", due))

                # Same-day reminder only for confirmed bookings: a pending request
                # already gets the confirmation prompt instead.
                due = self.shift_into_quiet_hours(
                    booking.start_at - timedelta(hours=cfg.same_day_lead_hours)
                )
                if due <= booking.start_at - timedelta(minutes=30):
                    planned.append(("same_day", due))

        if booking.status == "no_show":
            due = self.shift_into_quiet_hours(
                booking.start_at + timedelta(hours=cfg.no_show_delay_hours)
            )
            planned.append(("no_show_followup", due))

        if booking.status == "completed":
            due = self.shift_into_quiet_hours(
                _at(
                    booking.start_at.date() + timedelta(days=cfg.review_delay_days),
                    cfg.review_hour,
                )
            )
            planned.append(("review_request", due))

        messages = []
        for kind, due_at in planned:
            messages.append(
                Message(
                    kind=kind,
                    booking_id=booking.booking_id,
                    customer_name=booking.customer_name,
                    to=booking.phone,
                    body=templates.render(kind, booking, cfg),
                    due_at=due_at,
                    risk_score=assessment.score,
                    risk_reasons=assessment.reasons,
                    service=booking.service,
                    start_at=booking.start_at,
                )
            )
        return messages

    # -- whole plan ----------------------------------------------------
    def build(self, bookings: Iterable[Booking], sent_keys: Iterable[str] = ()) -> list[Message]:
        """All candidate messages, minus what was already sent, sorted by due time."""
        already_sent = set(sent_keys)
        seen: set[str] = set()
        plan: list[Message] = []
        for booking in sorted(bookings, key=lambda b: (b.start_at, b.booking_id)):
            for message in self.candidates(booking):
                if message.key in already_sent or message.key in seen:
                    continue
                seen.add(message.key)
                plan.append(message)
        plan.sort(key=lambda m: (m.due_at, m.booking_id, m.kind))
        return plan

    def due(
        self,
        messages: Sequence[Message],
        now: datetime,
        grace_hours: int | None = None,
    ) -> list[Message]:
        """Messages that should be sent *now*: due already, but not older than the grace window."""
        grace = self.config.grace_hours if grace_hours is None else grace_hours
        earliest = now - timedelta(hours=grace)
        return [m for m in messages if earliest <= m.due_at <= now]


def summarise(messages: Sequence[Message]) -> dict[str, int]:
    """Count messages per kind (used by the CLI and the report)."""
    counter = Counter(m.kind for m in messages)
    return {kind: counter.get(kind, 0) for kind in KIND_LABELS}
