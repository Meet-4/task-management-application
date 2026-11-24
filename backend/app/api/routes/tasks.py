from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser
from app.db.session import get_db_session
from app.schemas.stats import TaskActivityDay, TaskStatsResponse
from app.schemas.task import (
    DueTodayDigestResponse,
    TaskCreate,
    TaskListResponse,
    TaskQuery,
    TaskResponse,
    TaskUpdate,
    TaskUpdateResponse,
    task_entity_tag,
)
from app.services import stats as task_stats
from app.services import tasks as task_service
from app.services.email import DueTodayDigestTask, EmailDeliveryError, Mailer

router = APIRouter(prefix="/api/v1/tasks", tags=["Tasks"])

_STRONG_ETAG_PATTERN = re.compile(
    r'^"task:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}):v([1-9][0-9]*)"$'
)

DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]
TaskFilters = Annotated[TaskQuery, Query()]

_IF_MATCH_OPENAPI = {
    "parameters": [
        {
            "name": "If-Match",
            "in": "header",
            "required": True,
            "schema": {"type": "string"},
            "description": "Strong ETag from the latest task representation.",
        }
    ]
}


def task_etag(task_id: UUID, version: int) -> str:
    """Create the strong entity tag used for task write preconditions."""

    return task_entity_tag(task_id, version)


def parse_if_match(value: str | None, task_id: UUID) -> int:
    """Parse the API's single strong task entity-tag contract."""

    if value is None:
        raise HTTPException(
            status_code=428,
            detail="If-Match header is required",
        )
    if len(value) > 64:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='If-Match must contain one strong task ETag such as "task:<uuid>:v1"',
        )

    match = _STRONG_ETAG_PATTERN.fullmatch(value.strip())
    if match is None or UUID(match.group(1)) != task_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='If-Match must contain one strong task ETag such as "task:<uuid>:v1"',
        )
    return int(match.group(2))


def _set_resource_headers(response: Response, *, task_id: UUID, version: int) -> None:
    response.headers["ETag"] = task_etag(task_id, version)
    response.headers["Cache-Control"] = "private, no-store"


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Task not found",
    )


def _version_conflict(task_id: UUID, current_version: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_412_PRECONDITION_FAILED,
        detail="Task has changed; fetch the latest version and retry",
        headers={
            "Cache-Control": "private, no-store",
            "ETag": task_etag(task_id, current_version),
        },
    )


@router.post(
    "",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a task",
    responses={401: {"description": "Authentication required"}},
)
async def create_task(
    payload: TaskCreate,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TaskResponse:
    task = await task_service.create_task(session, owner_id=current_user.id, data=payload)
    response.headers["Location"] = f"/api/v1/tasks/{task.id}"
    _set_resource_headers(response, task_id=task.id, version=task.version)
    return TaskResponse.model_validate(task)


@router.get(
    "",
    response_model=TaskListResponse,
    summary="List tasks",
    description="Returns only the authenticated user's tasks with filters and pagination.",
    responses={401: {"description": "Authentication required"}},
)
async def list_tasks(
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
    query: TaskFilters,
) -> TaskListResponse:
    page = await task_service.list_tasks(session, owner_id=current_user.id, query=query)
    response.headers["Cache-Control"] = "private, no-store"
    return TaskListResponse(
        items=[TaskResponse.model_validate(task) for task in page.tasks],
        total=page.total,
        page=page.page,
        page_size=page.page_size,
        pages=page.pages,
    )


@router.get(
    "/stats",
    response_model=TaskStatsResponse,
    summary="Task statistics",
    description="Aggregated completion, streak, and backlog statistics for the authenticated user.",
    responses={401: {"description": "Authentication required"}},
)
async def get_task_stats(
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TaskStatsResponse:
    summary = await task_stats.get_task_stats(session, owner_id=current_user.id)
    response.headers["Cache-Control"] = "private, no-store"
    return TaskStatsResponse(
        completion_rate_30d=summary.completion_rate_30d,
        current_streak=summary.current_streak,
        activity_7d=[
            TaskActivityDay(day=day.isoformat(), completed=completed)
            for day, completed in summary.activity_7d
        ],
        overdue_count=summary.overdue_count,
        open_by_priority=summary.open_by_priority,
    )


@router.get(
    "/{task_id}",
    response_model=TaskResponse,
    summary="Get a task",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Task not found"},
    },
)
async def get_task(
    task_id: UUID,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TaskResponse:
    try:
        task = await task_service.get_task(session, owner_id=current_user.id, task_id=task_id)
    except task_service.TaskNotFoundError as exc:
        raise _not_found() from exc

    _set_resource_headers(response, task_id=task.id, version=task.version)
    return TaskResponse.model_validate(task)


@router.patch(
    "/{task_id}",
    response_model=TaskUpdateResponse,
    summary="Update a task",
    description=(
        "Requires the strong ETag from the latest task representation in If-Match. "
        "Completing a recurring task also creates its next instance and returns that id."
    ),
    responses={
        400: {"description": "Malformed If-Match header"},
        401: {"description": "Authentication required"},
        404: {"description": "Task not found"},
        412: {"description": "Task version is stale"},
        428: {"description": "If-Match header is required"},
    },
    openapi_extra=_IF_MATCH_OPENAPI,
)
async def update_task(
    task_id: UUID,
    payload: TaskUpdate,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TaskUpdateResponse:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        result = await task_service.update_task(
            session,
            owner_id=current_user.id,
            task_id=task_id,
            expected_version=expected_version,
            data=payload,
        )
    except task_service.TaskNotFoundError as exc:
        raise _not_found() from exc
    except task_service.TaskVersionConflictError as exc:
        raise _version_conflict(task_id, exc.current_version) from exc

    task = result.task
    _set_resource_headers(response, task_id=task.id, version=task.version)
    return TaskUpdateResponse(
        **TaskResponse.model_validate(task).model_dump(mode="json"),
        next_task_id=result.next_task_id,
    )


@router.post(
    "/digest/due-today",
    response_model=DueTodayDigestResponse,
    summary="Email the tasks due today",
    description=(
        "Sends the authenticated user an email summary of their open tasks due "
        "today that opted in with remind_me. Designed to be called by a cron job."
    ),
    responses={
        401: {"description": "Authentication required"},
        503: {"description": "Email delivery is unavailable"},
    },
)
async def send_due_today_digest(
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> DueTodayDigestResponse:
    now = datetime.now(UTC)
    due_from, due_to = task_service.due_today_bounds(now)
    tasks = await task_service.list_due_today_tasks(
        session,
        owner_id=current_user.id,
        due_from=due_from,
        due_to=due_to,
    )
    digest_tasks = [DueTodayDigestTask(title=task.title, due_at=task.due_at) for task in tasks]

    emailed = False
    if digest_tasks:
        mailer = cast(Mailer, request.app.state.mailer)
        try:
            await mailer.send_due_today_digest(
                recipient=current_user.email,
                display_name=current_user.display_name,
                tasks=digest_tasks,
            )
        except EmailDeliveryError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Email delivery is unavailable; retry this request later",
            ) from exc
        emailed = True

    response.headers["Cache-Control"] = "private, no-store"
    return DueTodayDigestResponse(task_count=len(digest_tasks), emailed=emailed)


@router.post(
    "/{task_id}/restore",
    response_model=TaskResponse,
    summary="Restore a deleted task",
    description=(
        "Clears the soft-delete marker and bumps the version. Requires the strong "
        "ETag of the deleted representation and must happen within the restore window."
    ),
    responses={
        400: {"description": "Malformed If-Match header"},
        401: {"description": "Authentication required"},
        404: {"description": "Task not found or not deleted"},
        410: {"description": "Restore window has expired"},
        412: {"description": "Task version is stale"},
        428: {"description": "If-Match header is required"},
    },
    openapi_extra=_IF_MATCH_OPENAPI,
)
async def restore_task(
    task_id: UUID,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TaskResponse:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        task = await task_service.restore_task(
            session,
            owner_id=current_user.id,
            task_id=task_id,
            expected_version=expected_version,
        )
    except task_service.TaskNotFoundError as exc:
        raise _not_found() from exc
    except task_service.TaskRestoreExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This task can no longer be restored",
        ) from exc
    except task_service.TaskVersionConflictError as exc:
        raise _version_conflict(task_id, exc.current_version) from exc

    _set_resource_headers(response, task_id=task.id, version=task.version)
    return TaskResponse.model_validate(task)


@router.delete(
    "/{task_id}",
    response_model=TaskResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete a task",
    description=(
        "Soft-deletes the task at a known version: sets deleted_at, bumps the "
        "version, and returns the deleted representation. The task can be "
        "restored with POST /api/v1/tasks/{task_id}/restore within 5 minutes."
    ),
    responses={
        400: {"description": "Malformed If-Match header"},
        401: {"description": "Authentication required"},
        404: {"description": "Task not found"},
        412: {"description": "Task version is stale"},
        428: {"description": "If-Match header is required"},
    },
    openapi_extra=_IF_MATCH_OPENAPI,
)
async def delete_task(
    task_id: UUID,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TaskResponse:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        task = await task_service.delete_task(
            session,
            owner_id=current_user.id,
            task_id=task_id,
            expected_version=expected_version,
        )
    except task_service.TaskNotFoundError as exc:
        raise _not_found() from exc
    except task_service.TaskVersionConflictError as exc:
        raise _version_conflict(task_id, exc.current_version) from exc

    _set_resource_headers(response, task_id=task.id, version=task.version)
    return TaskResponse.model_validate(task)
