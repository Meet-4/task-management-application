"""Validated task statistics response schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import TaskPriority

ACTIVITY_WINDOW_DAYS = 7


class TaskActivityDay(BaseModel):
    """Completed-task count for one UTC day."""

    model_config = ConfigDict(extra="forbid")

    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    completed: int = Field(ge=0)


class TaskStatsResponse(BaseModel):
    """Aggregated completion, streak, and backlog statistics."""

    model_config = ConfigDict(extra="forbid")

    completion_rate_30d: float = Field(ge=0.0, le=100.0)
    current_streak: int = Field(ge=0)
    activity_7d: list[TaskActivityDay] = Field(
        min_length=ACTIVITY_WINDOW_DAYS,
        max_length=ACTIVITY_WINDOW_DAYS,
    )
    overdue_count: int = Field(ge=0)
    open_by_priority: dict[TaskPriority, int]

    @field_validator("open_by_priority")
    @classmethod
    def validate_non_negative_counts(
        cls, value: dict[TaskPriority, int]
    ) -> dict[TaskPriority, int]:
        if any(count < 0 for count in value.values()):
            raise ValueError("open task counts must be non-negative")
        return value
