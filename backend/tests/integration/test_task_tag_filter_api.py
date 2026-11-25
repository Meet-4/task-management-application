from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings
from app.main import create_app

TEST_DATABASE_ENV = "TASK_API_TEST_DATABASE_URL"
BACKEND_DIR = Path(__file__).resolve().parents[2]
AUTH_PREFIX = "/api/v1/auth"
TAGS_PATH = "/api/v1/tags"
TASKS_PATH = "/api/v1/tasks"
VALID_PASSWORD = "correct horse battery staple"  # noqa: S105 - test fixture


def _require_test_database_url() -> str:
    database_url = os.getenv(TEST_DATABASE_ENV)
    if database_url is None:
        pytest.skip(f"set {TEST_DATABASE_ENV} to run PostgreSQL tag filter API tests")

    parsed_url = make_url(database_url)
    database_name = parsed_url.database or ""
    if parsed_url.get_backend_name() != "postgresql":
        pytest.fail(f"{TEST_DATABASE_ENV} must use PostgreSQL")
    if not database_name.endswith("_test"):
        pytest.fail(f"{TEST_DATABASE_ENV} database name must end with '_test'")
    return database_url


def _test_settings(database_url: str) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        jwt_secret_key="tagfilter-integration-signing-secret-with-more-than-32-characters",
    )


async def _truncate_user_data(database_url: str) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE users CASCADE"))
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def tagfilter_database_url() -> Iterator[str]:
    database_url = _require_test_database_url()
    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    with patch.dict(os.environ, {"TASK_API_DATABASE_URL": database_url}):
        command.upgrade(alembic_config, "head")
    asyncio.run(_truncate_user_data(database_url))
    yield database_url
    asyncio.run(_truncate_user_data(database_url))


@pytest.fixture(autouse=True)
def isolated_tagfilter_rows(tagfilter_database_url: str) -> Iterator[None]:
    asyncio.run(_truncate_user_data(tagfilter_database_url))
    yield
    asyncio.run(_truncate_user_data(tagfilter_database_url))


@pytest.fixture
def tagfilter_client(tagfilter_database_url: str) -> Iterator[TestClient]:
    with TestClient(create_app(_test_settings(tagfilter_database_url))) as client:
        yield client


def _register(
    client: TestClient,
    *,
    email: str,
    display_name: str,
) -> tuple[str, UUID]:
    response = client.post(
        f"{AUTH_PREFIX}/register",
        json={"email": email, "display_name": display_name, "password": VALID_PASSWORD},
    )
    assert response.status_code == 201, response.text
    body = cast(dict[str, object], response.json())
    user = cast(dict[str, object], body["user"])
    return str(body["access_token"]), UUID(str(user["id"]))


def _headers(access_token: str, *, if_match: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {access_token}"}
    if if_match is not None:
        headers["If-Match"] = if_match
    return headers


def _create_task(
    client: TestClient,
    access_token: str,
    *,
    title: str,
) -> tuple[dict[str, object], str]:
    response = client.post(TASKS_PATH, headers=_headers(access_token), json={"title": title})
    assert response.status_code == 201, response.text
    body = cast(dict[str, object], response.json())
    return body, response.headers["etag"]


def _create_tag(
    client: TestClient,
    access_token: str,
    *,
    name: str,
) -> dict[str, object]:
    response = client.post(TAGS_PATH, headers=_headers(access_token), json={"name": name})
    assert response.status_code == 201, response.text
    return cast(dict[str, object], response.json())


def _attach_tag(
    client: TestClient,
    access_token: str,
    *,
    task_id: str,
    tag_id: str,
    etag: str,
) -> str:
    response = client.put(
        f"{TASKS_PATH}/{task_id}/tags/{tag_id}",
        headers=_headers(access_token, if_match=etag),
    )
    assert response.status_code == 200, response.text
    return response.headers["etag"]


def _list_titles(
    client: TestClient,
    access_token: str,
    *,
    params: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = client.get(TASKS_PATH, headers=_headers(access_token), params=params)
    assert response.status_code == 200, response.text
    body = cast(dict[str, Any], response.json())
    return {
        "titles": [str(item["title"]) for item in cast(list[dict[str, object]], body["items"])],
        "total": int(body["total"]),
    }


@pytest.mark.integration
def test_tag_filter_returns_only_tasks_carrying_that_tag(
    tagfilter_client: TestClient,
) -> None:
    access_token, _ = _register(
        tagfilter_client,
        email="tagfilter-owner@example.com",
        display_name="Tagfilter Owner",
    )
    urgent = _create_tag(tagfilter_client, access_token, name="Urgent")
    focus = _create_tag(tagfilter_client, access_token, name="Focus")

    ship, ship_etag = _create_task(tagfilter_client, access_token, title="Ship the release")
    review, review_etag = _create_task(tagfilter_client, access_token, title="Review the release")
    _create_task(tagfilter_client, access_token, title="Unrelated chore")

    ship_etag = _attach_tag(
        tagfilter_client,
        access_token,
        task_id=str(ship["id"]),
        tag_id=str(urgent["id"]),
        etag=ship_etag,
    )
    ship_etag = _attach_tag(
        tagfilter_client,
        access_token,
        task_id=str(ship["id"]),
        tag_id=str(focus["id"]),
        etag=ship_etag,
    )
    _attach_tag(
        tagfilter_client,
        access_token,
        task_id=str(review["id"]),
        tag_id=str(urgent["id"]),
        etag=review_etag,
    )

    urgent_view = _list_titles(
        tagfilter_client,
        access_token,
        params={"tag_id": str(urgent["id"])},
    )
    assert sorted(urgent_view["titles"]) == ["Review the release", "Ship the release"]
    assert urgent_view["total"] == 2

    focus_view = _list_titles(
        tagfilter_client,
        access_token,
        params={"tag_id": str(focus["id"])},
    )
    assert focus_view["titles"] == ["Ship the release"]
    assert focus_view["total"] == 1

    # The tag filter composes with the other query parameters.
    combined = _list_titles(
        tagfilter_client,
        access_token,
        params={"tag_id": str(focus["id"]), "search": "ship"},
    )
    assert combined["titles"] == ["Ship the release"]

    # A task listed under both tags still counts once per list.
    unfiltered = _list_titles(tagfilter_client, access_token)
    assert unfiltered["total"] == 3


@pytest.mark.integration
def test_tag_filter_is_owner_scoped(
    tagfilter_client: TestClient,
) -> None:
    alice_token, _ = _register(
        tagfilter_client,
        email="alice-filter@example.com",
        display_name="Alice Filter",
    )
    bob_token, _ = _register(
        tagfilter_client,
        email="bob-filter@example.com",
        display_name="Bob Filter",
    )

    alice_tag = _create_tag(tagfilter_client, alice_token, name="Alice work")
    bob_tag = _create_tag(tagfilter_client, bob_token, name="Bob work")

    alice_task, alice_etag = _create_task(tagfilter_client, alice_token, title="Alice task")
    _attach_tag(
        tagfilter_client,
        alice_token,
        task_id=str(alice_task["id"]),
        tag_id=str(alice_tag["id"]),
        etag=alice_etag,
    )
    bob_task, bob_etag = _create_task(tagfilter_client, bob_token, title="Bob task")
    _attach_tag(
        tagfilter_client,
        bob_token,
        task_id=str(bob_task["id"]),
        tag_id=str(bob_tag["id"]),
        etag=bob_etag,
    )

    # Filtering by a foreign tag id yields an empty result, not an error.
    foreign_view = _list_titles(
        tagfilter_client,
        alice_token,
        params={"tag_id": str(bob_tag["id"])},
    )
    assert foreign_view["titles"] == []
    assert foreign_view["total"] == 0

    own_view = _list_titles(
        tagfilter_client,
        alice_token,
        params={"tag_id": str(alice_tag["id"])},
    )
    assert own_view["titles"] == ["Alice task"]

    reverse_foreign = _list_titles(
        tagfilter_client,
        bob_token,
        params={"tag_id": str(alice_tag["id"])},
    )
    assert reverse_foreign["titles"] == []
    assert reverse_foreign["total"] == 0


@pytest.mark.integration
def test_tag_filter_with_unknown_tag_id_returns_an_empty_list(
    tagfilter_client: TestClient,
) -> None:
    access_token, _ = _register(
        tagfilter_client,
        email="unknown-tag@example.com",
        display_name="Unknown Tag",
    )
    _create_task(tagfilter_client, access_token, title="Any task")

    unknown_view = _list_titles(
        tagfilter_client,
        access_token,
        params={"tag_id": str(uuid4())},
    )
    assert unknown_view["titles"] == []
    assert unknown_view["total"] == 0


@pytest.mark.integration
def test_tag_filter_rejects_malformed_tag_ids(
    tagfilter_client: TestClient,
) -> None:
    access_token, _ = _register(
        tagfilter_client,
        email="bad-tag@example.com",
        display_name="Bad Tag",
    )
    response = tagfilter_client.get(
        TASKS_PATH,
        headers=_headers(access_token),
        params={"tag_id": "not-a-uuid"},
    )
    assert response.status_code == 422, response.text
