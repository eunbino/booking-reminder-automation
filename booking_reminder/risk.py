"""No-show risk scoring.

The score is a transparent heuristic, not a trained model: every point comes from
a rule a shop owner can read and adjust. It is meant to decide *who gets a manual
confirmation call*, not to punish customers.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import Booking

HIGH_THRESHOLD = 50
MEDIUM_THRESHOLD = 25

BAND_LABELS = {"high": "높음", "medium": "보통", "low": "낮음"}


@dataclass(frozen=True)
class RiskAssessment:
    score: int
    band: str
    reasons: tuple[str, ...]

    @property
    def label(self) -> str:
        return BAND_LABELS[self.band]


def _band(score: int) -> str:
    if score >= HIGH_THRESHOLD:
        return "high"
    if score >= MEDIUM_THRESHOLD:
        return "medium"
    return "low"


def assess(booking: Booking, *, now=None) -> RiskAssessment:
    """Score a booking from 0 to 100 with human-readable reasons."""
    score = 0
    reasons: list[str] = []

    if booking.prior_no_shows:
        points = min(50, 25 * booking.prior_no_shows)
        score += points
        reasons.append(f"과거 노쇼 {booking.prior_no_shows}회 (+{points})")

    if booking.is_first_visit:
        score += 10
        reasons.append("첫 방문 (+10)")

    if booking.status == "pending":
        score += 15
        reasons.append("예약 미확정 (+15)")

    if booking.party >= 4:
        score += 10
        reasons.append(f"{booking.party}인 단체 (+10)")

    if now is not None:
        lead_days = (booking.start_at.date() - now.date()).days
    else:
        lead = booking.start_at - (booking.created_at or booking.start_at)
        lead_days = lead.days
    if lead_days >= 14:
        score += 15
        reasons.append(f"예약일까지 {lead_days}일 (+15)")
    elif lead_days >= 7:
        score += 10
        reasons.append(f"예약일까지 {lead_days}일 (+10)")
    elif lead_days >= 3:
        score += 5
        reasons.append(f"예약일까지 {lead_days}일 (+5)")

    if booking.source in ("naver", "kakao", "instagram") and booking.status == "pending":
        score += 5
        reasons.append("온라인 채널 미확정 (+5)")

    score = max(0, min(100, score))
    if not reasons:
        reasons.append("특이 이력 없음")
    return RiskAssessment(score=score, band=_band(score), reasons=tuple(reasons))
