"""Unit tests for recurring-task regeneration logic and schemas."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models import Task, TaskPriority, TaskRecurrence, TaskStatus
from app.schemas.task import TaskCreate, TaskResponse, TaskUpdate, TaskUpdateResponse
from app.services.tasks import build_next_task, next_occurrence, should_regenerate


def _moment(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    ("recurrence", "expected"),
    [
        (TaskRecurrence.DAILY, "2027-01-16T09:30:00+00:00"),
        (TaskRecurrence.WEEKLY, "2027-01-22T09:30:00+00:00"),
        (TaskRecurrence.MONTHLY, "2027-02-15T09:30:00+00:00"),
    ],
)
def test_next_occurrence_shifts_each_supported_cadence(
    recurrence: TaskRecurrence,
    expected: str,
) -> None:
    assert next_occurrence(_moment("2027-01-15T09:30:00"), recurrence).isoformat() == expected


@pytest.mark.parametrize(
    ("anchor", "expected"),
    [
        ("2027-01-31T23:59:00", "2027-02-28T23:59:00+00:00"),
        ("2027-03-31T08:00:00", "2027-04-30T08:00:00+00:00"),
        ("2027-12-31T12:00:00", "2028-01-31T12:00:00+00:00"),
        ("2028-02-29T10:00:00", "2028-03-29T10:00:00+00:00"),
    ],
)
def test_monthly_occurrences_clamp_to_the_next_month_end(anchor: str, expected: str) -> None:
    assert next_occurrence(_moment(anchor), TaskRecurrence.MONTHLY).isoformat() == expected


def test_monthly_chain_from_a_clamped_day_stays_consistent() -> None:
    shifted = next_occurrence(_moment("2027-01-31T09:00:00"), TaskRecurrence.MONTHLY)
    assert shifted.isoformat() == "2027-02-28T09:00:00+00:00"

    again = next_occurrence(shifted, TaskRecurrence.MONTHLY)
    assert again.isoformat() == "2027-03-28T09:00:00+00:00"


def test_next_occurrence_rejects_naive_anchors() -> None:
    with pytest.raises(ValueError, match="timezone"):
        next_occurrence(datetime(2027, 1, 15, 9, 30), TaskRecurrence.DAILY)


def test_build_next_task_shifts_from_the_original_due_date() -> None:
    completed = Task(
        owner_id=uuid4(),
        title="Weekly report",
        description="Summarize progress",
        status=TaskStatus.DONE,
        priority=TaskPriority.HIGH,
        recurrence=TaskRecurrence.WEEKLY,
    )

    successor = build_next_task(
        completed=completed,
        original_due_at=_moment("2027-03-24T17:00:00"),
        completed_at=_moment("2027-04-02T11:00:00"),
    )

    assert successor.owner_id == completed.owner_id
    assert successor.title == "Weekly report"
    assert successor.description == "Summarize progress"
    assert successor.priority is TaskPriority.HIGH
    assert successor.recurrence is TaskRecurrence.WEEKLY
    assert successor.status is TaskStatus.TODO
    assert successor.due_at == _moment("2027-03-31T17:00:00")


def test_build_next_task_falls_back_to_the_completion_time_without_a_due_date() -> None:
    completed = Task(
        owner_id=uuid4(),
        title="Daily stand-up notes",
        status=TaskStatus.DONE,
        priority=TaskPriority.MEDIUM,
        recurrence=TaskRecurrence.DAILY,
    )

    successor = build_next_task(
        completed=completed,
        original_due_at=None,
        completed_at=_moment("2027-05-10T15:45:00"),
    )

    assert successor.due_at == _moment("2027-05-11T15:45:00")


def test_build_next_task_requires_a_recurrence_cadence() -> None:
    completed = Task(
        owner_id=uuid4(),
        title="One-off task",
        status=TaskStatus.DONE,
        priority=TaskPriority.LOW,
        recurrence=TaskRecurrence.NONE,
    )

    with pytest.raises(ValueError, match="recurrence"):
        build_next_task(
            completed=completed,
            original_due_at=None,
            completed_at=datetime.now(UTC),
        )


@pytest.mark.parametrize(
    ("previous_status", "changes", "updated_recurrence", "regenerates"),
    [
        (
            TaskStatus.TODO,
            {"status": TaskStatus.DONE},
            TaskRecurrence.DAILY,
            True,
        ),
        (
            TaskStatus.IN_PROGRESS,
            {"status": TaskStatus.DONE, "title": "Renamed"},
            TaskRecurrence.MONTHLY,
            True,
        ),
        (
            TaskStatus.TODO,
            {"status": TaskStatus.DONE, "recurrence": TaskRecurrence.WEEKLY},
            TaskRecurrence.WEEKLY,
            True,
        ),
        (TaskStatus.DONE, {"status": TaskStatus.DONE}, TaskRecurrence.DAILY, False),
        (TaskStatus.TODO, {"status": TaskStatus.IN_PROGRESS}, TaskRecurrence.DAILY, False),
        (TaskStatus.TODO, {"title": "Renamed"}, TaskRecurrence.DAILY, False),
        (TaskStatus.TODO, {"status": TaskStatus.DONE}, TaskRecurrence.NONE, False),
    ],
)
def test_regeneration_requires_a_done_transition_with_a_cadence(
    previous_status: TaskStatus,
    changes: dict[str, object],
    updated_recurrence: TaskRecurrence,
    regenerates: bool,
) -> None:
    assert (
        should_regenerate(
            previous_status=previous_status,
            changes=changes,
            updated_recurrence=updated_recurrence,
        )
        is regenerates
    )


def test_create_and_update_schemas_accept_each_recurrence() -> None:
    create = TaskCreate.model_validate(
        {"title": "Recurring", "recurrence": "monthly", "due_at": "2027-01-31T09:00:00Z"}
    )
    assert create.recurrence is TaskRecurrence.MONTHLY
    assert TaskCreate.model_validate({"title": "Default"}).recurrence is TaskRecurrence.NONE

    update = TaskUpdate.model_validate({"recurrence": "daily"})
    assert update.recurrence is TaskRecurrence.DAILY


@pytest.mark.parametrize("payload", [{"recurrence": "hourly"}, {"recurrence": None}])
def test_recurrence_rejects_unknown_and_null_values(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        TaskCreate.model_validate({"title": "Recurring", **payload})

    with pytest.raises(ValidationError):
        TaskUpdate.model_validate({"title": "Keep", **payload})


def test_update_response_exposes_the_regenerated_task_id() -> None:
    next_task_id = uuid4()
    body = {
        "id": str(uuid4()),
        "owner_id": str(uuid4()),
        "title": "Recurring",
        "description": None,
        "status": "done",
        "priority": "high",
        "recurrence": "weekly",
        "due_at": "2027-03-24T17:00:00Z",
        "deleted_at": None,
        "remind_me": False,
        "version": 2,
        "created_at": "2027-03-01T09:00:00Z",
        "updated_at": "2027-03-24T18:00:00Z",
        "etag": '"opaque"',
        "next_task_id": str(next_task_id),
    }

    response = TaskUpdateResponse.model_validate(body)
    assert response.recurrence is TaskRecurrence.WEEKLY
    assert response.next_task_id == next_task_id
    assert TaskUpdateResponse.model_validate({**body, "next_task_id": None}).next_task_id is None

    plain = TaskResponse.model_validate(
        {key: value for key, value in body.items() if key != "next_task_id"}
    )
    assert plain.recurrence is TaskRecurrence.WEEKLY
