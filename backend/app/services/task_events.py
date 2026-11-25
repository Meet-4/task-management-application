"""Per-process task event fan-out for the WebSocket live-update channel.

The broker keeps ``asyncio`` queues per subscribed task id, all inside one
application process. Publishing happens from the task service's update and
delete paths right after their commits, so every change that goes through the
service layer reaches connected sockets without polling.

This is deliberately *not* a distributed bus: with multiple API replicas each
socket only receives the events published by the process it is connected to
(see docs/OPERATIONS.md).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models import Task

from sqlalchemy import select

from app.models import User
from app.schemas.task import TaskResponse

SUBSCRIBER_QUEUE_LIMIT = 128
"""Bound per-subscriber queue so a slow socket cannot stall task writes."""


def snapshot_task(task: Task) -> dict[str, Any]:
    """Serialize one task into the JSON-safe snapshot pushed to sockets."""

    return TaskResponse.model_validate(task).model_dump(mode="json")


@dataclass(frozen=True, slots=True)
class TaskEvent:
    """One published task change."""

    type: str  # "task.updated" | "task.deleted"
    task_id: UUID
    version: int
    task: dict[str, Any]


@dataclass(slots=True)
class TaskSubscription:
    queue: asyncio.Queue[TaskEvent | None] = field(default_factory=asyncio.Queue)
    loop: asyncio.AbstractEventLoop = field(default_factory=asyncio.get_running_loop)
    task_ids: set[UUID] = field(default_factory=set)


class TaskEventBroker:
    """In-memory pub/sub mapping task ids to interested socket queues."""

    def __init__(self) -> None:
        self._subscribers: dict[UUID, list[TaskSubscription]] = {}

    def subscribe(self, task_ids: Iterable[UUID]) -> TaskSubscription:
        subscription = TaskSubscription()
        self._register(subscription, task_ids)
        return subscription

    def attach(self, subscription: TaskSubscription, task_ids: Iterable[UUID]) -> None:
        self._register(subscription, task_ids)

    def detach(self, subscription: TaskSubscription, task_ids: Iterable[UUID]) -> None:
        for task_id in task_ids:
            if task_id not in subscription.task_ids:
                continue
            subscription.task_ids.discard(task_id)
            listeners = self._subscribers.get(task_id, [])
            self._subscribers[task_id] = [item for item in listeners if item is not subscription]
            if not self._subscribers[task_id]:
                self._subscribers.pop(task_id, None)

    def unsubscribe(self, subscription: TaskSubscription) -> None:
        self.detach(subscription, tuple(subscription.task_ids))

    def _register(self, subscription: TaskSubscription, task_ids: Iterable[UUID]) -> None:
        for task_id in task_ids:
            if task_id in subscription.task_ids:
                continue
            subscription.task_ids.add(task_id)
            self._subscribers.setdefault(task_id, []).append(subscription)

    def subscriber_count(self, task_id: UUID) -> int:
        return len(self._subscribers.get(task_id, ()))

    async def publish(self, event: TaskEvent) -> None:
        for subscription in self._subscribers.get(event.task_id, ()):
            self._dispatch(subscription, event)

    def _dispatch(self, subscription: TaskSubscription, event: TaskEvent) -> None:
        queue = subscription.queue
        if queue.qsize() >= SUBSCRIBER_QUEUE_LIMIT:
            # A stalled consumer drops this event instead of blocking writes.
            return
        try:
            current_loop: asyncio.AbstractEventLoop | None = None
            try:
                current_loop = asyncio.get_running_loop()
            except RuntimeError:  # pragma: no cover - publishing outside a loop
                current_loop = None
            if current_loop is subscription.loop:
                queue.put_nowait(event)
            else:
                # The socket lives in another event loop (or thread): schedule
                # the enqueue there so the waiting getter is woken safely.
                subscription.loop.call_soon_threadsafe(queue.put_nowait, event)
        except RuntimeError:  # pragma: no cover - the target loop already closed
            pass


broker = TaskEventBroker()
"""Process-wide broker instance used by the service layer and socket routes."""


async def publish_task_event(
    session: AsyncSession,
    task: Task,
    *,
    event_type: str,
) -> None:
    """Publish one task snapshot (with the assignee's email) to subscribers."""

    snapshot = snapshot_task(task)
    if task.assignee_id is not None:
        snapshot["assignee_email"] = await session.scalar(
            select(User.email).where(User.id == task.assignee_id)
        )
    await broker.publish(
        TaskEvent(
            type=event_type,
            task_id=task.id,
            version=task.version,
            task=snapshot,
        )
    )
