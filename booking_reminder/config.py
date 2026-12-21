"""Settings for reminder timing, quiet hours and branding.

Defaults are tuned for a single-location Korean small business (salon, clinic or
restaurant) that works with SMS/LMS text messages.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReminderConfig:
    """Timing rules. Every value can be overridden from the CLI."""

    place_name: str = "살롱 봄"
    #: Hour at which the "day before" reminder goes out.
    day_before_hour: int = 18
    #: How long before the appointment the same-day reminder goes out.
    same_day_lead_hours: int = 2
    #: Days after a completed visit to ask for a review.
    review_delay_days: int = 1
    review_hour: int = 11
    #: Hours after a missed appointment to send the rebooking message.
    no_show_delay_hours: int = 3
    #: Hours after a pending request is created to ask for confirmation.
    pending_confirm_delay_hours: int = 12
    #: Customer-facing hours (start inclusive, end exclusive). Nothing is sent outside.
    quiet_hours: tuple[int, int] = (9, 20)
    review_url: str = "https://example.com/review"
    #: Overdue messages are still sent if they are at most this many hours late.
    grace_hours: int = 6

    def __post_init__(self) -> None:
        start, end = self.quiet_hours
        if not (0 <= start < end <= 24):
            raise ValueError(f"invalid quiet_hours range: {self.quiet_hours}")
        if self.day_before_hour < start or self.day_before_hour >= end:
            raise ValueError("day_before_hour must fall inside quiet_hours.")
        if self.review_hour < start or self.review_hour >= end:
            raise ValueError("review_hour must fall inside quiet_hours.")
