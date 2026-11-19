from __future__ import annotations

import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser
from app.db.session import get_db_session
from app.schemas.task import (
    TaskCreate,
    TaskListResponse,
    TaskQuery,
    TaskResponse,
    TaskUpdate,
    task_entity_tag,
)
from app.services import tasks as task_service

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
    response_model=TaskResponse,
    summary="Update a task",
    description="Requires the strong ETag from the latest task representation in If-Match.",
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
) -> TaskResponse:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        task = await task_service.update_task(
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

    _set_resource_headers(response, task_id=task.id, version=task.version)
    return TaskResponse.model_validate(task)


@router.delete(
    "/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a task",
    description="Requires the strong ETag from the latest task representation in If-Match.",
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
    current_user: CurrentUser,
    session: DatabaseSession,
) -> Response:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        await task_service.delete_task(
            session,
            owner_id=current_user.id,
            task_id=task_id,
            expected_version=expected_version,
        )
    except task_service.TaskNotFoundError as exc:
        raise _not_found() from exc
    except task_service.TaskVersionConflictError as exc:
        raise _version_conflict(task_id, exc.current_version) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
