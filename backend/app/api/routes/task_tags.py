from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser
from app.api.routes.subtasks import _set_task_headers
from app.api.routes.tasks import _IF_MATCH_OPENAPI, parse_if_match, task_etag
from app.db.session import get_db_session
from app.schemas.tag import TagListResponse, TagResponse
from app.services import tags as tag_service
from app.services import tasks as task_service

router = APIRouter(prefix="/api/v1/tasks", tags=["Task tags"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


def _task_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Task not found",
    )


def _tag_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Tag not found",
    )


def _tag_not_attached() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Tag is not attached to this task",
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
    "/{task_id}/tags",
    response_model=TagListResponse,
    summary="List a task's tags",
    description="Tags attached to the task at /api/v1/tasks/:taskId/tags.",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Task not found"},
    },
)
async def list_task_tags(
    task_id: UUID,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TagListResponse:
    try:
        tags = await tag_service.list_task_tags(
            session,
            owner_id=current_user.id,
            task_id=task_id,
        )
    except task_service.TaskNotFoundError as exc:
        raise _task_not_found() from exc

    response.headers["Cache-Control"] = "private, no-store"
    return TagListResponse(items=[TagResponse.model_validate(tag) for tag in tags])


@router.put(
    "/{task_id}/tags/{tag_id}",
    response_model=TagResponse,
    summary="Attach a tag to a task",
    description=(
        "Attaches the tag to the task at /api/v1/tasks/:taskId/tags/:tagId. "
        "Requires the strong task ETag in If-Match; the task version advances once "
        "per new attachment."
    ),
    responses={
        400: {"description": "Malformed If-Match header"},
        401: {"description": "Authentication required"},
        404: {"description": "Task or tag not found"},
        412: {"description": "Task version is stale"},
        428: {"description": "If-Match header is required"},
    },
    openapi_extra=_IF_MATCH_OPENAPI,
)
async def attach_task_tag(
    task_id: UUID,
    tag_id: UUID,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TagResponse:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        tag, task_version, _attached = await tag_service.attach_tag_to_task(
            session,
            owner_id=current_user.id,
            task_id=task_id,
            tag_id=tag_id,
            expected_version=expected_version,
        )
    except tag_service.TagNotFoundError as exc:
        raise _tag_not_found() from exc
    except task_service.TaskNotFoundError as exc:
        raise _task_not_found() from exc
    except task_service.TaskVersionConflictError as exc:
        raise _version_conflict(task_id, exc.current_version) from exc

    _set_task_headers(response, task_id=task_id, version=task_version)
    return TagResponse.model_validate(tag)


@router.delete(
    "/{task_id}/tags/{tag_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Detach a tag from a task",
    description=(
        "Removes the tag from the task at /api/v1/tasks/:taskId/tags/:tagId. "
        "Requires the strong task ETag in If-Match; the task version advances."
    ),
    responses={
        400: {"description": "Malformed If-Match header"},
        401: {"description": "Authentication required"},
        404: {"description": "Task not found or tag is not attached"},
        412: {"description": "Task version is stale"},
        428: {"description": "If-Match header is required"},
    },
    openapi_extra=_IF_MATCH_OPENAPI,
)
async def detach_task_tag(
    task_id: UUID,
    tag_id: UUID,
    request: Request,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> Response:
    expected_version = parse_if_match(request.headers.get("if-match"), task_id)
    try:
        new_version = await tag_service.delete_task_tag(
            session,
            owner_id=current_user.id,
            task_id=task_id,
            tag_id=tag_id,
            expected_version=expected_version,
        )
    except tag_service.TagNotAttachedError as exc:
        raise _tag_not_attached() from exc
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
