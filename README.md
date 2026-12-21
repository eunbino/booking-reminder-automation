# booking-reminder-automation

[Korean](README.ko.md)

A Python toolkit for small appointment businesses (salons, clinics,
restaurants) that want fewer no-shows. It reads a booking list (CSV/JSON),
works out which confirmation, day-before, same-day, no-show follow-up and
review-request messages go to whom and when, and queues them in an outbox.
Sending itself is left to your SMS gateway.

![Booking reminder console demo](docs/preview.jpg)

Static dashboard: <https://eunbino.github.io/booking-reminder-automation/>

> Demo data: the shop (살롱 봄), customers and phone numbers are fictional and
> no real message is sent. The dashboard only renders exported demo JSON.

## Try it

```bash
git clone https://github.com/eunbino/booking-reminder-automation.git
cd booking-reminder-automation

# 1) "Messages to send now (2026-12-10 20:06)" preview — nothing is sent
python3 -m booking_reminder plan --now "2026-12-10 20:06"

# 2) Summary report
python3 -m booking_reminder report --now "2026-12-10 20:06"

# 3) Export dashboard data and open the page
python3 -m booking_reminder export-dashboard --now "2026-12-10 20:06" \
  --window-start "2026-12-09 00:00" --window-days 10
python3 -m http.server 8000        # → http://localhost:8000/docs/
```

After `pip install .` the `booking-reminder` command works the same way.

`plan` output (Korean CLI text):

```
살롱 봄 · 2026-12-10 20:06 기준
예약 31건 / 예정 메시지 45건 중 지금 발송 대상 5건

  발송 시각    종류           고객    연락처         서비스       위험
  -----------  -------------  ------  -------------  -----------  ----
  12-10 17:00  당일 리마인드  오세훈  010-90**-3456  펌           0
  12-10 18:00  전날 리마인드  강예린  010-34**-8765  커트+클리닉  0
  ...
```

## Message types

| Message | When it goes out | Purpose |
| --- | --- | --- |
| Booking confirmation | 12 h after an unconfirmed booking arrives | Turn an online/phone request into a confirmed booking |
| Day-before reminder | 18:00 the day before | Encourage a day-before cancellation so the slot can be refilled |
| Same-day reminder | 2 h before the appointment | Prevent late/forgotten no-shows |
| No-show follow-up | 3 h after the appointment time | Invite a rebooking without cutting ties |
| Review request | 11:00 the next day | Collect a review, encourage a return visit |

Times outside sending hours (default 09:00–20:00) are pushed forward to the
next allowed time — a no-show message computed at 20:00 moves to 09:00 the
next day.

## Duplicate protection and safety rails

| Mechanism | Behaviour |
| --- | --- |
| Idempotency key | `booking_id:message_type` is recorded in `state/sent_log.jsonl`; re-runs skip messages already sent |
| Dry run by default | `run` only previews; pass `--commit` to write to outbox and log |
| Grace window (6 h) | Messages missed while the server was down are caught up within 6 h; older ones are dropped |
| Quiet hours | Outside 09–20 the send time moves to the next allowed slot; past the appointment it is not sent at all |
| Atomic writes | Sent log via temp file + `os.replace`; outbox via `flush` + `fsync` |
| Privacy | Phone numbers are masked (`010-12**-5678`) in screens, reports and CLI; full numbers stay only in the outbox |

## No-show risk score

The score is a helper for deciding who to call. Every added item is shown in
the output.

| Rule | Points |
| --- | --- |
| Prior no-show 1 / 2+ | +25 / up to +50 |
| First visit | +10 |
| Unconfirmed booking | +15 |
| Party of 4+ | +10 |
| 14+ / 7+ / 3+ days until appointment | +15 / +10 / +5 |
| Unconfirmed online channel (Naver/Kakao/Instagram) | +5 |

`50+ = high`, `25+ = medium`. Rules live in one file (`booking_reminder/risk.py`)
so the numbers can be tuned per shop.

## Booking data format

CSV (preferred) or JSON. Korean and English headers accepted; dates such as
`2026-12-11 18:30`, `2026-12-11T18:30`, `2026.12.11 18:30` are parsed.

```csv
예약번호,고객명,연락처,서비스,시작시각,인원,상태,메모,유입경로,과거노쇼,방문이력,접수일시
B-1012,강예린,010-3456-8765,커트+클리닉,2026-12-11 10:00,1,확정,손상 모발,phone,0,4,2026-12-09 10:30
```

| Column | Required | Notes |
| --- | --- | --- |
| `예약번호` / `booking_id` | yes | Unique id, used in the idempotency key |
| `고객명` / `customer_name` | yes | Goes into the message as `○○님` |
| `연락처` / `phone` | yes | At least 8 digits |
| `서비스` / `service` | yes | Service/menu name |
| `시작시각` / `start_at` | yes | Appointment time |
| `인원` / `party` | | Default 1 |
| `상태` / `status` | | 미확정·확정·완료·취소·노쇼 (default 확정) |
| `메모` / `notes` | | Internal note, never sent |
| `유입경로` / `source` | | naver, kakao, instagram, phone, walkin… |
| `과거노쇼` / `prior_no_shows` | | Risk score input |
| `방문이력` / `prior_visits` | | 0 = first visit |
| `접수일시` / `created_at` | | Used to time confirmation prompts |

Broken rows are skipped with line number and reason. A file missing a
required column is rejected outright. The same booking id twice still plans a
message only once.

## CLI

| Command | Purpose |
| --- | --- |
| `plan` | Preview messages due now (`--json`, `--body`) |
| `run` | With `--commit`, write outbox and sent log |
| `report` | Markdown report (`--out report.md`) |
| `export-dashboard` | JSON for the static dashboard (`--window-start`, `--window-days`) |

Common options: `--data`, `--now`, `--state`, `--place`, `--review-url`,
`--quiet-hours 9-20`, `--day-before-hour 18`.

### Hooking up real delivery

The project stops at the queue; your gateway (Aligo, Naver Cloud SENS,
Twilio or anything else) reads it.

```bash
# every hour on the hour: queue due messages
0 * * * * cd /srv/booking && /usr/bin/python3 -m booking_reminder run --data /srv/booking/data/bookings.csv --commit
```

```python
# delivery worker sketch (swap the adapter)
import json
from pathlib import Path

for line in Path("outbox/messages.jsonl").read_text(encoding="utf-8").splitlines():
    message = json.loads(line)
    send_sms(to=message["to"], text=message["body"])
```

## Code layout

```
booking-reminder-automation/
├── booking_reminder/
│   ├── models.py      # Booking / Message types, status and kind constants
│   ├── loader.py      # CSV/JSON parsing, header aliases, row-level errors
│   ├── templates.py   # Korean message templates, SMS (90 bytes) / LMS (2000 chars)
│   ├── scheduler.py   # send-time calculation (quiet hours, grace window, dedupe)
│   ├── risk.py        # no-show risk rules
│   ├── outbox.py      # outbox JSONL + idempotency log
│   ├── report.py      # Markdown report
│   └── cli.py         # argparse CLI
├── data/sample_bookings.csv   # 31 demo bookings (2026-12-08 ~ 12-18)
├── docs/                      # static dashboard (GitHub Pages)
└── tests/                     # 62 pytest tests
```

## Tests

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m pytest     # 62 passed
```

Covered: date formats, Korean headers, broken rows, message templates and
SMS/LMS length limits, day-before/same-day/no-show/review send times and quiet
hours, the 6-hour grace window, deduplication and idempotency, risk rules,
CLI exit codes (0 ok / 2 missing file) and real outbox file creation.

GitHub Actions (`.github/workflows/ci.yml`) runs the same tests on Python
3.10–3.13.

## Out of scope

- Payments, deposits and cancellation-policy automation are not included.
- Sending messages and handling replies needs a gateway integration (see above).
- Storage is CSV/JSON; beyond a few thousand bookings, move to SQLite/PostgreSQL.
- Times are naive local datetimes. Korea has no DST so that is safe; overseas
  branches would want `zoneinfo`.

MIT License · [Issues](https://github.com/eunbino/booking-reminder-automation/issues) · Contact: bidscope.kr@gmail.com
