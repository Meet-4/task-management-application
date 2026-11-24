from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from pathlib import Path
from typing import cast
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
SUBTASKS_PATH = "/api/v1/subtasks"
TAGS_PATH = "/api/v1/tags"
TASKS_PATH = "/api/v1/tasks"
VALID_PASSWORD = "correct horse battery staple"  # noqa: S105 - test fixture


def _require_test_database_url() -> str:
    database_url = os.getenv(TEST_DATABASE_ENV)
    if database_url is None:
        pytest.skip(f"set {TEST_DATABASE_ENV} to run PostgreSQL edge-path tests")

    parsed_url = make_url(database_url)
    if parsed_url.get_backend_name() != "postgresql":
        pytest.fail(f"{TEST_DATABASE_ENV} must use PostgreSQL")
    if not (parsed_url.database or "").endswith("_test"):
        pytest.fail(f"{TEST_DATABASE_ENV} database name must end with '_test'")
    return database_url


def _test_settings(database_url: str) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        jwt_secret_key="edge-path-integration-signing-secret-with-more-than-32-characters",
    )


async def _truncate_user_data(database_url: str) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE users CASCADE"))
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def edge_database_url() -> Iterator[str]:
    database_url = _require_test_database_url()
    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    with patch.dict(os.environ, {"TASK_API_DATABASE_URL": database_url}):
        command.upgrade(alembic_config, "head")
    asyncio.run(_truncate_user_data(database_url))
    yield database_url
    asyncio.run(_truncate_user_data(database_url))


@pytest.fixture(autouse=True)
def isolated_edge_rows(edge_database_url: str) -> Iterator[None]:
    asyncio.run(_truncate_user_data(edge_database_url))
    yield
    asyncio.run(_truncate_user_data(edge_database_url))


@pytest.fixture
def edge_client(edge_database_url: str) -> Iterator[TestClient]:
    with TestClient(create_app(_test_settings(edge_database_url))) as client:
        yield client


def _register(
    client: TestClient,
    *,
    email: str = "edge-owner@example.com",
    display_name: str = "Edge Owner",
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
    title: str = "Edge task",
) -> tuple[dict[str, object], str]:
    response = client.post(TASKS_PATH, headers=_headers(access_token), json={"title": title})
    assert response.status_code == 201, response.text
    body = cast(dict[str, object], response.json())
    return body, response.headers["etag"]


def _create_subtask(
    client: TestClient,
    access_token: str,
    task_id: str,
    etag: str,
    *,
    title: str = "Edge step",
) -> tuple[dict[str, object], str]:
    response = client.post(
        f"{TASKS_PATH}/{task_id}/subtasks",
        headers=_headers(access_token, if_match=etag),
        json={"title": title},
    )
    assert response.status_code == 201, response.text
    return cast(dict[str, object], response.json()), response.headers["etag"]


def _task_etag(task_id: object, version: int) -> str:
    return f'"task:{task_id}:v{version}"'


@pytest.mark.integration
def test_subtask_operations_on_missing_task_return_404(edge_client: TestClient) -> None:
    access_token, _ = _register(edge_client)
    missing = str(uuid4())
    stale_etag = _task_etag(missing, 1)

    list_response = edge_client.get(
        f"{TASKS_PATH}/{missing}/subtasks", headers=_headers(access_token)
    )
    assert list_response.status_code == 404

    create_response = edge_client.post(
        f"{TASKS_PATH}/{missing}/subtasks",
        headers=_headers(access_token, if_match=stale_etag),
        json={"title": "Never created"},
    )
    assert create_response.status_code == 404

    update_response = edge_client.patch(
        f"{TASKS_PATH}/{missing}/subtasks/{uuid4()}",
        headers=_headers(access_token, if_match=stale_etag),
        json={"is_done": True},
    )
    assert update_response.status_code == 404

    delete_response = edge_client.delete(
        f"{TASKS_PATH}/{missing}/subtasks/{uuid4()}",
        headers=_headers(access_token, if_match=stale_etag),
    )
    assert delete_response.status_code == 404


@pytest.mark.integration
def test_subtask_updates_and_deletes_reject_unknown_entry(edge_client: TestClient) -> None:
    access_token, _ = _register(edge_client)
    task, etag = _create_task(edge_client, access_token)
    task_id = str(task["id"])

    update_response = edge_client.patch(
        f"{TASKS_PATH}/{task_id}/subtasks/{uuid4()}",
        headers=_headers(access_token, if_match=etag),
        json={"is_done": True},
    )
    assert update_response.status_code == 404

    delete_response = edge_client.delete(
        f"{TASKS_PATH}/{task_id}/subtasks/{uuid4()}",
        headers=_headers(access_token, if_match=etag),
    )
    assert delete_response.status_code == 404


@pytest.mark.integration
def test_subtask_writes_conflict_on_stale_task_etag(edge_client: TestClient) -> None:
    access_token, _ = _register(edge_client)
    task, etag_v1 = _create_task(edge_client, access_token)
    task_id = str(task["id"])
    first, etag_v2 = _create_subtask(edge_client, access_token, task_id, etag_v1)
    second, _ = _create_subtask(edge_client, access_token, task_id, etag_v2)

    stale = _task_etag(task_id, 2)
    update_response = edge_client.patch(
        f"{TASKS_PATH}/{task_id}/subtasks/{first['id']}",
        headers=_headers(access_token, if_match=stale),
        json={"is_done": True},
    )
    assert update_response.status_code == 412, update_response.text

    delete_response = edge_client.delete(
        f"{TASKS_PATH}/{task_id}/subtasks/{second['id']}",
        headers=_headers(access_token, if_match=stale),
    )
    assert delete_response.status_code == 412


@pytest.mark.integration
def test_completing_every_subtask_marks_parent_done_and_untoggle_keeps_it(
    edge_client: TestClient,
) -> None:
    access_token, _ = _register(edge_client)
    task, etag_v1 = _create_task(edge_client, access_token)
    task_id = str(task["id"])
    first, etag_v2 = _create_subtask(edge_client, access_token, task_id, etag_v1)
    second, etag_v3 = _create_subtask(edge_client, access_token, task_id, etag_v2)

    first_done = edge_client.patch(
        f"{TASKS_PATH}/{task_id}/subtasks/{first['id']}",
        headers=_headers(access_token, if_match=etag_v3),
        json={"is_done": True},
    )
    assert first_done.status_code == 200, first_done.text
    etag_v4 = first_done.headers["etag"]

    second_done = edge_client.patch(
        f"{TASKS_PATH}/{task_id}/subtasks/{second['id']}",
        headers=_headers(access_token, if_match=etag_v4),
        json={"is_done": True},
    )
    assert second_done.status_code == 200, second_done.text
    etag_v5 = second_done.headers["etag"]

    detail = edge_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token))
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "done"

    reopened = edge_client.patch(
        f"{TASKS_PATH}/{task_id}/subtasks/{first['id']}",
        headers=_headers(access_token, if_match=etag_v5),
        json={"is_done": False},
    )
    assert reopened.status_code == 200, reopened.text

    detail_after = edge_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token))
    assert detail_after.status_code == 200, detail_after.text
    assert detail_after.json()["status"] == "done"


@pytest.mark.integration
def test_tag_read_update_and_delete_reject_unknown_tag(edge_client: TestClient) -> None:
    access_token, _ = _register(edge_client)
    missing = str(uuid4())

    read_response = edge_client.get(f"{TAGS_PATH}/{missing}", headers=_headers(access_token))
    assert read_response.status_code == 404

    update_response = edge_client.patch(
        f"{TAGS_PATH}/{missing}",
        headers=_headers(access_token),
        json={"name": "Renamed"},
    )
    assert update_response.status_code == 404

    delete_response = edge_client.delete(f"{TAGS_PATH}/{missing}", headers=_headers(access_token))
    assert delete_response.status_code == 404


@pytest.mark.integration
def test_attach_and_detach_reject_unknown_or_foreign_links(
    edge_client: TestClient,
) -> None:
    access_token, _ = _register(edge_client)
    task, etag = _create_task(edge_client, access_token)
    task_id = str(task["id"])

    unknown_tag = edge_client.put(
        f"{TASKS_PATH}/{task_id}/tags/{uuid4()}",
        headers=_headers(access_token, if_match=etag),
    )
    assert unknown_tag.status_code == 404

    created = edge_client.post(
        TAGS_PATH,
        headers=_headers(access_token),
        json={"name": "orphan", "color": "#0ea5e9"},
    )
    assert created.status_code == 201, created.text
    orphan_id = cast(dict[str, object], created.json())["id"]

    detach_missing = edge_client.delete(
        f"{TASKS_PATH}/{task_id}/tags/{orphan_id}",
        headers=_headers(access_token, if_match=etag),
    )
    assert detach_missing.status_code == 404

    attached = edge_client.put(
        f"{TASKS_PATH}/{task_id}/tags/{orphan_id}",
        headers=_headers(access_token, if_match=etag),
    )
    assert attached.status_code == 200, attached.text
    etag_after_attach = attached.headers["etag"]

    detach_response = edge_client.delete(
        f"{TASKS_PATH}/{task_id}/tags/{orphan_id}",
        headers=_headers(access_token, if_match=etag_after_attach),
    )
    assert detach_response.status_code == 204

    tag_delete = edge_client.delete(
        f"{TAGS_PATH}/{orphan_id}", headers=_headers(access_token)
    )
    assert tag_delete.status_code == 204

    task_detail = edge_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token))
    assert task_detail.status_code == 200, task_detail.text


@pytest.mark.integration
def test_listing_a_tasks_tags_round_trips_through_attach(edge_client: TestClient) -> None:
    access_token, _ = _register(edge_client)
    task, etag = _create_task(edge_client, access_token)
    task_id = str(task["id"])

    created = edge_client.post(
        TAGS_PATH,
        headers=_headers(access_token),
        json={"name": "visible", "color": "#16a34a"},
    )
    assert created.status_code == 201, created.text
    tag_id = cast(dict[str, object], created.json())["id"]

    empty_before = edge_client.get(
        f"{TASKS_PATH}/{task_id}/tags", headers=_headers(access_token)
    )
    assert empty_before.status_code == 200, empty_before.text
    assert cast(dict[str, object], empty_before.json())["items"] == []

    attached = edge_client.put(
        f"{TASKS_PATH}/{task_id}/tags/{tag_id}",
        headers=_headers(access_token, if_match=etag),
    )
    assert attached.status_code == 200, attached.text
    etag_after_attach = attached.headers["etag"]

    populated = edge_client.get(
        f"{TASKS_PATH}/{task_id}/tags", headers=_headers(access_token)
    )
    assert populated.status_code == 200, populated.text
    body = cast(dict[str, object], populated.json())
    items = cast(list[dict[str, object]], body["items"])
    assert [cast(str, item["id"]) for item in items] == [tag_id]

    detach = edge_client.delete(
        f"{TASKS_PATH}/{task_id}/tags/{tag_id}",
        headers=_headers(access_token, if_match=etag_after_attach),
    )
    assert detach.status_code == 204

    empty_after = edge_client.get(
        f"{TASKS_PATH}/{task_id}/tags", headers=_headers(access_token)
    )
    assert empty_after.status_code == 200, empty_after.text
    assert cast(dict[str, object], empty_after.json())["items"] == []
