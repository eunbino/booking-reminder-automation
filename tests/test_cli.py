from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE = REPO_ROOT / "data" / "sample_bookings.csv"


def run_cli(*args, cwd=REPO_ROOT):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT)
    return subprocess.run(
        [sys.executable, "-m", "booking_reminder", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_plan_json_output(tmp_path):
    result = run_cli(
        "plan",
        "--now", "2026-12-10 20:06",
        "--state", str(tmp_path / "state.jsonl"),
        "--json",
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["now"] == "2026-12-10T20:06"
    assert payload["bookings"] == 31
    assert payload["errors"] == 0
    kinds = {item["kind"] for item in payload["due"]}
    assert "day_before" in kinds
    # Phone numbers leave the CLI masked.
    assert all("**" in item["to"] for item in payload["due"])


def test_plan_text_output_lists_next_message(tmp_path):
    result = run_cli(
        "plan",
        "--now", "2026-12-10 08:00",
        "--state", str(tmp_path / "state.jsonl"),
    )
    assert result.returncode == 0, result.stderr
    assert "살롱 봄" in result.stdout
    assert "다음 발송" in result.stdout


def test_run_commit_writes_outbox_then_nothing_left(tmp_path):
    outbox = tmp_path / "messages.jsonl"
    state = tmp_path / "state.jsonl"
    args = ("run", "--now", "2026-12-10 18:30", "--outbox", str(outbox), "--state", str(state))

    first = run_cli(*args, "--commit")
    assert first.returncode == 0, first.stderr
    lines = outbox.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 5  # 3 day-before reminders + 2 same-day reminders due by 18:30
    assert state.exists()

    second = run_cli(*args, "--commit")
    assert second.returncode == 0, second.stderr
    assert "발송할 메시지가 없습니다" in second.stdout
    assert len(outbox.read_text(encoding="utf-8").strip().splitlines()) == len(lines)


def test_run_dry_run_writes_nothing(tmp_path):
    outbox = tmp_path / "messages.jsonl"
    result = run_cli("run", "--now", "2026-12-10 18:30", "--outbox", str(outbox),
                     "--state", str(tmp_path / "state.jsonl"))
    assert result.returncode == 0
    assert "DRY-RUN" in result.stdout
    assert not outbox.exists()


def test_report_prints_markdown(tmp_path):
    result = run_cli("report", "--now", "2026-12-10 20:06", "--state", str(tmp_path / "state.jsonl"))
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("# 살롱 봄 예약·리마인드 리포트")
    assert "## 노쇼 위험 상위" in result.stdout


def test_export_dashboard(tmp_path):
    out = tmp_path / "plan.json"
    result = run_cli(
        "export-dashboard",
        "--now", "2026-12-10 20:06",
        "--window-start", "2026-12-09 00:00",
        "--window-days", "10",
        "--out", str(out),
        "--state", str(tmp_path / "state.jsonl"),
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["summary"]["bookings"] == 31
    assert payload["window"]["start"] == "2026-12-09T00:00"
    assert payload["messages"][0]["kind_label"]
    assert payload["messages"][0]["sms_type"] in ("SMS", "LMS")


def test_missing_file_exits_with_code_2(tmp_path):
    result = run_cli("plan", "--data", str(tmp_path / "missing.csv"), "--state", str(tmp_path / "s.jsonl"))
    assert result.returncode == 2
    assert "not found" in result.stderr


def test_broken_csv_reports_warning_and_continues(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text(
        "예약번호,고객명,연락처,서비스,시작시각\n"
        "A-1,홍길동,010-1111-2222,커트,2026-12-11 10:00\n"
        "A-2,김철수,010-3333-4444,펌,내일\n",
        encoding="utf-8",
    )
    result = run_cli("plan", "--data", str(bad), "--now", "2026-12-10 18:00",
                     "--state", str(tmp_path / "state.jsonl"), "--json")
    assert result.returncode == 0
    assert "warning" in result.stderr
    payload = json.loads(result.stdout)
    assert payload["bookings"] == 1
    assert payload["errors"] == 1
