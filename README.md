# 예약 확인 · 노쇼 리마인드 자동화

미용실·병원·식당 같은 **소상공인 매장의 예약 노쇼를 줄이는 Python 자동화**입니다.
예약 목록(CSV/JSON)을 읽어 **전날 리마인드 · 당일 리마인드 · 노쇼 안내 · 리뷰 요청** 문자를
언제 누구에게 보낼지 계산하고, 문자 발송 큐(outbox)에 쌓아 둡니다.

- **의존성 0개** — Python 3.9+ 표준 라이브러리만 사용합니다. 유료 API 키도, DB도 필요 없습니다.
- **중복 발송 방지** — 시간당 cron으로 계속 돌려도 같은 문자는 한 번만 나갑니다.
- **비개발자용 화면** — 계산 결과를 브라우저에서 시간을 움직이며 확인하는 정적 대시보드 포함.

> **포트폴리오 데모입니다.** 매장(살롱 봄)·고객·연락처는 모두 가상 데이터이며, 실제 문자는
> 발송하지 않습니다. 아래 대시보드는 데모 JSON을 읽어 화면만 보여 줍니다.

---

## 미리보기

![예약 리마인드 콘솔 데모](docs/preview.jpg)

**대시보드:** https://eunbino.github.io/booking-reminder-automation/  ·  **저장소:** https://github.com/eunbino/booking-reminder-automation

---

## 30초 만에 실행

```bash
git clone https://github.com/eunbino/booking-reminder-automation.git
cd booking-reminder-automation

# 1) "지금(2026-12-10 20:06) 보낼 문자" 미리보기 — 실제 발송 없음
python3 -m booking_reminder plan --now "2026-12-10 20:06"

# 2) 요약 리포트
python3 -m booking_reminder report --now "2026-12-10 20:06"

# 3) 대시보드용 데이터 생성 후 화면 열기
python3 -m booking_reminder export-dashboard --now "2026-12-10 20:06" \
  --window-start "2026-12-09 00:00" --window-days 10
python3 -m http.server 8000        # → http://localhost:8000/docs/
```

`plan` 실행 결과 예시:

```
살롱 봄 · 2026-12-10 20:06 기준
예약 31건 / 예정 메시지 45건 중 지금 발송 대상 5건

  발송 시각    종류           고객    연락처         서비스       위험
  -----------  -------------  ------  -------------  -----------  ----
  12-10 17:00  당일 리마인드  오세훈  010-90**-3456  펌           0
  12-10 18:00  전날 리마인드  강예린  010-34**-8765  커트+클리닉  0
  12-10 18:00  전날 리마인드  임하람  010-45**-7654  펌           15
  12-10 18:00  전날 리마인드  신유진  010-67**-5432  업스타일     0
  12-10 18:30  당일 리마인드  배수지  010-01**-4567  커트         0
```

---

## 무엇을 자동화하나

| 메시지 | 언제 나가나 | 목적 |
| --- | --- | --- |
| 예약 확정 안내 | 미확정 예약 접수 **12시간 후** | 온라인·전화 예약을 확정으로 바꿔 노쇼 위험을 낮춤 |
| 전날 리마인드 | 방문 **전날 18:00** | 하루 전 취소를 유도해 빈 시간을 다시 채움 |
| 당일 리마인드 | 방문 **2시간 전** | 늦음·착각으로 인한 노쇼 방지 |
| 노쇼 안내 | 예약 시각 **3시간 후** | 관계를 끊지 않고 재예약을 유도 |
| 리뷰 요청 | 방문 **다음 날 11:00** | 리뷰 수집, 재방문 유도 |

**발송 가능 시간(기본 09:00–20:00)** 을 벗어나는 시각은 다음 가능한 시각으로 밀어서 보냅니다.
예를 들어 20:00에 계산된 노쇼 안내는 다음 날 09:00으로 이동합니다.

## 안전장치 (cron으로 매시간 돌려도 사고가 나지 않게)

| 장치 | 동작 |
| --- | --- |
| **멱등성 키** | `예약번호:메시지종류` 를 발송 로그(`state/sent_log.jsonl`)에 남겨, 재실행 시 이미 보낸 문자는 계획에서 제외 |
| **DRY-RUN 기본값** | `run`은 기본이 미리보기이고, `--commit` 을 붙여야 outbox·로그에 기록 |
| **유예 시간(6시간)** | 서버가 꺼져 있다 켜져도 6시간 안에 놓친 문자는 따라잡고, 그보다 오래된 문자는 버림(뒤늦은 문자 방지) |
| **조용한 시간** | 09–20시 밖으로 계산되면 다음 영업 시간대로 이동, 예약 시각을 넘기면 아예 발송하지 않음 |
| **원자적 쓰기** | 발송 로그는 임시 파일 + `os.replace`, outbox는 `flush`+`fsync` |
| **개인정보** | 화면·리포트·CLI 출력은 연락처를 `010-12**-5678`로 마스킹. 원본 번호는 outbox에만 |

## 노쇼 위험도 (규칙 기반, 설명 가능)

점수는 “누구에게 확인 전화를 걸까”를 정하기 위한 참고 지표입니다. 모든 가산 항목이 화면에 표시됩니다.

| 규칙 | 점수 |
| --- | --- |
| 과거 노쇼 1회 / 2회 이상 | +25 / 최대 +50 |
| 첫 방문 | +10 |
| 미확정 예약 | +15 |
| 4인 이상 단체 | +10 |
| 예약일까지 14일 이상 / 7일 이상 / 3일 이상 | +15 / +10 / +5 |
| 온라인 채널(네이버·카카오·인스타) 미확정 | +5 |

`50점 이상 = 높음`, `25점 이상 = 보통`. 규칙은 `booking_reminder/risk.py` 한 파일에 있어
매장 사정에 맞게 숫자만 바꿀 수 있습니다.

## 예약 데이터 형식

CSV(권장) 또는 JSON. **한글·영문 헤더를 모두 인정**하고, 날짜는 `2026-12-11 18:30`,
`2026-12-11T18:30`, `2026.12.11 18:30` 등을 읽습니다.

```csv
예약번호,고객명,연락처,서비스,시작시각,인원,상태,메모,유입경로,과거노쇼,방문이력,접수일시
B-1012,강예린,010-3456-8765,커트+클리닉,2026-12-11 10:00,1,확정,손상 모발,phone,0,4,2026-12-09 10:30
```

| 컬럼 | 필수 | 설명 |
| --- | --- | --- |
| `예약번호` / `booking_id` | ✔ | 고유 ID (멱등성 키에 사용) |
| `고객명` / `customer_name` | ✔ | 문자에 `○○님`으로 들어감 |
| `연락처` / `phone` | ✔ | 숫자 8자리 이상 |
| `서비스` / `service` | ✔ | 시술·메뉴 이름 |
| `시작시각` / `start_at` | ✔ | 예약 일시 |
| `인원` / `party` | | 기본 1 |
| `상태` / `status` | | 미확정·확정·완료·취소·노쇼 (기본: 확정) |
| `메모` / `notes` | | 내부 참고용 (문자에 포함되지 않음) |
| `유입경로` / `source` | | naver·kakao·instagram·phone·walkin 등 |
| `과거노쇼` / `prior_no_shows` | | 위험도 계산 |
| `방문이력` / `prior_visits` | | 0이면 첫 방문 |
| `접수일시` / `created_at` | | 미확정 예약의 확정 안내 시각 계산 |

깨진 행은 **줄 번호와 이유를 알려 주고 건너뜁니다.** 필수 컬럼이 없으면 파일 전체를 거부합니다.
같은 예약번호가 두 번 나오면 같은 메시지는 한 번만 계획됩니다.

## CLI

| 명령 | 설명 |
| --- | --- |
| `plan` | 지금 발송 대상 미리보기 (`--json`, `--body`) |
| `run` | `--commit` 시 outbox·발송 로그에 기록 |
| `report` | Markdown 리포트 (`--out report.md`) |
| `export-dashboard` | 정적 대시보드용 JSON 생성 (`--window-start`, `--window-days`) |

공통 옵션: `--data`, `--now`, `--state`, `--place`, `--review-url`, `--quiet-hours 9-20`,
`--day-before-hour 18`.

### 실제 문자 발송에 연결하기

이 프로젝트는 **발송 자체는 하지 않고**, 문자 게이트웨이가 읽을 큐만 만듭니다.
(알리고·네이버 클라우드 SENS·Twilio 등 어떤 문자 서비스든 같은 구조로 붙일 수 있습니다.)

```bash
# 매시간 정각에 실행: 지금 보낼 문자를 큐에 적재
0 * * * * cd /srv/booking && /usr/bin/python3 -m booking_reminder run --data /srv/booking/data/bookings.csv --commit
```

```python
# 발송 워커 예시 (게이트웨이 어댑터만 바꾸면 됨)
import json
from pathlib import Path

for line in Path("outbox/messages.jsonl").read_text(encoding="utf-8").splitlines():
    message = json.loads(line)
    send_sms(to=message["to"], text=message["body"])   # ← 사용하는 문자 서비스의 함수
```

## 프로젝트 구조

```
booking-reminder-automation/
├── booking_reminder/
│   ├── models.py      # Booking / Message 데이터 타입, 상태·종류 정의
│   ├── loader.py      # CSV·JSON 파싱, 헤더 별칭, 행 단위 오류 수집
│   ├── templates.py   # 한글 문자 템플릿, SMS(90byte)/LMS(2000자) 판정
│   ├── scheduler.py   # 발송 시각 계산(조용한 시간·유예·중복 제거)
│   ├── risk.py        # 노쇼 위험도 규칙
│   ├── outbox.py      # outbox JSONL 적재 + 멱등성 로그
│   ├── report.py      # Markdown 리포트
│   └── cli.py         # argparse CLI
├── data/sample_bookings.csv   # 31건 데모 예약 (2026-12-08 ~ 12-18)
├── docs/                      # 정적 대시보드 (GitHub Pages)
├── tests/                     # pytest 62개
└── pyproject.toml
```

## 테스트

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m pytest
```

```
62 passed in 0.79s
```

테스트가 확인하는 것: 날짜 형식·한글 헤더·깨진 행 처리, 문자 템플릿과 SMS/LMS 경계값,
전날/당일/노쇼/리뷰 발송 시각과 조용한 시간 이동, 6시간 유예 창, 중복 제거와 멱등성,
위험도 규칙, CLI 종료 코드(정상 0 / 파일 없음 2)와 실제 outbox 파일 생성까지.

## 한계와 다음 단계

- 결제·예약금, 취소 정책 자동화는 포함하지 않습니다.
- 문자 발송·수신 회신 처리는 게이트웨이 연동이 필요합니다(위 예시 참고).
- 데이터는 파일(CSV/JSON) 기반입니다. 예약 수가 많아지면 SQLite/PostgreSQL로 바꾸는 것이 좋습니다.
- 시각은 **매장 현지 시각(naive datetime)** 으로 다룹니다. 한국은 서머타임이 없어 안전하지만,
  해외 지점이 생기면 `zoneinfo`로 확장해야 합니다.

## 라이선스

MIT © 서은빈 (eunbino)

---

### English summary

A dependency-free Python toolkit that turns a booking list (CSV/JSON) into a schedule of
customer text messages: confirmation prompts for unconfirmed bookings, day-before and
same-day reminders, no-show follow-ups and review requests. It respects quiet hours,
deduplicates through an idempotency log, supports dry runs, and scores no-show risk with
transparent rules. A static dashboard reads the exported JSON to replay the schedule hour by
hour. 62 pytest tests cover parsing, timing, messaging limits, idempotency and the CLI.
Data, customers and business are fictional portfolio demo content.
