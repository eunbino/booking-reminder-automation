"""Shared fixtures and small builders for the test suite."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from booking_reminder.models import Booking

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CSV = REPO_ROOT / "data" / "sample_bookings.csv"


def make_booking(**overrides) -> Booking:
    """A confirmed booking at 2026-12-11 10:00 unless overridden."""
    data = {
        "booking_id": "B-TEST",
        "customer_name": "홍길동",
        "phone": "010-1234-5678",
        "service": "커트",
        "start_at": datetime(2026, 12, 11, 10, 0),
        "party": 1,
        "status": "confirmed",
        "created_at": datetime(2026, 12, 9, 9, 0),
        "prior_visits": 3,
    }
    data.update(overrides)
    return Booking(**data)


@pytest.fixture
def booking() -> Booking:
    return make_booking()


@pytest.fixture
def sample_csv() -> Path:
    return SAMPLE_CSV
