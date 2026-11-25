from datetime import UTC, datetime
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import InvalidAccessTokenError, decode_access_token
from app.db.session import get_db_session
from app.models import AuthSession, User

access_token_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="AccessToken",
    description="Short-lived JWT access token returned by the authentication endpoints.",
)


def _credentials_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def resolve_access_token_user(
    session: AsyncSession,
    settings: Settings,
    token: str,
) -> User:
    """Resolve a raw access token to a user with a live, non-revoked session.

    Shared by the bearer header dependency and the WebSocket query-parameter
    authentication so both reject the same token states. Activity is left to
    the caller because HTTP and socket flows report it differently.
    """

    claims = decode_access_token(token, settings)

    active_session_id = await session.scalar(
        select(AuthSession.id).where(
            AuthSession.id == claims.session_id,
            AuthSession.user_id == claims.user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(UTC),
        )
    )
    if active_session_id is None:
        raise InvalidAccessTokenError("session is revoked or expired")

    user = await session.get(User, claims.user_id)
    if user is None:
        raise InvalidAccessTokenError("user is gone")
    return user


async def get_current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(access_token_scheme),
    ],
) -> User:
    """Resolve a bearer token to an active user and non-revoked session."""

    if credentials is None or credentials.scheme.casefold() != "bearer":
        raise _credentials_error()

    settings = cast(Settings, request.app.state.settings)
    try:
        user = await resolve_access_token_user(session, settings, credentials.credentials)
    except InvalidAccessTokenError as exc:
        raise _credentials_error() from exc
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive",
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
