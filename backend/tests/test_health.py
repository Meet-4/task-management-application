from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.main import create_app


def test_liveness_endpoint(test_settings: Settings) -> None:
    with TestClient(create_app(test_settings)) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_endpoint_checks_database(test_settings: Settings) -> None:
    application = create_app(test_settings)

    with TestClient(application) as client:
        connection = AsyncMock()
        connection_context = AsyncMock()
        connection_context.__aenter__.return_value = connection
        engine = MagicMock()
        engine.connect.return_value = connection_context
        application.state.db_engine = engine

        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}
    connection.execute.assert_awaited_once()


def test_readiness_endpoint_handles_database_failure(test_settings: Settings) -> None:
    application = create_app(test_settings)

    with TestClient(application) as client:
        connection_context = AsyncMock()
        connection_context.__aenter__.side_effect = SQLAlchemyError("database unavailable")
        engine = MagicMock()
        engine.connect.return_value = connection_context
        application.state.db_engine = engine

        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database is unavailable"}


def test_openapi_exposes_health_endpoints(test_settings: Settings) -> None:
    with TestClient(create_app(test_settings)) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/health/live" in response.json()["paths"]
    assert "/health/ready" in response.json()["paths"]


def test_api_documentation_can_be_disabled(test_settings: Settings) -> None:
    settings = test_settings.model_copy(update={"api_docs_enabled": False})

    with TestClient(create_app(settings)) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 404
