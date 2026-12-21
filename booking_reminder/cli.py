"""Command line interface: ``python -m booking_reminder <command>``.

Commands
--------
plan              show messages that are due right now (dry run)
run               same, and with ``--commit`` write them to the outbox
report            print a Markdown summary of bookings and the plan
export-dashboard  write the JSON the static dashboard reads
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Sequence

from . import loader as loader_mod
from . import report as report_mod
from .config import ReminderConfig
from .models import KIND_LABELS, Booking, Message
from .outbox import SentLog, deliver
from .scheduler import Planner, summarise
from .templates import message_type

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = REPO_ROOT / "data" / "sample_bookings.csv"
DEFAULT_STATE = REPO_ROOT / "state" / "sent_log.jsonl"
DEFAULT_OUTBOX = REPO_ROOT / "outbox" / "messages.jsonl"


# ---------------------------------------------------------------- helpers
def parse_now(value: str) -> datetime:
    if value.strip().lower() in ("now", ""):
        return datetime.now().replace(second=0, microsecond=0)
    return loader_mod.parse_datetime(value, "--now")


def parse_quiet_hours(value: str) -> tuple[int, int]:
    try:
        start, end = (int(part) for part in value.split("-", 1))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--quiet-hours must look like '9-20'.") from exc
    return start, end


def build_config(args: argparse.Namespace) -> ReminderConfig:
    return ReminderConfig(
        place_name=getattr(args, "place", "살롱 봄"),
        review_url=getattr(args, "review_url", ReminderConfig.review_url),
        quiet_hours=getattr(args, "quiet_hours", ReminderConfig.quiet_hours),
        day_before_hour=getattr(args, "day_before_hour", ReminderConfig.day_before_hour),
    )


def _display_width(text: str) -> int:
    return sum(2 if ord(ch) >= 0x1100 else 1 for ch in text)


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _display_width(text))


def print_table(messages: Sequence[Message], show_body: bool = False) -> None:
    if not messages:
        print("  (없음)")
        return
    headers = ("발송 시각", "종류", "고객", "연락처", "서비스", "위험")
    rows = [
        (
            m.due_at.strftime("%m-%d %H:%M"),
            m.label,
            m.customer_name,
            _mask(m.to),
            m.service,
            str(m.risk_score),
        )
        for m in messages
    ]
    widths = [max(_display_width(row[i]) for row in rows + [headers]) for i in range(len(headers))]
    print("  " + "  ".join(_pad(headers[i], widths[i]) for i in range(len(headers))))
    print("  " + "  ".join("-" * widths[i] for i in range(len(headers))))
    for index, row in enumerate(rows):
        print("  " + "  ".join(_pad(row[i], widths[i]) for i in range(len(headers))))
        if show_body:
            for line in messages[index].body.splitlines():
                print(f"    └ {line}")


def _mask(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) < 9:
        return phone
    return f"{digits[:3]}-{digits[3:5]}**-{digits[-4:]}"


def load_or_exit(args: argparse.Namespace) -> loader_mod.LoadResult:
    try:
        result = loader_mod.load_bookings(args.data)
    except loader_mod.SchemaError as exc:
        print(f"[오류] {exc}", file=sys.stderr)
        raise SystemExit(2)
    if result.errors:
        print(f"[warning] skipped {len(result.errors)} row(s).", file=sys.stderr)
        for error in result.errors[:5]:
            print(f"  - {error}", file=sys.stderr)
        if len(result.errors) > 5:
            print(f"  - … 외 {len(result.errors) - 5}건", file=sys.stderr)
    return result


def _json_message(message: Message) -> dict[str, object]:
    return {
        "key": message.key,
        "kind": message.kind,
        "kind_label": message.label,
        "booking_id": message.booking_id,
        "customer_name": message.customer_name,
        "to": _mask(message.to),
        "body": message.body,
        "due_at": message.due_at.isoformat(timespec="minutes"),
        "sms_type": message_type(message.body),
        "risk_score": message.risk_score,
        "risk_reasons": list(message.risk_reasons),
        "service": message.service,
    }


# ---------------------------------------------------------------- commands
def cmd_plan(args: argparse.Namespace) -> int:
    result = load_or_exit(args)
    config = build_config(args)
    planner = Planner(config)
    sent = SentLog(args.state).keys
    plan = planner.build(result.bookings, sent)
    due = planner.due(plan, args.now)

    if args.json:
        payload = {
            "now": args.now.isoformat(timespec="minutes"),
            "place_name": config.place_name,
            "bookings": len(result.bookings),
            "errors": len(result.errors),
            "counts": summarise(plan),
            "due": [_json_message(m) for m in due],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"\n{config.place_name} · {args.now:%Y-%m-%d %H:%M} 기준")
    print(f"예약 {len(result.bookings)}건 / 예정 메시지 {len(plan)}건 중 지금 발송 대상 {len(due)}건\n")
    print_table(due, show_body=args.body)
    if not due and plan:
        print(f"  다음 발송: {plan[0].due_at:%m-%d %H:%M} {plan[0].label} ({plan[0].customer_name})")
    print()
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    result = load_or_exit(args)
    config = build_config(args)
    planner = Planner(config)
    state = SentLog(args.state)
    plan = planner.build(result.bookings, state.keys)
    due = planner.due(plan, args.now)

    print(f"\n{config.place_name} · {args.now:%Y-%m-%d %H:%M} · {'실행' if args.commit else 'DRY-RUN'}")
    print(f"발송 대상 {len(due)}건\n")
    print_table(due, show_body=True)

    if not args.commit:
        print("\n미리보기만 출력했습니다. 실제 발송하려면 --commit 을 붙여 다시 실행하세요.\n")
        return 0
    if not due:
        print("\n발송할 메시지가 없습니다.\n")
        return 0

    count = deliver(due, outbox=args.outbox, state=state, sent_at=args.now)
    print(f"\n{count}건을 {args.outbox} 에 적재하고 발송 로그를 기록했습니다.\n")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    result = load_or_exit(args)
    config = build_config(args)
    planner = Planner(config)
    state = SentLog(args.state)
    plan = planner.build(result.bookings, state.keys)
    markdown = report_mod.render_markdown(result.bookings, plan, args.now, config)

    if args.out:
        Path(args.out).write_text(markdown + "\n", encoding="utf-8")
        print(f"리포트를 {args.out} 에 저장했습니다.")
    else:
        print(markdown)
    return 0


def cmd_export_dashboard(args: argparse.Namespace) -> int:
    result = load_or_exit(args)
    config = build_config(args)
    planner = Planner(config)
    state = SentLog(args.state)
    sent = state.keys

    window_start = args.window_start or datetime.combine(args.now.date(), time(0))
    window_end = window_start + timedelta(days=args.window_days)
    plan = planner.build(result.bookings, sent)
    window_messages = [m for m in plan if window_start <= m.due_at < window_end]

    status_by_id = {b.booking_id: b.status for b in result.bookings}
    kind_counts = summarise(plan)
    payload = {
        "generated_at": args.now.isoformat(timespec="minutes"),
        "place_name": config.place_name,
        "window": {
            "start": window_start.isoformat(timespec="minutes"),
            "end": window_end.isoformat(timespec="minutes"),
        },
        "summary": {
            "bookings": len(result.bookings),
            "messages_in_window": len(window_messages),
            "kind_counts": kind_counts,
            "high_risk": sum(1 for b in result.bookings if b.is_active and _risk_of(b, args.now) >= 50),
            "row_errors": len(result.errors),
        },
        "bookings": [
            {
                **row,
                "phone": _mask(row["phone"]),
                "risk_score": _risk_of(b, args.now),
                "status_label": report_mod.STATUS_LABELS.get(b.status, b.status),
            }
            for b, row in zip(result.bookings, loader_mod.to_rows(result.bookings))
        ],
        "messages": [
            {
                **_json_message(m),
                "status": status_by_id.get(m.booking_id, ""),
            }
            for m in window_messages
        ],
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"대시보드 데이터를 {out} 에 저장했습니다. (메시지 {len(window_messages)}건, 기간 {window_start:%m-%d}~{window_end:%m-%d})")
    return 0


def _risk_of(booking: Booking, now: datetime) -> int:
    from . import risk as risk_mod

    return risk_mod.assess(booking, now=now).score


# ---------------------------------------------------------------- argparse
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default=str(DEFAULT_DATA), help="path to the bookings CSV/JSON file")
    common.add_argument("--now", type=parse_now, default=datetime.now().replace(second=0, microsecond=0),
                        help="reference time (e.g. '2026-12-11 09:00'; default: now)")
    common.add_argument("--state", default=str(DEFAULT_STATE), help="sent-log (JSONL) path")
    common.add_argument("--place", default="살롱 봄", help="shop name (message signature)")
    common.add_argument("--review-url", default=ReminderConfig.review_url, help="review request URL")
    common.add_argument("--quiet-hours", type=parse_quiet_hours, default=ReminderConfig.quiet_hours,
                        help="sending window (default 9-20)")
    common.add_argument("--day-before-hour", type=int, default=ReminderConfig.day_before_hour,
                        help="day-before reminder hour (default 18)")

    parser = argparse.ArgumentParser(prog="booking_reminder", description="Booking reminder and no-show follow-up scheduler for small shops (demo)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_plan = sub.add_parser("plan", parents=[common], help="preview messages due now")
    p_plan.add_argument("--json", action="store_true", help="print JSON")
    p_plan.add_argument("--body", action="store_true", help="also print the message body")
    p_plan.set_defaults(func=cmd_plan)

    p_run = sub.add_parser("run", parents=[common], help="compute due messages and enqueue them in the outbox")
    p_run.add_argument("--commit", action="store_true", help="actually write to the outbox and sent log")
    p_run.add_argument("--outbox", default=str(DEFAULT_OUTBOX), help="outbox (JSONL) path")
    p_run.set_defaults(func=cmd_run)

    p_report = sub.add_parser("report", parents=[common], help="print a Markdown report")
    p_report.add_argument("--out", help="path to save the report")
    p_report.set_defaults(func=cmd_report)

    p_export = sub.add_parser("export-dashboard", parents=[common], help="export JSON for the static dashboard")
    p_export.add_argument("--out", default=str(REPO_ROOT / "docs" / "sample_plan.json"), help="output JSON path")
    p_export.add_argument("--window-start", type=parse_now, help="dashboard window start (default: today 00:00)")
    p_export.add_argument("--window-days", type=int, default=7, help="dashboard window length in days")
    p_export.set_defaults(func=cmd_export_dashboard)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
