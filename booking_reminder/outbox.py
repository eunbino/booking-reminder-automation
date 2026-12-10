"""Outbox writing and the idempotency log.

Two small files keep the automation safe to run every hour (or twice, or after a
crash):

* ``outbox/messages.jsonl`` - append-only queue a gateway (or a human) can read.
* ``state/sent_log.jsonl``  - one line per message key (``booking_id:kind``)
  that was already handed to the outbox, so re-runs never send duplicates.

Writes use a temporary file + ``os.replace`` for the log and ``flush`` +
``fsync`` for the queue, so a half-written file never becomes the current state.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Sequence

from .models import Message


@dataclass(frozen=True)
class SentRecord:
    key: str
    kind: str
    booking_id: str
    due_at: datetime
    sent_at: datetime

    def to_json(self) -> dict[str, str]:
        return {
            "key": self.key,
            "kind": self.kind,
            "booking_id": self.booking_id,
            "due_at": self.due_at.isoformat(timespec="minutes"),
            "sent_at": self.sent_at.isoformat(timespec="minutes"),
        }


class SentLog:
    """Append-only JSONL list of message keys that were already sent."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._keys: set[str] = set()
        self._loaded = False

    def load(self) -> set[str]:
        if self._loaded:
            return self._keys
        self._keys = {record.key for record in self.records()}
        self._loaded = True
        return self._keys

    def records(self) -> list[SentRecord]:
        if not self.path.exists():
            return []
        records: list[SentRecord] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
                records.append(
                    SentRecord(
                        key=payload["key"],
                        kind=payload.get("kind", ""),
                        booking_id=payload.get("booking_id", ""),
                        due_at=datetime.fromisoformat(payload["due_at"]),
                        sent_at=datetime.fromisoformat(payload["sent_at"]),
                    )
                )
            except (KeyError, ValueError):
                # A corrupt line must not block future runs; skip and keep going.
                continue
        return records

    @property
    def keys(self) -> set[str]:
        return self.load()

    def append(self, records: Iterable[SentRecord]) -> int:
        new = list(records)
        if not new:
            return 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        existing = self.path.read_text(encoding="utf-8") if self.path.exists() else ""
        lines = "".join(json.dumps(record.to_json(), ensure_ascii=False) + "\n" for record in new)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(existing + lines, encoding="utf-8")
        os.replace(tmp, self.path)
        self._keys.update(record.key for record in new)
        self._loaded = True
        return len(new)

    def clear(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("", encoding="utf-8")
        self._keys.clear()
        self._loaded = True


def message_record(message: Message, sent_at: datetime) -> SentRecord:
    return SentRecord(
        key=message.key,
        kind=message.kind,
        booking_id=message.booking_id,
        due_at=message.due_at,
        sent_at=sent_at,
    )


def append_messages(messages: Sequence[Message], path: str | Path, sent_at: datetime) -> int:
    """Append messages to the JSONL outbox and return how many were written."""
    if not messages:
        return 0
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for message in messages:
            handle.write(json.dumps(_message_payload(message, sent_at), ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return len(messages)


def _message_payload(message: Message, sent_at: datetime) -> dict[str, object]:
    return {
        "key": message.key,
        "kind": message.kind,
        "kind_label": message.label,
        "booking_id": message.booking_id,
        "customer_name": message.customer_name,
        "to": message.to,
        "channel": message.channel,
        "body": message.body,
        "due_at": message.due_at.isoformat(timespec="minutes"),
        "sent_at": sent_at.isoformat(timespec="minutes"),
        "risk_score": message.risk_score,
    }


def deliver(messages: Sequence[Message], *, outbox: str | Path, state: SentLog, sent_at: datetime) -> int:
    """Write messages to the outbox, then mark them sent. Returns the number written."""
    count = append_messages(messages, outbox, sent_at)
    state.append(message_record(message, sent_at) for message in messages)
    return count
