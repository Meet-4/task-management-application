"""Unit tests for the pure statistics math."""

from datetime import date, timedelta
from typing import cast

import pytest

from app.models import TaskPriority
from app.schemas.stats import TaskStatsResponse
from app.services.stats import (
    activity_by_day,
    completion_rate,
    current_streak,
    open_by_priority_counts,
)

TODAY = date(2027, 3, 24)


def test_completion_rate_returns_zero_without_created_tasks() -> None:
    assert completion_rate(0, 0) == 0.0
    assert completion_rate(0, 5) == 0.0


def test_completion_rate_divides_completed_by_created() -> None:
    assert completion_rate(4, 2) == 50.0
    assert completion_rate(3, 1) == 33.3
    assert completion_rate(10, 0) == 0.0


def test_completion_rate_is_capped_when_completions_exceed_creations() -> None:
    assert completion_rate(2, 9) == 100.0


def test_current_streak_is_zero_without_completions() -> None:
    assert current_streak(set(), today=TODAY) == 0


def test_current_streak_counts_a_chain_ending_today() -> None:
    days = {TODAY, TODAY - timedelta(days=1), TODAY - timedelta(days=2)}
    assert current_streak(days, today=TODAY) == 3


def test_current_streak_accepts_a_chain_ending_yesterday() -> None:
    days = {TODAY - timedelta(days=1), TODAY - timedelta(days=2)}
    assert current_streak(days, today=TODAY) == 2


def test_current_streak_breaks_when_today_and_yesterday_are_empty() -> None:
    days = {TODAY - timedelta(days=2), TODAY - timedelta(days=3)}
    assert current_streak(days, today=TODAY) == 0


def test_current_streak_ignores_gaps_inside_the_chain() -> None:
    days = {TODAY, TODAY - timedelta(days=1), TODAY - timedelta(days=3)}
    assert current_streak(days, today=TODAY) == 2


def test_activity_by_day_returns_seven_zero_filled_days_oldest_first() -> None:
    result = activity_by_day({}, today=TODAY)

    assert [day for day, _ in result] == [
        TODAY - timedelta(days=offset) for offset in range(6, -1, -1)
    ]
    assert all(count == 0 for _, count in result)


def test_activity_by_day_counts_completions_per_labelled_day() -> None:
    result = activity_by_day({TODAY: 3, TODAY - timedelta(days=4): 2}, today=TODAY)

    assert result[6] == (TODAY, 3)
    assert result[2] == (TODAY - timedelta(days=4), 2)
    assert result[0] == (TODAY - timedelta(days=6), 0)
    assert [count for _, count in result] == [0, 0, 2, 0, 0, 0, 3]


def test_activity_by_day_rejects_empty_windows() -> None:
    with pytest.raises(ValueError, match="at least one day"):
        activity_by_day({}, today=TODAY, days=0)


def test_open_by_priority_counts_fill_every_priority_with_zero() -> None:
    assert open_by_priority_counts({}) == {
        TaskPriority.LOW: 0,
        TaskPriority.MEDIUM: 0,
        TaskPriority.HIGH: 0,
    }
    assert open_by_priority_counts({TaskPriority.HIGH: 4}) == {
        TaskPriority.LOW: 0,
        TaskPriority.MEDIUM: 0,
        TaskPriority.HIGH: 4,
    }


def test_stats_response_schema_requires_seven_labelled_activity_days() -> None:
    base = {
        "completion_rate_30d": 50.0,
        "current_streak": 2,
        "activity_7d": [
            {"day": (TODAY - timedelta(days=6)).isoformat(), "completed": 0},
            {"day": (TODAY - timedelta(days=5)).isoformat(), "completed": 1},
            {"day": (TODAY - timedelta(days=4)).isoformat(), "completed": 2},
            {"day": (TODAY - timedelta(days=3)).isoformat(), "completed": 0},
            {"day": (TODAY - timedelta(days=2)).isoformat(), "completed": 4},
            {"day": (TODAY - timedelta(days=1)).isoformat(), "completed": 1},
            {"day": TODAY.isoformat(), "completed": 3},
        ],
        "overdue_count": 1,
        "open_by_priority": {"low": 1, "medium": 2, "high": 3},
    }

    response = TaskStatsResponse.model_validate(base)
    assert response.activity_7d[-1].completed == 3
    assert response.open_by_priority[TaskPriority.HIGH] == 3

    with pytest.raises(ValueError):
        activity = cast(list[dict[str, object]], base["activity_7d"])
        TaskStatsResponse.model_validate({**base, "activity_7d": activity[:6]})
