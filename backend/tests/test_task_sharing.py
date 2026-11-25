"""Unit coverage for task sharing: schema rules, permissions, email, events."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import cast
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Task, TaskPriority, TaskRecurrence, TaskStatus
from app.schemas.task import TaskCreate, TaskUpdate
from app.services import tasks as task_service
from app.services.email import build_task_assignment_notification
from app.services.task_events import (
    SUBSCRIBER_QUEUE_LIMIT,
    TaskEvent,
    TaskEventBroker,
    publish_task_event,
    snapshot_task,
)


class FakeSession:
    """Session stand-in: snapshots without an assignee never query."""

    async def scalar(self, *_args: object, **_kwargs: object) -> None:
        raise AssertionError("no query expected without an assignee")


class TestAssigneeEmailSchema:
    def test_create_trims_email_and_keeps_it(self) -> None:
        payload = TaskCreate.model_validate({"title": "Ship it", "assignee_email": " a@x.io "})
        assert payload.assignee_email == "a@x.io"

    def test_create_blank_email_becomes_none(self) -> None:
        payload = TaskCreate.model_validate({"title": "Ship it", "assignee_email": "   "})
        assert payload.assignee_email is None

    def test_update_blank_or_null_email_clears_the_assignment(self) -> None:
        for raw in ("", "   ", None):
            payload = TaskUpdate.model_validate({"assignee_email": raw})
            assert payload.model_fields_set == {"assignee_email"}
            assert payload.assignee_email is None

    def test_update_email_alone_counts_as_a_change(self) -> None:
        payload = TaskUpdate.model_validate({"assignee_email": "b@x.io"})
        assert payload.assignee_email == "b@x.io"

    def test_update_without_the_field_leaves_it_unset(self) -> None:
        payload = TaskUpdate.model_validate({"status": "done"})
        assert "assignee_email" not in payload.model_fields_set

    def test_rejects_unknown_and_oversized_values(self) -> None:
        with pytest.raises(ValidationError):
            TaskUpdate.model_validate({"title": "T", "assignee_email": "x" * 321})
        with pytest.raises(ValidationError):
            TaskUpdate.model_validate({"title": "T", "assignee_email": "a@x.io", "extra": 1})


class TestAssigneePermissions:
    def test_owner_may_change_any_field(self) -> None:
        task_service.validate_changes_for_actor(
            is_owner=True,
            changed_fields={"title", "status", "assignee_email", "recurrence"},
        )

    def test_assignee_may_change_only_status(self) -> None:
        task_service.validate_changes_for_actor(is_owner=False, changed_fields={"status"})
        task_service.validate_changes_for_actor(is_owner=False, changed_fields=set())

    @pytest.mark.parametrize(
        "changed_fields",
        [
            {"title"},
            {"assignee_email"},
            {"status", "priority"},
        ],
    )
    def test_assignee_cannot_change_owner_fields(self, changed_fields: set[str]) -> None:
        with pytest.raises(task_service.TaskWriteForbiddenError):
            task_service.validate_changes_for_actor(
                is_owner=False,
                changed_fields=changed_fields,
            )


class TestAssignmentEmail:
    def test_notification_names_the_owner_and_task(self) -> None:
        subject, body = build_task_assignment_notification(
            owner_display_name="Ada Lovelace",
            task_title="Review the launch checklist",
        )
        assert subject == "TaskFlow: a task was shared with you"
        assert "Ada Lovelace shared a task with you" in body
        assert "- Review the launch checklist" in body


def _event(task_id: UUID, version: int = 2) -> TaskEvent:
    return TaskEvent(
        type="task.updated",
        task_id=task_id,
        version=version,
        task={"id": str(task_id), "version": version},
    )


def _next_event(queue: asyncio.Queue[TaskEvent | None]) -> TaskEvent:
    """Pop one published event, failing loudly if the queue is empty or closed."""
    event = queue.get_nowait()
    assert event is not None
    return event


class TestTaskEventBroker:
    async def test_events_reach_only_matching_subscribers(self) -> None:
        broker = TaskEventBroker()
        task_one = uuid4()
        task_two = uuid4()
        first = broker.subscribe([task_one])
        both = broker.subscribe([task_one, task_two])

        await broker.publish(_event(task_one))
        await broker.publish(_event(task_two))

        assert _next_event(first.queue).task_id == task_one
        with pytest.raises(asyncio.QueueEmpty):
            first.queue.get_nowait()
        assert _next_event(both.queue).task_id == task_one
        assert _next_event(both.queue).task_id == task_two

    async def test_detach_and_unsubscribe_stop_delivery(self) -> None:
        broker = TaskEventBroker()
        task_id = uuid4()
        subscription = broker.subscribe([task_id])
        broker.detach(subscription, [task_id])
        await broker.publish(_event(task_id))
        with pytest.raises(asyncio.QueueEmpty):
            subscription.queue.get_nowait()

        other = broker.subscribe([task_id])
        broker.unsubscribe(other)
        assert broker.subscriber_count(task_id) == 0

    async def test_stalled_consumers_do_not_block_publishes(self) -> None:
        broker = TaskEventBroker()
        task_id = uuid4()
        broker.subscribe([task_id])
        for _ in range(SUBSCRIBER_QUEUE_LIMIT + 5):
            await broker.publish(_event(task_id))
        # Publishing beyond the limit never raised; the queue stays bounded.

    async def test_attach_extends_one_subscription(self) -> None:
        broker = TaskEventBroker()
        task_one, task_two = uuid4(), uuid4()
        subscription = broker.subscribe([task_one])
        broker.attach(subscription, [task_two, task_one])
        assert broker.subscriber_count(task_one) == 1
        assert broker.subscriber_count(task_two) == 1

        await broker.publish(_event(task_two))
        assert _next_event(subscription.queue).task_id == task_two


class TestTaskSnapshots:
    def _task(self, *, assignee_id: UUID | None = None) -> Task:
        return Task(
            id=uuid4(),
            owner_id=uuid4(),
            assignee_id=assignee_id,
            title="Shared work",
            description=None,
            status=TaskStatus.TODO,
            priority=TaskPriority.MEDIUM,
            recurrence=TaskRecurrence.NONE,
            due_at=None,
            deleted_at=None,
            remind_me=False,
            version=1,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

    def test_snapshot_includes_sharing_fields_and_etag(self) -> None:
        assignee_id = uuid4()
        snapshot = snapshot_task(self._task(assignee_id=assignee_id))
        assert snapshot["assignee_id"] == str(assignee_id)
        assert snapshot["assignee_email"] is None
        assert snapshot["etag"].startswith('"task:')

    async def test_publish_task_event_pushes_the_snapshot(self) -> None:
        task = self._task(assignee_id=None)
        broker = TaskEventBroker()
        real_broker = task_events_broker_swap(broker)
        try:
            subscription = broker.subscribe([task.id])
            session = cast(AsyncSession, FakeSession())
            await publish_task_event(session, task, event_type="task.deleted")
            event = _next_event(subscription.queue)
            assert event.type == "task.deleted"
            assert event.task_id == task.id
            assert event.task["title"] == "Shared work"
            assert event.task["assignee_email"] is None
        finally:
            real_broker.restore()


def task_events_broker_swap(broker: TaskEventBroker) -> BrokerSwapRestore:
    """Swap the process-wide broker and return a restore handle for tests."""

    from app.services import task_events

    original = task_events.broker
    task_events.broker = broker
    return BrokerSwapRestore(original)


class BrokerSwapRestore:
    """Puts the original process-wide broker back on ``restore()``."""

    def __init__(self, original: TaskEventBroker) -> None:
        self._original = original

    def restore(self) -> None:
        from app.services import task_events

        task_events.broker = self._original
