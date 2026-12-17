"""TASK-14-05: decision times from before and after the review card redesign are never averaged together."""

import pytest

from app import config, evaluate

AT = "2026-12-17T05:00:00+00:00"


def _d(ts, ms, mode="card", agrees=True):
    return {"mode": mode, "elapsed_ms": ms, "agrees_with_ai": agrees, **({} if ts is None else {"ts": ts})}


@pytest.fixture
def decisions(monkeypatch):
    rows = []
    monkeypatch.setattr(evaluate, "read_decisions", lambda: rows)
    monkeypatch.setattr(config, "CARD_REDESIGN_AT", AT)
    return rows


def test_before_and_after_are_separate_groups(decisions):
    decisions += [_d("2026-12-17T04:59:59+00:00", 10_000), _d(AT, 2_000, agrees=False), _d("2026-12-18T00:00:00+00:00", 4_000),
                  _d("2026-12-17T05:30:00+02:00", 20_000),          # 03:30 UTC: before
                  _d("2026-12-01T00:00:00+00:00", 7_000, mode="text")]
    t = evaluate.reviewer_timing()
    assert t["card"] == {"decisions": 2, "mean_s": 3, "median_s": 3, "agreed_with_ai": 1}
    assert t["card_before"] == {"decisions": 2, "mean_s": 15, "median_s": 15, "agreed_with_ai": 2}
    assert t["text"]["decisions"] == 1                              # the text view did not change


def test_unknown_time_counts_as_before(decisions):
    decisions += [_d(None, 1_000), _d("not a date", 3_000), _d("2026-12-16T10:00:00", 5_000)]
    t = evaluate.reviewer_timing()
    assert t["card_before"]["decisions"] == 3 and t["card"]["decisions"] == 0
    assert t["card"]["mean_s"] is None and t["card"]["median_s"] is None      # blank, not zero


def test_no_split_until_the_redesign_is_released(decisions, monkeypatch):
    monkeypatch.setattr(config, "CARD_REDESIGN_AT", None)
    decisions += [_d("2026-01-01T00:00:00+00:00", 2_000), _d(None, 4_000)]
    t = evaluate.reviewer_timing()
    assert t["card"]["decisions"] == 2 and t["card_before"]["decisions"] == 0


def test_the_released_value_is_a_time_with_offset():
    from datetime import datetime
    at = config.CARD_REDESIGN_AT
    assert at is None or datetime.fromisoformat(at).tzinfo is not None
