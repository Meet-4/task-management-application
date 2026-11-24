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
from sqlalchemy import make_url, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.main import create_app
from app.models import Tag, Task

TEST_DATABASE_ENV = "TASK_API_TEST_DATABASE_URL"
BACKEND_DIR = Path(__file__).resolve().parents[2]
AUTH_PREFIX = "/api/v1/auth"
TAGS_PATH = "/api/v1/tags"
TASKS_PATH = "/api/v1/tasks"
VALID_PASSWORD = "correct horse battery staple"  # noqa: S105 - test fixture


def _require_test_database_url() -> str:
    database_url = os.getenv(TEST_DATABASE_ENV)
    if database_url is None:
        pytest.skip(f"set {TEST_DATABASE_ENV} to run PostgreSQL subtask and tag API tests")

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
        jwt_secret_key="subtag-integration-signing-secret-with-more-than-32-characters",
    )


async def _truncate_user_data(database_url: str) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE users CASCADE"))
    finally:
        await engine.dispose()


async def _stored_task_version(database_url: str, task_id: UUID) -> int | None:
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as database_session:
            version = await database_session.scalar(
                select(Task.version).where(Task.id == task_id)
            )
            return version
    finally:
        await engine.dispose()


async def _stored_tag_count(database_url: str, owner_id: UUID) -> int:
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as database_session:
            tags = list(
                (
                    await database_session.scalars(
                        select(Tag).where(Tag.owner_id == owner_id)
                    )
                ).all()
            )
            return len(tags)
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def subtag_database_url() -> Iterator[str]:
    database_url = _require_test_database_url()
    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    with patch.dict(os.environ, {"TASK_API_DATABASE_URL": database_url}):
        command.upgrade(alembic_config, "head")
    asyncio.run(_truncate_user_data(database_url))
    yield database_url
    asyncio.run(_truncate_user_data(database_url))


@pytest.fixture(autouse=True)
def isolated_subtag_rows(subtag_database_url: str) -> Iterator[None]:
    asyncio.run(_truncate_user_data(subtag_database_url))
    yield
    asyncio.run(_truncate_user_data(subtag_database_url))


@pytest.fixture
def subtag_client(subtag_database_url: str) -> Iterator[TestClient]:
    with TestClient(create_app(_test_settings(subtag_database_url))) as client:
        yield client


def _register(
    client: TestClient,
    *,
    email: str = "subtag-owner@example.com",
    display_name: str = "Subtag Owner",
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


def _task_etag(task_id: object, version: int) -> str:
    return f'"task:{task_id}:v{version}"'


def _create_task(
    client: TestClient,
    access_token: str,
    *,
    title: str = "Example task",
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
    title: str = "First step",
) -> tuple[dict[str, object], str]:
    response = client.post(
        f"{TASKS_PATH}/{task_id}/subtasks",
        headers=_headers(access_token, if_match=etag),
        json={"title": title},
    )
    assert response.status_code == 201, response.text
    return cast(dict[str, object], response.json()), response.headers["etag"]


def _create_tag(
    client: TestClient,
    access_token: str,
    *,
    name: str,
    color: str | None = None,
) -> tuple[int, dict[str, object]]:
    payload: dict[str, object] = {"name": name}
    if color is not None:
        payload["color"] = color
    response = client.post(TAGS_PATH, headers=_headers(access_token), json=payload)
    return response.status_code, (
        cast(dict[str, object], response.json()) if response.status_code != 409 else {}
    )


@pytest.mark.integration
def test_subtask_and_tag_routes_require_a_live_bearer_session(
    subtag_client: TestClient,
) -> None:
    task_id = uuid4()
    subtask_id = uuid4()
    tag_id = uuid4()

    assert subtag_client.get(f"{TAGS_PATH}").status_code == 401
    assert subtag_client.post(TAGS_PATH, json={"name": "No auth"}).status_code == 401
    assert subtag_client.get(f"{TAGS_PATH}/{tag_id}").status_code == 401
    assert subtag_client.patch(f"{TAGS_PATH}/{tag_id}", json={"name": "No auth"}).status_code == 401
    assert subtag_client.delete(f"{TAGS_PATH}/{tag_id}").status_code == 401
    assert subtag_client.get(f"{TASKS_PATH}/{task_id}/subtasks").status_code == 401
    assert (
        subtag_client.post(
            f"{TASKS_PATH}/{task_id}/subtasks", json={"title": "No auth"}
        ).status_code
        == 401
    )
    assert subtag_client.get(f"{TASKS_PATH}/{task_id}/tags").status_code == 401
    assert subtag_client.put(f"{TASKS_PATH}/{task_id}/tags/{tag_id}").status_code == 401
    assert subtag_client.delete(f"{TASKS_PATH}/{task_id}/tags/{tag_id}").status_code == 401
    assert subtag_client.delete(f"{TASKS_PATH}/{task_id}/subtasks/{subtask_id}").status_code == 401


@pytest.mark.integration
def test_subtask_crud_appends_positions_and_advances_task_version(
    subtag_client: TestClient,
    subtag_database_url: str,
) -> None:
    access_token, _ = _register(subtag_client)
    task, etag = _create_task(subtag_client, access_token)
    task_id = str(task["id"])

    first, etag = _create_subtask(
        subtag_client, access_token, task_id, etag, title="  Draft the release notes  "
    )
    assert first["title"] == "Draft the release notes"
    assert first["position"] == 0
    assert first["is_done"] is False
    assert first["task_id"] == task_id
    assert etag == _task_etag(task_id, 2)

    second, etag = _create_subtask(subtag_client, access_token, task_id, etag)
    assert second["position"] == 1
    assert etag == _task_etag(task_id, 3)

    listed = subtag_client.get(
        f"{TASKS_PATH}/{task_id}/subtasks", headers=_headers(access_token)
    )
    assert listed.status_code == 200
    items = cast(list[dict[str, object]], listed.json()["items"])
    assert [item["title"] for item in items] == ["Draft the release notes", "First step"]

    toggled = subtag_client.patch(
        f"{TASKS_PATH}/{task_id}/subtasks/{second['id']}",
        headers=_headers(access_token, if_match=etag),
        json={"is_done": True},
    )
    assert toggled.status_code == 200, toggled.text
    assert toggled.json()["is_done"] is True
    assert toggled.headers["etag"] == _task_etag(task_id, 4)

    renamed = subtag_client.patch(
        f"{TASKS_PATH}/{task_id}/subtasks/{first['id']}",
        headers=_headers(access_token, if_match=toggled.headers["etag"]),
        json={"position": 5, "title": "Rewrite the notes"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Rewrite the notes"
    assert renamed.json()["position"] == 5
    assert renamed.headers["etag"] == _task_etag(task_id, 5)

    deleted = subtag_client.delete(
        f"{TASKS_PATH}/{task_id}/subtasks/{first['id']}",
        headers=_headers(access_token, if_match=renamed.headers["etag"]),
    )
    assert deleted.status_code == 204
    assert deleted.headers["etag"] == _task_etag(task_id, 6)

    remaining = subtag_client.get(
        f"{TASKS_PATH}/{task_id}/subtasks", headers=_headers(access_token)
    )
    assert [item["id"] for item in remaining.json()["items"]] == [second["id"]]

    assert asyncio.run(_stored_task_version(subtag_database_url, UUID(task_id))) == 6


@pytest.mark.integration
def test_subtask_writes_require_a_valid_current_task_etag(
    subtag_client: TestClient,
) -> None:
    access_token, _ = _register(subtag_client)
    task, etag = _create_task(subtag_client, access_token)
    task_id = str(task["id"])
    subtask, _ = _create_subtask(subtag_client, access_token, task_id, etag)
    subtask_path = f"{TASKS_PATH}/{task_id}/subtasks/{subtask['id']}"

    missing = subtag_client.post(
        f"{TASKS_PATH}/{task_id}/subtasks",
        headers=_headers(access_token),
        json={"title": "No etag"},
    )
    assert missing.status_code == 428

    malformed = subtag_client.patch(
        subtask_path,
        headers=_headers(access_token, if_match="W/\"anything\""),
        json={"is_done": True},
    )
    assert malformed.status_code == 400

    wrong_task = subtag_client.patch(
        subtask_path,
        headers=_headers(access_token, if_match=_task_etag(uuid4(), 1)),
        json={"is_done": True},
    )
    assert wrong_task.status_code == 400

    stale = subtag_client.patch(
        subtask_path,
        headers=_headers(access_token, if_match=_task_etag(task_id, 99)),
        json={"is_done": True},
    )
    assert stale.status_code == 412
    assert stale.headers["etag"] == _task_etag(task_id, 2)

    missing_subtask = subtag_client.delete(
        f"{TASKS_PATH}/{task_id}/subtasks/{uuid4()}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 2)),
    )
    assert missing_subtask.status_code == 404


@pytest.mark.integration
def test_subtasks_and_task_tags_are_isolated_per_owner(
    subtag_client: TestClient,
) -> None:
    access_token, _ = _register(subtag_client)
    task, etag = _create_task(subtag_client, access_token)
    subtask, _ = _create_subtask(subtag_client, access_token, str(task["id"]), etag)

    other_token, _ = _register(
        subtag_client,
        email="subtag-other@example.com",
        display_name="Subtag Other",
    )
    other_task, _ = _create_task(subtag_client, other_token, title="Other owner task")
    victim_etag = _task_etag(task["id"], 2)

    assert (
        subtag_client.get(
            f"{TASKS_PATH}/{task['id']}/subtasks", headers=_headers(other_token)
        ).status_code
        == 404
    )
    assert (
        subtag_client.post(
            f"{TASKS_PATH}/{task['id']}/subtasks",
            headers=_headers(other_token, if_match=victim_etag),
            json={"title": "Hijack"},
        ).status_code
        == 404
    )
    assert (
        subtag_client.patch(
            f"{TASKS_PATH}/{task['id']}/subtasks/{subtask['id']}",
            headers=_headers(other_token, if_match=victim_etag),
            json={"is_done": True},
        ).status_code
        == 404
    )
    assert (
        subtag_client.delete(
            f"{TASKS_PATH}/{task['id']}/subtasks/{subtask['id']}",
            headers=_headers(other_token, if_match=victim_etag),
        ).status_code
        == 404
    )
    assert (
        subtag_client.get(
            f"{TASKS_PATH}/{other_task['id']}/tags", headers=_headers(access_token)
        ).status_code
        == 404
    )


@pytest.mark.integration
def test_tag_crud_normalizes_fields_and_rejects_duplicates(
    subtag_client: TestClient,
    subtag_database_url: str,
) -> None:
    access_token, owner_id = _register(subtag_client)

    status_code, urgent = _create_tag(subtag_client, access_token, name="  Urgent  ")
    assert status_code == 201
    assert urgent["name"] == "Urgent"
    assert urgent["color"] == "#64748b"
    assert UUID(str(urgent["owner_id"])) == owner_id

    duplicate = _create_tag(subtag_client, access_token, name="Urgent")
    assert duplicate[0] == 409

    status_code, focus = _create_tag(
        subtag_client, access_token, name="Focus", color="#AB12CD"
    )
    assert status_code == 201
    assert focus["color"] == "#ab12cd"

    listed = subtag_client.get(TAGS_PATH, headers=_headers(access_token))
    assert listed.status_code == 200
    names = [item["name"] for item in listed.json()["items"]]
    assert names == ["Focus", "Urgent"]

    single = subtag_client.get(f"{TAGS_PATH}/{focus['id']}", headers=_headers(access_token))
    assert single.status_code == 200
    assert single.json()["name"] == "Focus"

    renamed = subtag_client.patch(
        f"{TAGS_PATH}/{focus['id']}",
        headers=_headers(access_token),
        json={"name": "Deep focus"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Deep focus"
    assert renamed.json()["color"] == "#ab12cd"

    conflict = subtag_client.patch(
        f"{TAGS_PATH}/{focus['id']}",
        headers=_headers(access_token),
        json={"name": "Urgent"},
    )
    assert conflict.status_code == 409

    other_token, _ = _register(
        subtag_client,
        email="tag-other@example.com",
        display_name="Tag Other",
    )
    assert (
        subtag_client.patch(
            f"{TAGS_PATH}/{focus['id']}",
            headers=_headers(other_token),
            json={"name": "Stolen"},
        ).status_code
        == 404
    )
    assert (
        subtag_client.delete(
            f"{TAGS_PATH}/{focus['id']}", headers=_headers(other_token)
        ).status_code
        == 404
    )

    deleted = subtag_client.delete(
        f"{TAGS_PATH}/{focus['id']}", headers=_headers(access_token)
    )
    assert deleted.status_code == 204
    assert (
        subtag_client.get(f"{TAGS_PATH}/{focus['id']}", headers=_headers(access_token)).status_code
        == 404
    )
    assert asyncio.run(_stored_tag_count(subtag_database_url, owner_id)) == 1


@pytest.mark.integration
def test_task_tag_attachment_and_detachment_advance_the_task_version(
    subtag_client: TestClient,
    subtag_database_url: str,
) -> None:
    access_token, _ = _register(subtag_client)
    task, etag = _create_task(subtag_client, access_token)
    task_id = str(task["id"])
    _, urgent = _create_tag(subtag_client, access_token, name="Urgent", color="#dc2626")
    _, focus = _create_tag(subtag_client, access_token, name="Focus")

    attached = subtag_client.put(
        f"{TASKS_PATH}/{task_id}/tags/{urgent['id']}",
        headers=_headers(access_token, if_match=etag),
    )
    assert attached.status_code == 200, attached.text
    assert attached.json()["name"] == "Urgent"
    assert attached.headers["etag"] == _task_etag(task_id, 2)

    idempotent = subtag_client.put(
        f"{TASKS_PATH}/{task_id}/tags/{urgent['id']}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 2)),
    )
    assert idempotent.status_code == 200
    assert idempotent.headers["etag"] == _task_etag(task_id, 2)

    second = subtag_client.put(
        f"{TASKS_PATH}/{task_id}/tags/{focus['id']}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 2)),
    )
    assert second.status_code == 200
    assert second.headers["etag"] == _task_etag(task_id, 3)

    listed = subtag_client.get(f"{TASKS_PATH}/{task_id}/tags", headers=_headers(access_token))
    assert listed.status_code == 200
    assert [item["name"] for item in listed.json()["items"]] == ["Focus", "Urgent"]

    detached = subtag_client.delete(
        f"{TASKS_PATH}/{task_id}/tags/{urgent['id']}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 3)),
    )
    assert detached.status_code == 204
    assert detached.headers["etag"] == _task_etag(task_id, 4)

    missing_detach = subtag_client.delete(
        f"{TASKS_PATH}/{task_id}/tags/{urgent['id']}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 4)),
    )
    assert missing_detach.status_code == 404

    missing_tag = subtag_client.put(
        f"{TASKS_PATH}/{task_id}/tags/{uuid4()}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 4)),
    )
    assert missing_tag.status_code == 404

    stale = subtag_client.put(
        f"{TASKS_PATH}/{task_id}/tags/{urgent['id']}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 99)),
    )
    assert stale.status_code == 412
    assert stale.headers["etag"] == _task_etag(task_id, 4)

    other_token, other_owner_id = _register(
        subtag_client,
        email="attach-other@example.com",
        display_name="Attach Other",
    )
    _, foreign = _create_tag(subtag_client, other_token, name="Foreign")
    assert UUID(str(foreign["owner_id"])) == other_owner_id
    cross_owner = subtag_client.put(
        f"{TASKS_PATH}/{task_id}/tags/{foreign['id']}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 4)),
    )
    assert cross_owner.status_code == 404

    assert asyncio.run(_stored_task_version(subtag_database_url, UUID(task_id))) == 4


@pytest.mark.integration
def test_subtask_and_tag_payloads_are_validated(
    subtag_client: TestClient,
) -> None:
    access_token, _ = _register(subtag_client)
    task, etag = _create_task(subtag_client, access_token)
    task_id = str(task["id"])
    subtask, subtask_etag = _create_subtask(subtag_client, access_token, task_id, etag)

    invalid_subtasks: tuple[dict[str, object], ...] = (
        {"title": "   "},
        {"title": "x" * 201},
        {"title": "Valid", "position": -1},
        {"title": "Valid", "unexpected": True},
        {},
    )
    for payload in invalid_subtasks:
        response = subtag_client.post(
            f"{TASKS_PATH}/{task_id}/subtasks",
            headers=_headers(access_token, if_match=subtask_etag),
            json=payload,
        )
        assert response.status_code == 422, response.text

    invalid_updates: tuple[dict[str, object], ...] = (
        {},
        {"title": None},
        {"position": -5},
        {"is_done": "maybe"},
    )
    for payload in invalid_updates:
        response = subtag_client.patch(
            f"{TASKS_PATH}/{task_id}/subtasks/{subtask['id']}",
            headers=_headers(access_token, if_match=subtask_etag),
            json=payload,
        )
        assert response.status_code == 422, response.text

    invalid_tags: tuple[dict[str, object], ...] = (
        {"name": "   "},
        {"name": "x" * 51},
        {"name": "Valid", "color": "#12CD"},
        {"name": "Valid", "color": "red"},
        {},
    )
    for payload in invalid_tags:
        response = subtag_client.post(TAGS_PATH, headers=_headers(access_token), json=payload)
        assert response.status_code == 422, response.text
