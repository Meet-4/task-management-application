from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser
from app.db.session import get_db_session
from app.schemas.tag import TagCreate, TagListResponse, TagResponse, TagUpdate
from app.services import tags as tag_service

router = APIRouter(prefix="/api/v1/tags", tags=["Tags"])

DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


def _tag_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Tag not found",
    )


def _tag_exists(name: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=f"A tag named {name!r} already exists",
    )


def _set_tag_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


@router.get(
    "",
    response_model=TagListResponse,
    summary="List tags",
    description="Returns the authenticated user's tags ordered by name.",
    responses={401: {"description": "Authentication required"}},
)
async def list_tags(
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TagListResponse:
    tags = await tag_service.list_tags(session, owner_id=current_user.id)
    _set_tag_headers(response)
    return TagListResponse(items=[TagResponse.model_validate(tag) for tag in tags])


@router.get(
    "/{tag_id}",
    response_model=TagResponse,
    summary="Get a tag",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Tag not found"},
    },
)
async def get_tag(
    tag_id: UUID,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TagResponse:
    try:
        tag = await tag_service.get_tag(session, owner_id=current_user.id, tag_id=tag_id)
    except tag_service.TagNotFoundError as exc:
        raise _tag_not_found() from exc

    _set_tag_headers(response)
    return TagResponse.model_validate(tag)


@router.post(
    "",
    response_model=TagResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a tag",
    description="Creates a colored label scoped to the authenticated user.",
    responses={
        401: {"description": "Authentication required"},
        409: {"description": "A tag with this name already exists"},
    },
)
async def create_tag(
    payload: TagCreate,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TagResponse:
    try:
        tag = await tag_service.create_tag(
            session,
            owner_id=current_user.id,
            data=payload,
        )
    except tag_service.TagAlreadyExistsError as exc:
        raise _tag_exists(exc.name) from exc

    response.headers["Location"] = f"/api/v1/tags/{tag.id}"
    _set_tag_headers(response)
    return TagResponse.model_validate(tag)


@router.patch(
    "/{tag_id}",
    response_model=TagResponse,
    summary="Update a tag",
    description="Renames or recolors one of the authenticated user's tags.",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Tag not found"},
        409: {"description": "A tag with this name already exists"},
    },
)
async def update_tag(
    tag_id: UUID,
    payload: TagUpdate,
    response: Response,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> TagResponse:
    try:
        tag = await tag_service.update_tag(
            session,
            owner_id=current_user.id,
            tag_id=tag_id,
            data=payload,
        )
    except tag_service.TagNotFoundError as exc:
        raise _tag_not_found() from exc
    except tag_service.TagAlreadyExistsError as exc:
        raise _tag_exists(exc.name) from exc

    _set_tag_headers(response)
    return TagResponse.model_validate(tag)


@router.delete(
    "/{tag_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a tag",
    description="Removes one tag and detaches it from every task.",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Tag not found"},
    },
)
async def delete_tag(
    tag_id: UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> Response:
    try:
        await tag_service.delete_tag(session, owner_id=current_user.id, tag_id=tag_id)
    except tag_service.TagNotFoundError as exc:
        raise _tag_not_found() from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
