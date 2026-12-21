"""Read booking rows from CSV or JSON into :class:`Booking` objects.

The loader is forgiving about column names (Korean or English aliases) and about
date string formats, but strict about what it cannot interpret: every bad row is
reported with its line number instead of being dropped silently.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .models import STATUSES, Booking, BookingError

# Column aliases accepted in the input file (keys are the canonical names).
ALIASES: dict[str, tuple[str, ...]] = {
    "booking_id": ("booking_id", "id", "예약번호", "예약_id", "예약id"),
    "customer_name": ("customer_name", "name", "고객명", "이름", "예약자"),
    "phone": ("phone", "tel", "연락처", "전화번호", "휴대폰"),
    "service": ("service", "menu", "서비스", "시술", "메뉴"),
    "start_at": ("start_at", "datetime", "시작시각", "예약일시", "예약시간", "일시"),
    "party": ("party", "party_size", "인원", "인원수"),
    "status": ("status", "상태", "예약상태"),
    "notes": ("notes", "memo", "메모", "요청사항", "비고"),
    "source": ("source", "channel", "유입경로", "예약경로"),
    "prior_no_shows": ("prior_no_shows", "noshow_count", "과거노쇼", "노쇼횟수"),
    "prior_visits": ("prior_visits", "visit_count", "방문이력", "방문횟수"),
    "created_at": ("created_at", "예약생성일시", "접수일시"),
}

REQUIRED = ("booking_id", "customer_name", "phone", "service", "start_at")

DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y.%m.%d %H:%M",
    "%Y-%m-%d",
)

STATUS_ALIASES = {
    "pending": "pending",
    "미확정": "pending",
    "대기": "pending",
    "접수": "pending",
    "confirmed": "confirmed",
    "확정": "confirmed",
    "예약확정": "confirmed",
    "completed": "completed",
    "완료": "completed",
    "방문": "completed",
    "이용완료": "completed",
    "cancelled": "cancelled",
    "canceled": "cancelled",
    "취소": "cancelled",
    "no_show": "no_show",
    "noshow": "no_show",
    "노쇼": "no_show",
    "미방문": "no_show",
}


class SchemaError(BookingError):
    """The file cannot be used at all (missing required columns, bad JSON shape)."""


@dataclass
class RowError:
    line: int
    message: str

    def __str__(self) -> str:  # pragma: no cover - display helper
        return f"{self.line}행: {self.message}"


@dataclass
class LoadResult:
    bookings: list[Booking] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    path: Path | None = None

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def skipped_rows(self) -> int:
        return len(self.errors)

    def summary(self) -> str:
        base = f"{len(self.bookings)}건 로드"
        if self.errors:
            base += f", {len(self.errors)}건 오류"
        return base


def parse_datetime(value: Any, field_name: str) -> datetime:
    """Parse a date/time cell, accepting the common Korean spreadsheet formats."""
    if isinstance(value, datetime):
        return value
    if value is None or str(value).strip() == "":
        raise BookingError(f"{field_name} value is empty.")
    text = str(value).strip()
    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise BookingError(f"could not parse {field_name} date: {text!r} (e.g. 2026-12-11 18:30)")


def parse_int(value: Any, field_name: str, default: int = 0) -> int:
    if value is None or str(value).strip() == "":
        return default
    if isinstance(value, bool):
        raise BookingError(f"invalid {field_name} value: {value!r}")
    if isinstance(value, int):
        return value
    text = str(value).strip().replace(",", "")
    for suffix in ("명", "건", "회"):
        text = text.replace(suffix, "")
    try:
        return int(float(text))
    except ValueError as exc:
        raise BookingError(f"{field_name} value is not a number: {value!r}") from exc


def normalise_status(value: Any) -> str:
    if value is None or str(value).strip() == "":
        return "confirmed"
    key = str(value).strip().lower()
    if key in STATUS_ALIASES:
        return STATUS_ALIASES[key]
    raise BookingError(f"unknown booking status: {value!r} (allowed: {', '.join(STATUSES)})")


def _pick(row: dict[str, Any], canonical: str) -> Any:
    lowered = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    for alias in ALIASES[canonical]:
        if alias.lower() in lowered:
            return lowered[alias.lower()]
    return None


def _present_columns(row: dict[str, Any]) -> set[str]:
    return {str(k).strip().lower() for k in row if k is not None}


def _check_required(columns: set[str]) -> None:
    missing = []
    for canonical in REQUIRED:
        if not any(alias.lower() in columns for alias in ALIASES[canonical]):
            missing.append(canonical)
    if missing:
        raise SchemaError(
            "missing required column(s): " + ", ".join(missing) +
            f" (accepted name example: {ALIASES['start_at'][3]} / start_at)"
        )


def build_booking(row: dict[str, Any], line: int) -> Booking:
    try:
        booking_id = str(_pick(row, "booking_id") or "").strip()
        if not booking_id:
            raise BookingError("booking id is empty.")
        name = str(_pick(row, "customer_name") or "").strip()
        if not name:
            raise BookingError("customer name is empty.")
        phone = str(_pick(row, "phone") or "").strip()
        if len("".join(ch for ch in phone if ch.isdigit())) < 8:
            raise BookingError(f"invalid phone number: {phone!r}")
        service = str(_pick(row, "service") or "").strip() or "예약"
        start_at = parse_datetime(_pick(row, "start_at"), "시작시각")
        created_raw = _pick(row, "created_at")
        created_at = parse_datetime(created_raw, "접수일시") if created_raw not in (None, "") else None
        return Booking(
            booking_id=booking_id,
            customer_name=name,
            phone=phone,
            service=service,
            start_at=start_at,
            party=parse_int(_pick(row, "party"), "인원", default=1),
            status=normalise_status(_pick(row, "status")),
            notes=str(_pick(row, "notes") or "").strip(),
            source=str(_pick(row, "source") or "unknown").strip(),
            prior_no_shows=parse_int(_pick(row, "prior_no_shows"), "과거노쇼", default=0),
            prior_visits=parse_int(_pick(row, "prior_visits"), "방문이력", default=0),
            created_at=created_at,
            raw={k: v for k, v in row.items() if k is not None},
        )
    except BookingError as exc:
        raise BookingError(str(exc)) from exc


def load_csv(path: Path) -> LoadResult:
    result = LoadResult(path=path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise SchemaError("CSV file has no header row.")
        _check_required({name.strip().lower() for name in reader.fieldnames})
        for offset, row in enumerate(reader, start=2):  # line 1 is the header
            if all((value or "").strip() == "" for value in row.values() if isinstance(value, str)):
                continue
            try:
                result.bookings.append(build_booking(row, offset))
            except BookingError as exc:
                result.errors.append(RowError(offset, str(exc)))
    _sort(result)
    return result


def load_json(path: Path) -> LoadResult:
    result = LoadResult(path=path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SchemaError(f"JSON parse failed: {exc}") from exc

    if isinstance(payload, dict):
        rows = payload.get("bookings")
        if rows is None:
            # A single booking object is also accepted.
            rows = [payload]
    else:
        rows = payload
    if not isinstance(rows, list):
        raise SchemaError("JSON must be an array of booking objects or {\"bookings\": [...]}.")
    if rows:
        _check_required(_present_columns(rows[0]))

    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            result.errors.append(RowError(index, "예약 객체가 아닙니다."))
            continue
        try:
            result.bookings.append(build_booking(row, index))
        except BookingError as exc:
            result.errors.append(RowError(index, str(exc)))
    _sort(result)
    return result


def _sort(result: LoadResult) -> None:
    result.bookings.sort(key=lambda b: (b.start_at, b.booking_id))


def load_bookings(path: str | Path) -> LoadResult:
    """Load bookings from a .csv or .json file, collecting per-row errors."""
    path = Path(path)
    if not path.exists():
        raise SchemaError(f"file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return load_csv(path)
    if suffix in (".json", ".jsonl"):
        return load_json(path)
    raise SchemaError(f"unsupported format: {suffix} (.csv or .json)")


def to_rows(bookings: Iterable[Booking]) -> list[dict[str, Any]]:
    """Serialise bookings back to plain dicts (used by the dashboard export)."""
    return [
        {
            "booking_id": b.booking_id,
            "customer_name": b.customer_name,
            "phone": b.phone,
            "service": b.service,
            "start_at": b.start_at.strftime("%Y-%m-%d %H:%M"),
            "party": b.party,
            "status": b.status,
            "source": b.source,
            "notes": b.notes,
            "prior_no_shows": b.prior_no_shows,
            "prior_visits": b.prior_visits,
        }
        for b in bookings
    ]
