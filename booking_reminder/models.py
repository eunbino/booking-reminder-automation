"""Core data types for the booking reminder toolkit.

All datetimes in this project are *naive local store time* (no timezone offset).
Korea has no daylight saving time, so this keeps CSV/JSON inputs and CLI flags
simple and unambiguous for a single-store deployment. Every timestamp is
produced and compared in the same local timezone.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# Booking lifecycle states used across loaders, scheduler and reports.
STATUSES = ("pending", "confirmed", "completed", "cancelled", "no_show")
ACTIVE_STATUSES = frozenset({"pending", "confirmed"})

# Message kinds produced by the scheduler.
KINDS = ("confirm_request", "day_before", "same_day", "no_show_followup", "review_request")

KIND_LABELS = {
    "confirm_request": "예약 확정 안내",
    "day_before": "전날 리마인드",
    "same_day": "당일 리마인드",
    "no_show_followup": "노쇼 안내",
    "review_request": "리뷰 요청",
}


class BookingError(ValueError):
    """Raised when a booking record cannot be interpreted."""


@dataclass(frozen=True)
class Booking:
    """One reservation, normalised from a CSV/JSON row."""

    booking_id: str
    customer_name: str
    phone: str
    service: str
    start_at: datetime
    party: int = 1
    status: str = "confirmed"
    notes: str = ""
    source: str = "unknown"
    prior_no_shows: int = 0
    prior_visits: int = 0
    created_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise BookingError(f"unknown booking status: {self.status!r} (allowed: {', '.join(STATUSES)})")
        if self.party < 1:
            raise BookingError("party must be at least 1.")

    @property
    def is_active(self) -> bool:
        """True while the reservation can still be reminded or cancelled."""
        return self.status in ACTIVE_STATUSES

    @property
    def masked_phone(self) -> str:
        digits = "".join(ch for ch in self.phone if ch.isdigit())
        if len(digits) < 7:
            return self.phone
        return f"{digits[:3]}-{digits[3:5]}**-{digits[-4:]}" if len(digits) >= 9 else self.phone

    @property
    def is_first_visit(self) -> bool:
        return self.prior_visits == 0


@dataclass(frozen=True)
class Message:
    """A single outbound message the scheduler wants to send."""

    kind: str
    booking_id: str
    customer_name: str
    to: str
    body: str
    due_at: datetime
    channel: str = "sms"
    risk_score: int = 0
    risk_reasons: tuple[str, ...] = ()
    service: str = ""
    start_at: datetime | None = None

    @property
    def key(self) -> str:
        """Idempotency key: one message of each kind per booking."""
        return f"{self.booking_id}:{self.kind}"

    @property
    def label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind)
