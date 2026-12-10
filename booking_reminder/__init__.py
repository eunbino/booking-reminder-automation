"""소상공인 예약 확인·노쇼 리마인드 자동화 (데모).

Python 표준 라이브러리만 사용하는 예약 메시지 스케줄러입니다.
CSV/JSON 예약 목록을 읽어 전날·당일 리마인드, 노쇼 안내, 리뷰 요청을
계산하고 outbox(JSONL)에 적재합니다.
"""

from .config import ReminderConfig
from .models import Booking, Message
from .scheduler import Planner

__version__ = "1.0.0"
__all__ = ["Booking", "Message", "Planner", "ReminderConfig", "__version__"]
