"""Booking confirmation, reminder and no-show follow-up automation for small shops (demo).

A booking message scheduler that uses only the Python standard library.
It reads a booking list (CSV/JSON), works out day-before and same-day
reminders, no-show follow-ups and review requests, and writes them to an
outbox (JSONL).
"""

from .config import ReminderConfig
from .models import Booking, Message
from .scheduler import Planner

__version__ = "1.0.0"
__all__ = ["Booking", "Message", "Planner", "ReminderConfig", "__version__"]
