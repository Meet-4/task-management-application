"""Authenticated WebSocket channel for live task updates.

Protocol
--------
Connect to ``/api/v1/ws/tasks?token=<access token>``. The access token is
passed as a query parameter because browsers cannot set headers on a
WebSocket handshake.

The client sends JSON control messages:

- ``{"type": "subscribe", "task_ids": ["<uuid>", ...]}``
- ``{"type": "unsubscribe", "task_ids": ["<uuid>", ...]}``

Only tasks the connection's user owns or is assigned to can be subscribed;
other ids are rejected in the reply. Once subscribed, the server pushes one
JSON message per change:

- ``{"type": "task.updated", "task_id": ..., "version": ..., "task": {...}}``
- ``{"type": "task.deleted", "task_id": ..., "version": ..., "task": {...}}``

Events are fanned out by the in-process broker in
``app.services.task_events`` (see docs/OPERATIONS.md for the single-process
limitation).
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import or_, select

from app.api.dependencies.auth import resolve_access_token_user
from app.core.config import Settings
from app.core.security import InvalidAccessTokenError
from app.models import Task, User
from app.services import task_events
from app.services.task_events import TaskSubscription

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ws", tags=["Tasks"])

MAX_TASK_IDS_PER_MESSAGE = 100
CLOSE_INVALID_TOKEN = 1008
CLOSE_POLICY_VIOLATION = 1008


def _parse_task_ids(raw: Any) -> list[UUID] | None:
    """Parse and bound a control message's task id list."""

    if not isinstance(raw, list) or not raw or len(raw) > MAX_TASK_IDS_PER_MESSAGE:
        return None
    task_ids: list[UUID] = []
    for value in raw:
        if not isinstance(value, str):
            return None
        try:
            task_ids.append(UUID(value))
        except ValueError:
            return None
    return task_ids


async def _visible_task_ids(session: Any, user: User, task_ids: list[UUID]) -> set[UUID]:
    """Filter the requested ids down to the tasks this user may observe."""

    rows = await session.scalars(
        select(Task.id).where(
            Task.id.in_(task_ids),
            or_(Task.owner_id == user.id, Task.assignee_id == user.id),
            Task.deleted_at.is_(None),
        )
    )
    return set(rows.all())


@router.websocket("/tasks")
async def task_channel(websocket: WebSocket) -> None:
    """Stream task snapshots for subscribed, visible task ids."""

    await websocket.accept()
    settings = cast(Settings, websocket.app.state.settings)
    token = websocket.query_params.get("token")

    session_factory = websocket.app.state.db_session_factory
    async with session_factory() as session:
        try:
            user = await resolve_access_token_user(session, settings, token or "")
        except InvalidAccessTokenError:
            await websocket.send_json({"type": "error", "detail": "authentication required"})
            await websocket.close(code=CLOSE_INVALID_TOKEN)
            return
        if not user.is_active:
            await websocket.send_json({"type": "error", "detail": "account is inactive"})
            await websocket.close(code=CLOSE_POLICY_VIOLATION)
            return

    subscription = task_events.broker.subscribe(())
    try:
        await _channel_loop(websocket, session_factory, user, subscription)
    except WebSocketDisconnect:
        pass
    except Exception:  # pragma: no cover - defensive logging
        logger.exception("task channel failed")
        try:
            await websocket.close()
        except Exception:  # pragma: no cover
            pass
    finally:
        task_events.broker.unsubscribe(subscription)


async def _channel_loop(
    websocket: WebSocket,
    session_factory: Any,
    user: User,
    subscription: TaskSubscription,
) -> None:
    """Alternate between client control messages and pushed task events."""

    receive_task: asyncio.Task[str | None] = asyncio.create_task(websocket.receive_text())
    queue_task: asyncio.Task[TaskEvent | None] | None = None
    try:
        while True:
            if subscription.task_ids and queue_task is None:
                queue_task = asyncio.create_task(subscription.queue.get())
            pending_waits: set[asyncio.Task[Any]] = (
                {receive_task, queue_task} if queue_task is not None else {receive_task}
            )
            done, _pending = await asyncio.wait(
                pending_waits,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for completed in done:
                if completed is receive_task:
                    text = completed.result()
                    if text is None:
                        return
                    receive_task = asyncio.create_task(websocket.receive_text())
                    should_continue = await _handle_control_message(
                        websocket, session_factory, user, subscription, text
                    )
                    if not should_continue:
                        return
                else:
                    queue_task = None
                    event = completed.result()
                    if event is None:
                        return
                    await websocket.send_json(
                        {
                            "type": event.type,
                            "task_id": str(event.task_id),
                            "version": event.version,
                            "task": event.task,
                        }
                    )
    finally:
        for task in (receive_task, queue_task):
            if task is not None and not task.done():
                task.cancel()


async def _handle_control_message(
    websocket: WebSocket,
    session_factory: Any,
    user: User,
    subscription: TaskSubscription,
    text: str,
) -> bool:
    """Apply one client control message; return False to end the channel."""

    try:
        message = cast(dict[str, Any], json.loads(text))
    except ValueError:
        await websocket.send_json({"type": "error", "detail": "messages must be JSON"})
        return True

    if not isinstance(message, dict):
        await websocket.send_json({"type": "error", "detail": "messages must be JSON objects"})
        return True

    message_type = message.get("type")
    if message_type == "subscribe":
        task_ids = _parse_task_ids(message.get("task_ids"))
        if task_ids is None:
            await websocket.send_json(
                {"type": "error", "detail": "task_ids must be 1-100 valid uuids"}
            )
            return True
        async with session_factory() as session:
            visible = await _visible_task_ids(session, user, task_ids)
        if visible:
            task_events.broker.attach(subscription, visible)
        await websocket.send_json(
            {
                "type": "subscribed",
                "task_ids": [str(task_id) for task_id in sorted(visible)],
                "rejected": [
                    str(task_id) for task_id in task_ids if task_id not in visible
                ],
            }
        )
        return True

    if message_type == "unsubscribe":
        task_ids = _parse_task_ids(message.get("task_ids"))
        if task_ids is None:
            await websocket.send_json(
                {"type": "error", "detail": "task_ids must be 1-100 valid uuids"}
            )
            return True
        task_events.broker.detach(subscription, task_ids)
        await websocket.send_json({"type": "unsubscribed", "task_ids": [str(i) for i in task_ids]})
        return True

    if message_type == "ping":
        await websocket.send_json({"type": "pong"})
        return True

    await websocket.send_json({"type": "error", "detail": "unknown message type"})
    return True
