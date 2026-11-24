from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import create_db_engine, create_session_factory
from app.middleware.auth_rate_limit import AuthRateLimitMiddleware
from app.services.email import Mailer, SmtpMailer


def create_app(settings: Settings | None = None, *, mailer: Mailer | None = None) -> FastAPI:
    application_settings = settings or get_settings()
    configure_logging(application_settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine = create_db_engine(application_settings)
        application.state.db_engine = engine
        application.state.db_session_factory = create_session_factory(engine)

        try:
            yield
        finally:
            await engine.dispose()

    docs_url = "/docs" if application_settings.api_docs_enabled else None
    redoc_url = "/redoc" if application_settings.api_docs_enabled else None
    openapi_url = "/openapi.json" if application_settings.api_docs_enabled else None

    application = FastAPI(
        title=application_settings.app_name,
        version="0.1.0",
        description="REST API for securely managing personal tasks.",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )
    application.state.settings = application_settings
    application.state.mailer = mailer or SmtpMailer(application_settings)

    application.add_middleware(
        AuthRateLimitMiddleware,
        enabled=application_settings.auth_rate_limit_enabled,
        login_requests=application_settings.auth_rate_limit_login_requests,
        login_window_seconds=application_settings.auth_rate_limit_login_window_seconds,
        register_requests=application_settings.auth_rate_limit_register_requests,
        register_window_seconds=application_settings.auth_rate_limit_register_window_seconds,
        forgot_password_requests=application_settings.auth_rate_limit_forgot_password_requests,
        forgot_password_window_seconds=(
            application_settings.auth_rate_limit_forgot_password_window_seconds
        ),
        max_keys=application_settings.auth_rate_limit_max_keys,
    )

    if application_settings.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=application_settings.cors_origins,
            allow_credentials=True,
            allow_methods=["DELETE", "GET", "OPTIONS", "PATCH", "POST"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "If-Match",
                "X-CSRF-Token",
                "X-Request-ID",
            ],
            expose_headers=["ETag", "Location", "Retry-After"],
        )

    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=application_settings.trusted_hosts,
    )
    application.include_router(api_router)

    return application


app = create_app()
