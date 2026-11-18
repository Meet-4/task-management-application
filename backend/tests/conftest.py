import pytest

from app.core.config import Settings


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url="postgresql+asyncpg://task_app:task_app@localhost:5432/task_management_test",
        jwt_secret_key="test-secret-that-is-long-enough-for-local-tests",
    )
