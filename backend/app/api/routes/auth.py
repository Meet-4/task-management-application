from __future__ import annotations

import hmac
from datetime import UTC, datetime
from typing import Annotated, cast

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    Depends,
    Header,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser
from app.core.config import Settings
from app.core.security import CSRF_COOKIE_NAME, REFRESH_COOKIE_NAME
from app.db.session import get_db_session
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    PasswordResetRequestedResponse,
    RegisterRequest,
    ResetPasswordRequest,
    UserResponse,
)
from app.services.auth import (
    AccountLockedError,
    AuthResult,
    CsrfValidationError,
    EmailAlreadyRegisteredError,
    InactiveUserError,
    InvalidCredentialsError,
    InvalidCurrentPasswordError,
    InvalidPasswordResetTokenError,
    InvalidRefreshTokenError,
    PasswordReuseError,
    authenticate_user,
    change_password,
    logout_all_devices,
    register_user,
    request_password_reset,
    reset_password,
    revoke_refresh_session,
    rotate_refresh_session,
)
from app.services.email import BackgroundMailer, Mailer

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])

REFRESH_COOKIE_PATH = "/api/v1/auth"
CSRF_COOKIE_PATH = "/"
PASSWORD_RESET_REQUESTED_DETAIL = (
    "If an account matches that email, password reset instructions are on the way."  # noqa: S105
)


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _mailer(request: Request) -> Mailer:
    return cast(Mailer, request.app.state.mailer)


def _auth_response(result: AuthResult) -> AuthResponse:
    return AuthResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        user=UserResponse.model_validate(result.user),
    )


def _set_no_store_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


def _set_auth_cookies(response: Response, result: AuthResult, settings: Settings) -> None:
    max_age = max(0, int((result.refresh_expires_at - datetime.now(UTC)).total_seconds()))
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=result.refresh_token,
        max_age=max_age,
        expires=result.refresh_expires_at,
        path=REFRESH_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite=settings.cookie_samesite,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=result.csrf_token,
        max_age=max_age,
        expires=result.refresh_expires_at,
        path=CSRF_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=False,
        samesite=settings.cookie_samesite,
    )
    _set_no_store_headers(response)


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite=settings.cookie_samesite,
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path=CSRF_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=False,
        samesite=settings.cookie_samesite,
    )
    _set_no_store_headers(response)


def _invalid_session_response(settings: Settings) -> JSONResponse:
    response = JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": "Invalid or expired session"},
        headers={"WWW-Authenticate": "Bearer"},
    )
    _clear_auth_cookies(response, settings)
    return response


def _validate_double_submit_csrf(
    csrf_cookie: str | None,
    csrf_header: str | None,
) -> str:
    if (
        csrf_cookie is None
        or csrf_header is None
        or len(csrf_cookie) > 256
        or len(csrf_header) > 256
        or not hmac.compare_digest(csrf_cookie, csrf_header)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed",
        )
    return csrf_header


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
    description=(
        "Creates a user, returns a short-lived bearer token, and sets rotating refresh "
        "and CSRF cookies."
    ),
    responses={409: {"description": "An account with this email already exists"}},
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthResponse:
    settings = _settings(request)
    try:
        result = await register_user(
            session,
            email=str(payload.email),
            display_name=payload.display_name,
            password=payload.password,
            settings=settings,
        )
    except EmailAlreadyRegisteredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        ) from exc

    _set_auth_cookies(response, result, settings)
    return _auth_response(result)


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Sign in",
    description=(
        "Authenticates an account, returns a short-lived bearer token, and sets rotating "
        "refresh and CSRF cookies."
    ),
    responses={
        401: {"description": "Invalid email or password"},
        429: {"description": "Authentication attempts are temporarily locked"},
    },
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthResponse:
    settings = _settings(request)
    try:
        result = await authenticate_user(
            session,
            email=str(payload.email),
            password=payload.password,
            settings=settings,
        )
    except AccountLockedError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Try again later.",
            headers={"Retry-After": str(exc.retry_after), "Cache-Control": "no-store"},
        ) from exc
    except (InactiveUserError, InvalidCredentialsError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    _set_auth_cookies(response, result, settings)
    return _auth_response(result)


@router.post(
    "/password/change",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change the current password",
    description="Verifies the current password, replaces it, and revokes all refresh sessions.",
    responses={400: {"description": "Current password is invalid or the new password is reused"}},
)
async def change_account_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    try:
        await change_password(
            session,
            user_id=current_user.id,
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except InvalidCurrentPasswordError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        ) from exc
    except PasswordReuseError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must differ from the current password",
        ) from exc

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_auth_cookies(response, _settings(request))
    return response


@router.post(
    "/password/forgot",
    response_model=PasswordResetRequestedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request password reset instructions",
    description="Always returns the same response so account existence remains private.",
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PasswordResetRequestedResponse:
    await request_password_reset(
        session,
        email=str(payload.email),
        settings=_settings(request),
        mailer=BackgroundMailer(_mailer(request), background_tasks),
    )
    _set_no_store_headers(response)
    return PasswordResetRequestedResponse(detail=PASSWORD_RESET_REQUESTED_DETAIL)


@router.post(
    "/password/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Reset a password with a single-use token",
    responses={400: {"description": "Reset token is invalid, expired, consumed, or reused"}},
)
async def reset_account_password(
    payload: ResetPasswordRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    try:
        await reset_password(
            session,
            reset_token=payload.token,
            new_password=payload.new_password,
        )
    except InvalidPasswordResetTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset token is invalid or expired",
        ) from exc
    except PasswordReuseError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must differ from the current password",
        ) from exc

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_auth_cookies(response, _settings(request))
    return response


@router.post(
    "/logout-all",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Log out all devices",
    description="Revokes every active refresh session for the authenticated user.",
)
async def logout_all(
    request: Request,
    current_user: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    await logout_all_devices(session, user_id=current_user.id)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_auth_cookies(response, _settings(request))
    return response


@router.post(
    "/refresh",
    response_model=AuthResponse,
    summary="Rotate a refresh session",
    description=(
        "Consumes the HttpOnly refresh cookie once, rotates the session and CSRF cookie, "
        "and returns a new short-lived bearer token."
    ),
    responses={
        401: {"description": "Invalid, expired, revoked, or replayed refresh session"},
        403: {"description": "CSRF validation failed"},
    },
)
async def refresh(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    refresh_token: Annotated[
        str | None,
        Cookie(alias=REFRESH_COOKIE_NAME),
    ] = None,
    csrf_cookie: Annotated[
        str | None,
        Cookie(alias=CSRF_COOKIE_NAME),
    ] = None,
    csrf_header: Annotated[
        str | None,
        Header(alias="X-CSRF-Token"),
    ] = None,
) -> AuthResponse | JSONResponse:
    settings = _settings(request)
    if refresh_token is None or len(refresh_token) > 256:
        return _invalid_session_response(settings)

    submitted_csrf = _validate_double_submit_csrf(csrf_cookie, csrf_header)
    try:
        result = await rotate_refresh_session(
            session,
            refresh_token=refresh_token,
            csrf_token=submitted_csrf,
            settings=settings,
        )
    except CsrfValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed",
        ) from exc
    except (InactiveUserError, InvalidRefreshTokenError):
        return _invalid_session_response(settings)

    _set_auth_cookies(response, result, settings)
    return _auth_response(result)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign out",
    description="Revokes the current refresh session and removes its cookies.",
    responses={403: {"description": "CSRF validation failed"}},
)
async def logout(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    refresh_token: Annotated[
        str | None,
        Cookie(alias=REFRESH_COOKIE_NAME),
    ] = None,
    csrf_cookie: Annotated[
        str | None,
        Cookie(alias=CSRF_COOKIE_NAME),
    ] = None,
    csrf_header: Annotated[
        str | None,
        Header(alias="X-CSRF-Token"),
    ] = None,
) -> Response:
    settings = _settings(request)
    if refresh_token is not None and len(refresh_token) <= 256:
        submitted_csrf = _validate_double_submit_csrf(csrf_cookie, csrf_header)
        try:
            await revoke_refresh_session(
                session,
                refresh_token=refresh_token,
                csrf_token=submitted_csrf,
                settings=settings,
            )
        except CsrfValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF validation failed",
            ) from exc

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_auth_cookies(response, settings)
    return response


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get the current user",
    responses={
        401: {"description": "Missing, invalid, or revoked bearer token"},
        403: {"description": "The authenticated account is inactive"},
    },
)
async def me(current_user: CurrentUser, response: Response) -> UserResponse:
    _set_no_store_headers(response)
    return UserResponse.model_validate(current_user)
