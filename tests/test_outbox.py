from __future__ import annotations

import json
from datetime import datetime

from conftest import make_booking

from booking_reminder.config import ReminderConfig
from booking_reminder.outbox import SentLog, append_messages, deliver, message_record
from booking_reminder.scheduler import Planner


def test_sent_log_roundtrip(tmp_path):
    path = tmp_path / "state" / "sent_log.jsonl"
    log = SentLog(path)
    assert log.keys == set()

    message = Planner(ReminderConfig()).build([make_booking()])[0]
    assert log.append([message_record(message, datetime(2026, 12, 10, 18, 0))]) == 1

    reloaded = SentLog(path)
    assert reloaded.keys == {message.key}
    record = reloaded.records()[0]
    assert record.kind == "day_before"
    assert record.booking_id == "B-TEST"


def test_corrupt_lines_are_skipped(tmp_path):
    path = tmp_path / "sent_log.jsonl"
    path.write_text(
        '{"key": "A", "kind": "day_before", "booking_id": "B-1",'
        ' "due_at": "2026-12-10T18:00", "sent_at": "2026-12-10T18:00"}\n'
        "not json\n"
        '{"kind": "day_before"}\n',
        encoding="utf-8",
    )
    log = SentLog(path)
    assert log.keys == {"A"}
    assert len(log.records()) == 1


def test_clear_empties_log(tmp_path):
    path = tmp_path / "sent_log.jsonl"
    log = SentLog(path)
    message = Planner(ReminderConfig()).build([make_booking()])[0]
    log.append([message_record(message, datetime(2026, 12, 10, 18, 0))])
    log.clear()
    assert log.keys == set()
    assert path.read_text(encoding="utf-8") == ""


def test_append_messages_writes_jsonl(tmp_path):
    outbox = tmp_path / "out" / "messages.jsonl"
    messages = Planner(ReminderConfig()).build([make_booking()])
    assert append_messages(messages, outbox, datetime(2026, 12, 10, 18, 0)) == 2

    lines = outbox.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    payload = json.loads(lines[0])
    assert payload["kind"] == "day_before"
    assert payload["to"] == "010-1234-5678"
    assert "홍길동님" in payload["body"]
    assert payload["sent_at"] == "2026-12-10T18:00"


def test_deliver_marks_state_and_is_idempotent(tmp_path):
    config = ReminderConfig()
    planner = Planner(config)
    booking = make_booking(start_at=datetime(2026, 12, 11, 10, 0))
    state = SentLog(tmp_path / "state.jsonl")
    outbox = tmp_path / "outbox.jsonl"
    now = datetime(2026, 12, 10, 18, 0)

    due = planner.due(planner.build([booking], state.keys), now)
    assert len(due) == 1
    assert deliver(due, outbox=outbox, state=state, sent_at=now) == 1

    # Second run one hour later must not send the same reminder again.
    later = datetime(2026, 12, 10, 19, 0)
    assert planner.due(planner.build([booking], state.keys), later) == []
    assert len(outbox.read_text(encoding="utf-8").strip().splitlines()) == 1


def test_append_messages_with_no_messages_is_noop(tmp_path):
    outbox = tmp_path / "outbox.jsonl"
    assert append_messages([], outbox, datetime(2026, 12, 10, 18, 0)) == 0
    assert not outbox.exists()
