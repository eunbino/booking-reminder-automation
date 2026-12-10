from __future__ import annotations

from datetime import datetime

from conftest import make_booking

from booking_reminder import risk


def test_clean_booking_scores_low():
    assessment = risk.assess(make_booking(prior_visits=6))
    assert assessment.band == "low"
    assert assessment.score < risk.MEDIUM_THRESHOLD
    assert assessment.reasons == ("특이 이력 없음",)


def test_first_visit_adds_points():
    assessment = risk.assess(make_booking(prior_visits=0))
    assert assessment.score == 10
    assert any("첫 방문" in reason for reason in assessment.reasons)


def test_prior_no_shows_dominate_and_are_capped():
    one = risk.assess(make_booking(prior_no_shows=1))
    three = risk.assess(make_booking(prior_no_shows=3))
    assert one.score == 25
    assert three.band == "high"
    assert any("과거 노쇼 3회 (+50)" in reason for reason in three.reasons)


def test_pending_status_and_long_lead_time_raise_band():
    booking = make_booking(status="pending", prior_visits=2, prior_no_shows=1)
    assessment = risk.assess(booking, now=datetime(2026, 11, 1, 9, 0))
    assert assessment.band == "high"
    assert any("미확정" in reason for reason in assessment.reasons)
    assert any("예약일까지" in reason for reason in assessment.reasons)


def test_party_size_rule():
    small = risk.assess(make_booking(party=2, prior_visits=2))
    large = risk.assess(make_booking(party=5, prior_visits=2))
    assert large.score - small.score == 10
    assert any("5인" in reason for reason in large.reasons)


def test_score_never_exceeds_bounds():
    booking = make_booking(prior_no_shows=9, party=10, status="pending", prior_visits=0)
    assessment = risk.assess(booking, now=datetime(2026, 1, 1))
    assert 0 <= assessment.score <= 100
    assert assessment.band == "high"


def test_labels_are_korean():
    assert risk.assess(make_booking(prior_no_shows=3)).label == "높음"
    assert risk.BAND_LABELS == {"high": "높음", "medium": "보통", "low": "낮음"}
