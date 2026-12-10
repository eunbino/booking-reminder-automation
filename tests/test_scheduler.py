from __future__ import annotations

from datetime import datetime

import pytest
from conftest import make_booking

from booking_reminder.config import ReminderConfig
from booking_reminder.scheduler import Planner, summarise


@pytest.fixture
def planner() -> Planner:
    return Planner(ReminderConfig(place_name="살롱 봄"))


def by_kind(messages):
    return {message.kind: message for message in messages}


def test_confirmed_booking_gets_two_reminders(planner, booking):
    messages = by_kind(planner.candidates(booking))
    assert set(messages) == {"day_before", "same_day"}
    # Day before at 18:00, same day 2 hours before 10:00 -> 08:00 shifted to 09:00.
    assert messages["day_before"].due_at == datetime(2026, 12, 10, 18, 0)
    assert messages["same_day"].due_at == datetime(2026, 12, 11, 9, 0)


def test_pending_booking_gets_confirmation_prompt(planner):
    booking = make_booking(
        status="pending",
        created_at=datetime(2026, 12, 10, 8, 0),
        start_at=datetime(2026, 12, 11, 16, 30),
    )
    messages = by_kind(planner.candidates(booking))
    assert set(messages) == {"confirm_request"}
    # 08:00 + 12h = 20:00 (quiet hours end) -> next morning 09:00.
    assert messages["confirm_request"].due_at == datetime(2026, 12, 11, 9, 0)


def test_pending_without_created_at_has_no_messages(planner):
    booking = make_booking(status="pending", created_at=None)
    assert planner.candidates(booking) == []


def test_confirmation_prompt_is_skipped_when_it_would_arrive_after_visit(planner):
    booking = make_booking(
        status="pending",
        created_at=datetime(2026, 12, 10, 23, 0),
        start_at=datetime(2026, 12, 11, 10, 0),
    )
    assert "confirm_request" not in by_kind(planner.candidates(booking))


def test_cancelled_booking_gets_nothing(planner):
    booking = make_booking(status="cancelled")
    assert planner.candidates(booking) == []


def test_completed_booking_gets_review_request(planner):
    booking = make_booking(
        status="completed",
        start_at=datetime(2026, 12, 10, 11, 0),
    )
    messages = by_kind(planner.candidates(booking))
    assert set(messages) == {"review_request"}
    assert messages["review_request"].due_at == datetime(2026, 12, 11, 11, 0)


def test_no_show_followup_respects_quiet_hours(planner):
    booking = make_booking(status="no_show", start_at=datetime(2026, 12, 9, 17, 0))
    messages = by_kind(planner.candidates(booking))
    assert set(messages) == {"no_show_followup"}
    # 17:00 + 3h = 20:00 -> next business morning 09:00.
    assert messages["no_show_followup"].due_at == datetime(2026, 12, 10, 9, 0)


def test_same_day_reminder_is_dropped_when_it_cannot_beat_the_visit(planner):
    booking = make_booking(start_at=datetime(2026, 12, 11, 0, 30))
    kinds = by_kind(planner.candidates(booking))
    assert "same_day" not in kinds
    assert "day_before" in kinds


def test_shift_into_quiet_hours_boundaries():
    planner = Planner(ReminderConfig(quiet_hours=(9, 20)))
    assert planner.shift_into_quiet_hours(datetime(2026, 12, 11, 7, 30)) == datetime(2026, 12, 11, 9, 0)
    assert planner.shift_into_quiet_hours(datetime(2026, 12, 11, 20, 0)) == datetime(2026, 12, 12, 9, 0)
    assert planner.shift_into_quiet_hours(datetime(2026, 12, 11, 23, 59)) == datetime(2026, 12, 12, 9, 0)
    assert planner.shift_into_quiet_hours(datetime(2026, 12, 11, 12, 0)) == datetime(2026, 12, 11, 12, 0)


def test_plan_is_sorted_and_deduplicated(planner):
    first = make_booking(booking_id="B-1")
    duplicate = make_booking(booking_id="B-1")
    later = make_booking(booking_id="B-2", start_at=datetime(2026, 12, 15, 10, 0))
    plan = planner.build([later, first, duplicate])
    assert [message.booking_id for message in plan] == ["B-1", "B-1", "B-2", "B-2"]
    assert plan == sorted(plan, key=lambda m: (m.due_at, m.booking_id, m.kind))
    assert len(plan) == 4


def test_already_sent_messages_are_excluded(planner, booking):
    plan = planner.build([booking])
    sent = {plan[0].key}
    assert {m.key for m in planner.build([booking], sent)} == {plan[1].key}


def test_due_uses_grace_window(planner, booking):
    plan = planner.build([booking])
    day_before = [m for m in plan if m.kind == "day_before"][0]

    assert planner.due(plan, datetime(2026, 12, 10, 17, 0)) == []
    assert planner.due(plan, datetime(2026, 12, 10, 18, 0)) == [day_before]
    assert planner.due(plan, datetime(2026, 12, 10, 20, 0)) == [day_before]
    # Six hours of grace: a job that missed the 18:00 slot can still catch up.
    assert planner.due(plan, datetime(2026, 12, 11, 0, 0)) == [day_before]
    assert planner.due(plan, datetime(2026, 12, 11, 1, 0)) == []


def test_summarise_counts_every_kind(planner, booking):
    counts = summarise(planner.build([booking]))
    assert counts == {
        "confirm_request": 0,
        "day_before": 1,
        "same_day": 1,
        "no_show_followup": 0,
        "review_request": 0,
    }


def test_message_includes_risk_metadata(planner):
    booking = make_booking(prior_no_shows=2)
    message = planner.candidates(booking)[0]
    assert message.risk_score >= 50
    assert any("노쇼" in reason for reason in message.risk_reasons)


def test_invalid_quiet_hours_rejected():
    with pytest.raises(ValueError):
        ReminderConfig(quiet_hours=(20, 9))
    with pytest.raises(ValueError):
        ReminderConfig(day_before_hour=23)
