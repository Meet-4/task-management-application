from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser
from app.api.routes.tasks import _IF_MATCH_OPENAPI, parse_if_match, task_etag
from app.db.session import get_db_session
from app.schemas.subtask import (
    SubtaskCreate,
    SubtaskListResponse,
    SubtaskResponse,
    SubtaskUpdate,
)
from app.services import subtasks as subtask_service
from app.services import tasks as task_service

router = APIRouter(prefix="/api/v1/tasks", tags=["Subtasks"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


def _set_task_headers(response: Response, *, task_id: UUID, version: int) -> None:
    response.headers["ETag"] = task_etag(task_id, version)
    response.headers["Cache-Control"] = "private, no-store"


def _task_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Task not found",
    )


def _subtask_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Subtask not found",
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


@router.get(
    "/{task_id}/subtasks",
    response_model=SubtaskListResponse,
    summary="List a task's subtasks",
    description="Ordered checklist entries for the task at /api/v1/tasks/:taskId/subtasks.",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Task not found"},
    },
)
async def list_subtasks(
    task_id: UUID,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> SubtaskListResponse:
    try:
        subtasks = await subtask_service.list_subtasks(
            session,
            owner_id=current_user.id,
            task_id=task_id,
        )
    except task_service.TaskNotFoundError as exc:
        raise _task_not_found() from exc

    response.headers["Cache-Control"] = "private, no-store"
    return SubtaskListResponse(
        items=[SubtaskResponse.model_validate(subtask) for subtask in subtasks]
    )


@router.post(
    "/{task_id}/subtasks",
    response_model=SubtaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a subtask",
    description=(
        "Appends a checklist entry to the task at /api/v1/tasks/:taskId/subtasks. "
        "Requires the strong task ETag in If-Match; the task version advances."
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
async def create_subtask(
    task_id: UUID,
    payload: SubtaskCreate,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> SubtaskResponse:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        subtask, new_version = await subtask_service.create_subtask(
            session,
            owner_id=current_user.id,
            task_id=task_id,
            expected_version=expected_version,
            data=payload,
        )
    except task_service.TaskNotFoundError as exc:
        raise _task_not_found() from exc
    except task_service.TaskVersionConflictError as exc:
        raise _version_conflict(task_id, exc.current_version) from exc

    response.headers["Location"] = f"/api/v1/tasks/{task_id}/subtasks/{subtask.id}"
    _set_task_headers(response, task_id=task_id, version=new_version)
    return SubtaskResponse.model_validate(subtask)


@router.patch(
    "/{task_id}/subtasks/{subtask_id}",
    response_model=SubtaskResponse,
    summary="Update a subtask",
    description=(
        "Updates one checklist entry under /api/v1/tasks/:taskId/subtasks/:subtaskId. "
        "Requires the strong task ETag in If-Match; the task version advances."
    ),
    responses={
        400: {"description": "Malformed If-Match header"},
        401: {"description": "Authentication required"},
        404: {"description": "Task or subtask not found"},
        412: {"description": "Task version is stale"},
        428: {"description": "If-Match header is required"},
    },
    openapi_extra=_IF_MATCH_OPENAPI,
)
async def update_subtask(
    task_id: UUID,
    subtask_id: UUID,
    payload: SubtaskUpdate,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> SubtaskResponse:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        subtask, new_version = await subtask_service.update_subtask(
            session,
            owner_id=current_user.id,
            task_id=task_id,
            subtask_id=subtask_id,
            expected_version=expected_version,
            data=payload,
        )
    except subtask_service.SubtaskNotFoundError as exc:
        raise _subtask_not_found() from exc
    except task_service.TaskNotFoundError as exc:
        raise _task_not_found() from exc
    except task_service.TaskVersionConflictError as exc:
        raise _version_conflict(task_id, exc.current_version) from exc

    _set_task_headers(response, task_id=task_id, version=new_version)
    return SubtaskResponse.model_validate(subtask)


@router.delete(
    "/{task_id}/subtasks/{subtask_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a subtask",
    description=(
        "Removes one checklist entry under /api/v1/tasks/:taskId/subtasks/:subtaskId. "
        "Requires the strong task ETag in If-Match; the task version advances."
    ),
    responses={
        400: {"description": "Malformed If-Match header"},
        401: {"description": "Authentication required"},
        404: {"description": "Task or subtask not found"},
        412: {"description": "Task version is stale"},
        428: {"description": "If-Match header is required"},
    },
    openapi_extra=_IF_MATCH_OPENAPI,
)
async def delete_subtask(
    task_id: UUID,
    subtask_id: UUID,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> Response:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        new_version = await subtask_service.delete_subtask(
            session,
            owner_id=current_user.id,
            task_id=task_id,
            subtask_id=subtask_id,
            expected_version=expected_version,
        )
    except subtask_service.SubtaskNotFoundError as exc:
        raise _subtask_not_found() from exc
    except task_service.TaskNotFoundError as exc:
        raise _task_not_found() from exc
    except task_service.TaskVersionConflictError as exc:
        raise _version_conflict(task_id, exc.current_version) from exc

    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={
            "ETag": task_etag(task_id, new_version),
            "Cache-Control": "private, no-store",
        },
    )
