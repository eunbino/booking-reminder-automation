from __future__ import annotations

from datetime import datetime

import pytest

from booking_reminder import loader
from booking_reminder.loader import RowError, SchemaError, load_bookings, parse_datetime


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_parse_datetime_accepts_common_formats():
    assert parse_datetime("2026-12-11 18:30", "시작시각") == datetime(2026, 12, 11, 18, 30)
    assert parse_datetime("2026-12-11T18:30", "시작시각") == datetime(2026, 12, 11, 18, 30)
    assert parse_datetime("2026.12.11 18:30", "시작시각") == datetime(2026, 12, 11, 18, 30)
    assert parse_datetime("2026/12/11 18:30", "시작시각") == datetime(2026, 12, 11, 18, 30)


def test_parse_datetime_rejects_garbage():
    with pytest.raises(loader.BookingError):
        parse_datetime("12월 11일 저녁", "시작시각")


def test_load_sample_csv(sample_csv):
    result = load_bookings(sample_csv)
    assert result.ok, result.errors
    assert len(result.bookings) == 31
    assert result.bookings[0].start_at <= result.bookings[-1].start_at
    first = result.bookings[0]
    assert first.customer_name == "김서연"
    assert first.status == "completed"
    assert first.prior_visits == 5


def test_load_accepts_english_headers(tmp_path):
    path = write(
        tmp_path,
        "bookings.csv",
        "id,name,phone,service,start_at,party,status\n"
        "A-1,홍길동,010-1111-2222,커트,2026-12-11 10:00,2,확정\n",
    )
    result = load_bookings(path)
    assert result.ok
    booking = result.bookings[0]
    assert booking.booking_id == "A-1"
    assert booking.party == 2
    assert booking.status == "confirmed"


def test_load_reports_row_errors_with_line_numbers(tmp_path):
    path = write(
        tmp_path,
        "bookings.csv",
        "예약번호,고객명,연락처,서비스,시작시각\n"
        "A-1,홍길동,010-1111-2222,커트,2026-12-11 10:00\n"
        "A-2,김철수,010-3333-4444,펌,내일 오후\n"
        "A-3,,010-5555-6666,염색,2026-12-11 11:00\n",
    )
    result = load_bookings(path)
    assert len(result.bookings) == 1
    assert len(result.errors) == 2
    assert isinstance(result.errors[0], RowError)
    assert result.errors[0].line == 3
    assert "date" in result.errors[0].message
    assert result.errors[1].line == 4
    assert "customer name" in result.errors[1].message


def test_missing_required_column_raises(tmp_path):
    path = write(tmp_path, "bad.csv", "예약번호,고객명\nA-1,홍길동\n")
    with pytest.raises(SchemaError) as excinfo:
        load_bookings(path)
    assert "missing required column" in str(excinfo.value)


def test_blank_lines_are_skipped(tmp_path):
    path = write(
        tmp_path,
        "bookings.csv",
        "예약번호,고객명,연락처,서비스,시작시각\n"
        "A-1,홍길동,010-1111-2222,커트,2026-12-11 10:00\n"
        ",,,,\n",
    )
    result = load_bookings(path)
    assert result.ok
    assert len(result.bookings) == 1


def test_json_with_bookings_key(tmp_path):
    path = write(
        tmp_path,
        "bookings.json",
        '{"bookings": [{"booking_id": "J-1", "customer_name": "이영희", "phone": "010-9999-8888",'
        ' "service": "펌", "start_at": "2026-12-12 15:00", "status": "완료"}]}',
    )
    result = load_bookings(path)
    assert result.ok
    assert result.bookings[0].status == "completed"


def test_unknown_status_is_reported(tmp_path):
    path = write(
        tmp_path,
        "bookings.csv",
        "예약번호,고객명,연락처,서비스,시작시각,상태\n"
        "A-1,홍길동,010-1111-2222,커트,2026-12-11 10:00,보류\n",
    )
    result = load_bookings(path)
    assert not result.bookings
    assert "status" in result.errors[0].message


def test_unsupported_extension(tmp_path):
    path = write(tmp_path, "bookings.txt", "hello")
    with pytest.raises(SchemaError):
        load_bookings(path)


def test_missing_file(tmp_path):
    with pytest.raises(SchemaError):
        load_bookings(tmp_path / "nope.csv")


def test_masked_phone():
    from conftest import make_booking

    booking = make_booking(phone="010-1234-5678")
    assert booking.masked_phone == "010-12**-5678"
