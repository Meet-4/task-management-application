from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from typing import Any, cast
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
from app.models import Task
from app.services.email import DueTodayDigestTask, build_due_today_digest

TEST_DATABASE_ENV = "TASK_API_TEST_DATABASE_URL"
BACKEND_DIR = Path(__file__).resolve().parents[2]
AUTH_PREFIX = "/api/v1/auth"
TASKS_PATH = "/api/v1/tasks"
VALID_PASSWORD = "correct horse battery staple"  # noqa: S105 - test fixture


@dataclass(frozen=True, slots=True)
class StoredTask:
    id: UUID
    owner_id: UUID
    title: str
    description: str | None
    version: int


@dataclass(frozen=True, slots=True)
class CapturedDigest:
    recipient: str
    display_name: str
    subject: str
    content: str
    tasks: list[DueTodayDigestTask]


class CapturingDigestMailer:
    """Stand-in mailer that records due-today digests instead of sending."""

    def __init__(self) -> None:
        self.digests: list[CapturedDigest] = []

    async def send_password_reset(
        self,
        *,
        recipient: str,
        reset_token: str,
        expires_minutes: int,
    ) -> None:
        del recipient, reset_token, expires_minutes
        raise RuntimeError("password reset mail is not expected in task tests")

    async def send_due_today_digest(
        self,
        *,
        recipient: str,
        display_name: str,
        tasks: list[DueTodayDigestTask],
    ) -> None:
        subject, content = build_due_today_digest(display_name=display_name, tasks=tasks)
        self.digests.append(
            CapturedDigest(
                recipient=recipient,
                display_name=display_name,
                subject=subject,
                content=content,
                tasks=tasks,
            )
        )

    async def send_task_assignment(
        self,
        *,
        recipient: str,
        owner_display_name: str,
        task_id: str,
        task_title: str,
    ) -> None:
        """Unused by digest tests; satisfies the Mailer protocol."""



async def _backdate_deletion(database_url: str, task_id: UUID, *, minutes: int) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    UPDATE tasks
                    SET deleted_at = deleted_at - make_interval(mins => :minutes)
                    WHERE id = :task_id
                    """
                ),
                {"task_id": task_id, "minutes": minutes},
            )
    finally:
        await engine.dispose()


def _require_test_database_url() -> str:
    database_url = os.getenv(TEST_DATABASE_ENV)
    if database_url is None:
        pytest.skip(f"set {TEST_DATABASE_ENV} to run PostgreSQL task API tests")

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
        jwt_secret_key="task-api-integration-signing-secret-with-more-than-32-characters",
    )


async def _truncate_user_data(database_url: str) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE users CASCADE"))
    finally:
        await engine.dispose()


async def _stored_task(database_url: str, task_id: UUID) -> StoredTask | None:
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as database_session:
            task = await database_session.scalar(select(Task).where(Task.id == task_id))
            if task is None:
                return None
            return StoredTask(
                id=task.id,
                owner_id=task.owner_id,
                title=task.title,
                description=task.description,
                version=task.version,
            )
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def task_database_url() -> Iterator[str]:
    database_url = _require_test_database_url()
    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    with patch.dict(os.environ, {"TASK_API_DATABASE_URL": database_url}):
        command.upgrade(alembic_config, "head")
    asyncio.run(_truncate_user_data(database_url))
    yield database_url
    asyncio.run(_truncate_user_data(database_url))


@pytest.fixture(autouse=True)
def isolated_task_rows(task_database_url: str) -> Iterator[None]:
    asyncio.run(_truncate_user_data(task_database_url))
    yield
    asyncio.run(_truncate_user_data(task_database_url))


@pytest.fixture
def task_client(task_database_url: str) -> Iterator[TestClient]:
    with TestClient(create_app(_test_settings(task_database_url))) as client:
        yield client


def _register(
    client: TestClient,
    *,
    email: str = "task-owner@example.com",
    display_name: str = "Task Owner",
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
    description: str | None = None,
    status_value: str | None = None,
    priority: str | None = None,
    recurrence: str | None = None,
    due_at: str | None = None,
    remind_me: bool | None = None,
) -> tuple[dict[str, object], str]:
    request: dict[str, object] = {"title": title}
    if description is not None:
        request["description"] = description
    if status_value is not None:
        request["status"] = status_value
    if priority is not None:
        request["priority"] = priority
    if recurrence is not None:
        request["recurrence"] = recurrence
    if due_at is not None:
        request["due_at"] = due_at
    if remind_me is not None:
        request["remind_me"] = remind_me

    response = client.post(TASKS_PATH, headers=_headers(access_token), json=request)
    assert response.status_code == 201, response.text
    body = cast(dict[str, object], response.json())
    etag = response.headers["etag"]
    assert body["etag"] == etag
    assert etag == _task_etag(body["id"], int(str(body["version"])))
    return body, etag


def _list_payload(
    client: TestClient,
    access_token: str,
    *,
    params: Mapping[str, str | int] | None = None,
) -> dict[str, object]:
    response = client.get(TASKS_PATH, headers=_headers(access_token), params=params)
    assert response.status_code == 200, response.text
    body = cast(dict[str, object], response.json())
    for item in cast(list[dict[str, object]], body["items"]):
        assert item["etag"] == _task_etag(item["id"], int(str(item["version"])))
    return body


@pytest.mark.integration
def test_task_routes_require_a_live_bearer_session(task_client: TestClient) -> None:
    task_id = uuid4()
    assert task_client.get(TASKS_PATH).status_code == 401
    assert task_client.post(TASKS_PATH, json={"title": "No auth"}).status_code == 401
    assert task_client.get(f"{TASKS_PATH}/{task_id}").status_code == 401
    assert (
        task_client.patch(f"{TASKS_PATH}/{task_id}", json={"title": "No auth"}).status_code == 401
    )
    assert task_client.delete(f"{TASKS_PATH}/{task_id}").status_code == 401


@pytest.mark.integration
def test_create_normalizes_fields_applies_defaults_and_persists_owner(
    task_client: TestClient,
    task_database_url: str,
) -> None:
    access_token, owner_id = _register(task_client)
    body, etag = _create_task(
        task_client,
        access_token,
        title="  Prepare release  ",
        description="  Verify the deployment checklist.  ",
        due_at="2027-01-15T09:30:00+05:30",
    )

    assert body["title"] == "Prepare release"
    assert body["description"] == "Verify the deployment checklist."
    assert body["status"] == "todo"
    assert body["priority"] == "medium"
    assert body["version"] == 1
    assert UUID(str(body["owner_id"])) == owner_id
    due_at = datetime.fromisoformat(str(body["due_at"]))
    assert due_at.tzinfo is not None
    assert due_at.utcoffset() is not None
    assert due_at.isoformat() == "2027-01-15T04:00:00+00:00"
    assert etag == _task_etag(body["id"], 1)

    stored = asyncio.run(_stored_task(task_database_url, UUID(str(body["id"]))))
    assert stored is not None
    assert stored.owner_id == owner_id
    assert stored.title == "Prepare release"
    assert stored.description == "Verify the deployment checklist."


@pytest.mark.integration
def test_create_and_filter_validation_rejects_invalid_values(task_client: TestClient) -> None:
    access_token, _ = _register(task_client)
    invalid_payloads = (
        {"title": "   "},
        {"title": "x" * 201},
        {"title": "Valid", "description": "x" * 10001},
        {"title": "Valid", "status": "unknown"},
        {"title": "Valid", "priority": "urgent"},
        {"title": "Valid", "due_at": "2027-01-15T09:30:00"},
    )
    for payload in invalid_payloads:
        response = task_client.post(TASKS_PATH, headers=_headers(access_token), json=payload)
        assert response.status_code == 422, response.text

    invalid_queries: tuple[dict[str, str | int], ...] = (
        {"page": 0},
        {"page_size": 101},
        {"status": "unknown"},
        {"sort_by": "priority"},
        {"due_from": "2027-01-15T09:30:00"},
        {
            "due_from": "2027-02-01T00:00:00Z",
            "due_to": "2027-01-01T00:00:00Z",
        },
    )
    for params in invalid_queries:
        response = task_client.get(TASKS_PATH, headers=_headers(access_token), params=params)
        assert response.status_code == 422, response.text


@pytest.mark.integration
def test_list_supports_pagination_filters_literal_search_and_sorting(
    task_client: TestClient,
) -> None:
    access_token, _ = _register(task_client)
    tasks: tuple[dict[str, Any], ...] = (
        {
            "title": "Alpha 100% review",
            "description": "literal_value",
            "status_value": "todo",
            "priority": "high",
            "due_at": "2027-01-10T00:00:00Z",
        },
        {
            "title": "Beta task",
            "description": r"ordinary words C:\tasks",
            "status_value": "in_progress",
            "priority": "low",
            "due_at": "2027-01-20T00:00:00Z",
        },
        {
            "title": "Gamma done",
            "status_value": "done",
            "priority": "medium",
        },
        {
            "title": "Second todo",
            "status_value": "todo",
            "priority": "low",
            "due_at": "2027-02-01T00:00:00Z",
        },
        {
            "title": "Zeta todo",
            "status_value": "todo",
            "priority": "medium",
        },
    )
    for task in tasks:
        _create_task(task_client, access_token, **task)

    first_page = _list_payload(
        task_client,
        access_token,
        params={"page": 1, "page_size": 2},
    )
    second_page = _list_payload(
        task_client,
        access_token,
        params={"page": 2, "page_size": 2},
    )
    assert first_page["total"] == 5
    assert first_page["pages"] == 3
    assert first_page["page"] == 1
    assert first_page["page_size"] == 2
    first_items = cast(list[dict[str, object]], first_page["items"])
    second_items = cast(list[dict[str, object]], second_page["items"])
    assert len(first_items) == len(second_items) == 2
    assert {item["id"] for item in first_items}.isdisjoint({item["id"] for item in second_items})

    todo = _list_payload(task_client, access_token, params={"status": "todo"})
    assert todo["total"] == 3
    high = _list_payload(task_client, access_token, params={"priority": "high"})
    assert high["total"] == 1
    due_window = _list_payload(
        task_client,
        access_token,
        params={
            "due_from": "2027-01-15T00:00:00Z",
            "due_to": "2027-01-31T23:59:59Z",
        },
    )
    assert due_window["total"] == 1

    percent_search = _list_payload(task_client, access_token, params={"search": "100%"})
    underscore_search = _list_payload(task_client, access_token, params={"search": "_"})
    backslash_search = _list_payload(task_client, access_token, params={"search": "\\"})
    assert percent_search["total"] == 1
    assert underscore_search["total"] == 1
    assert backslash_search["total"] == 1

    sorted_payload = _list_payload(
        task_client,
        access_token,
        params={"sort_by": "title", "sort_order": "asc", "page_size": 100},
    )
    sorted_items = cast(list[dict[str, object]], sorted_payload["items"])
    titles = [str(item["title"]) for item in sorted_items]
    assert titles == sorted(titles, key=str.casefold)

    due_desc = _list_payload(
        task_client,
        access_token,
        params={"sort_by": "due_at", "sort_order": "desc", "page_size": 100},
    )
    due_items = cast(list[dict[str, object]], due_desc["items"])
    assert [item["title"] for item in due_items[:3]] == [
        "Second todo",
        "Beta task",
        "Alpha 100% review",
    ]
    assert all(item["due_at"] is None for item in due_items[3:])
    null_due_ids = [str(item["id"]) for item in due_items[3:]]
    assert null_due_ids == sorted(null_due_ids, reverse=True)

    repeated_due_desc = _list_payload(
        task_client,
        access_token,
        params={"sort_by": "due_at", "sort_order": "desc", "page_size": 100},
    )
    repeated_items = cast(list[dict[str, object]], repeated_due_desc["items"])
    assert [item["id"] for item in repeated_items] == [item["id"] for item in due_items]


@pytest.mark.integration
def test_search_ranks_title_matches_and_preserves_filters_sorting_and_ownership(
    task_client: TestClient,
) -> None:
    access_token, _ = _register(task_client)
    _create_task(task_client, access_token, title="Architecture plan")
    _create_task(task_client, access_token, title="Architecture roadmap")
    _create_task(
        task_client,
        access_token,
        title="Review notes",
        description="architecture",
        priority="high",
    )
    _create_task(task_client, access_token, title="Production deployment checklist")

    other_token, _ = _register(
        task_client,
        email="search-other-owner@example.com",
        display_name="Search Other Owner",
    )
    _create_task(task_client, other_token, title="Architecture secret")

    ranked = _list_payload(
        task_client,
        access_token,
        params={"search": "architecture", "sort_by": "title", "sort_order": "asc"},
    )
    ranked_items = cast(list[dict[str, object]], ranked["items"])
    assert ranked["total"] == 3
    assert [item["title"] for item in ranked_items] == [
        "Architecture plan",
        "Architecture roadmap",
        "Review notes",
    ]

    filtered = _list_payload(
        task_client,
        access_token,
        params={"search": "architecture", "priority": "high"},
    )
    filtered_items = cast(list[dict[str, object]], filtered["items"])
    assert filtered["total"] == 1
    assert filtered_items[0]["title"] == "Review notes"

    paginated = _list_payload(
        task_client,
        access_token,
        params={"search": "architecture", "page": 2, "page_size": 1},
    )
    assert paginated["total"] == 3
    assert paginated["pages"] == 3
    assert len(cast(list[dict[str, object]], paginated["items"])) == 1

    morphology = _list_payload(task_client, access_token, params={"search": "deploying"})
    morphology_items = cast(list[dict[str, object]], morphology["items"])
    assert morphology["total"] == 1
    assert morphology_items[0]["title"] == "Production deployment checklist"


@pytest.mark.integration
def test_detail_and_all_mutations_are_strictly_owner_scoped(task_client: TestClient) -> None:
    owner_token, _ = _register(task_client)
    task, task_etag = _create_task(task_client, owner_token, title="Private task")
    task_id = str(task["id"])

    other_token, _ = _register(
        task_client,
        email="other-owner@example.com",
        display_name="Other Owner",
    )
    assert _list_payload(task_client, other_token)["total"] == 0
    assert (
        task_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(other_token)).status_code == 404
    )
    assert (
        task_client.patch(
            f"{TASKS_PATH}/{task_id}",
            headers=_headers(other_token, if_match=task_etag),
            json={"title": "Stolen"},
        ).status_code
        == 404
    )
    assert (
        task_client.delete(
            f"{TASKS_PATH}/{task_id}",
            headers=_headers(other_token, if_match=task_etag),
        ).status_code
        == 404
    )

    owner_detail = task_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(owner_token))
    assert owner_detail.status_code == 200
    assert owner_detail.headers["etag"] == task_etag
    assert owner_detail.json()["etag"] == task_etag
    assert owner_detail.json()["title"] == "Private task"


@pytest.mark.integration
def test_patch_requires_if_match_updates_atomically_and_rejects_stale_version(
    task_client: TestClient,
) -> None:
    access_token, _ = _register(task_client)
    task, current_etag = _create_task(
        task_client,
        access_token,
        description="Remove me",
        due_at="2027-01-15T00:00:00Z",
    )
    task_id = str(task["id"])

    missing = task_client.patch(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token),
        json={"title": "No precondition"},
    )
    malformed_values = (
        current_etag.strip('"'),
        f"W/{current_etag}",
        "*",
        f"{current_etag}, {current_etag}",
        _task_etag(uuid4(), 1),
    )
    empty = task_client.patch(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=current_etag),
        json={},
    )
    assert missing.status_code == 428
    for malformed_value in malformed_values:
        malformed = task_client.patch(
            f"{TASKS_PATH}/{task_id}",
            headers=_headers(access_token, if_match=malformed_value),
            json={"title": "Malformed precondition"},
        )
        assert malformed.status_code == 400, malformed.text
    assert empty.status_code == 422

    invalid_updates = (
        {"title": None},
        {"status": None},
        {"priority": None},
        {"due_at": "2027-01-15T09:30:00"},
    )
    for payload in invalid_updates:
        invalid = task_client.patch(
            f"{TASKS_PATH}/{task_id}",
            headers=_headers(access_token, if_match=current_etag),
            json=payload,
        )
        assert invalid.status_code == 422, invalid.text

    unchanged = task_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token))
    assert unchanged.status_code == 200
    assert unchanged.json()["title"] == "Example task"
    assert unchanged.json()["version"] == 1
    assert unchanged.headers["etag"] == current_etag

    updated = task_client.patch(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=current_etag),
        json={
            "title": "  Updated task  ",
            "description": None,
            "due_at": None,
            "status": "done",
            "priority": "high",
        },
    )
    assert updated.status_code == 200, updated.text
    updated_body = updated.json()
    assert updated_body["title"] == "Updated task"
    assert updated_body["description"] is None
    assert updated_body["due_at"] is None
    assert updated_body["status"] == "done"
    assert updated_body["priority"] == "high"
    assert updated_body["version"] == 2
    updated_etag = _task_etag(task_id, 2)
    assert updated.headers["etag"] == updated_etag
    assert updated_body["etag"] == updated_etag

    stale = task_client.patch(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=current_etag),
        json={"title": "Stale overwrite"},
    )
    assert stale.status_code == 412
    assert stale.headers["etag"] == updated_etag
    current = task_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token))
    assert current.json()["title"] == "Updated task"
    assert current.json()["version"] == 2
    assert current.headers["etag"] == updated_etag


@pytest.mark.integration
def test_two_concurrent_patches_allow_exactly_one_versioned_write(
    task_client: TestClient,
    task_database_url: str,
) -> None:
    access_token, _ = _register(task_client)
    task, current_etag = _create_task(task_client, access_token, title="Race target")
    task_id = str(task["id"])
    barrier = Barrier(2)

    def patch_in_worker(title: str) -> tuple[int, str | None, dict[str, object]]:
        with TestClient(create_app(_test_settings(task_database_url))) as worker_client:
            barrier.wait(timeout=10)
            response = worker_client.patch(
                f"{TASKS_PATH}/{task_id}",
                headers=_headers(access_token, if_match=current_etag),
                json={"title": title},
            )
            return (
                response.status_code,
                response.headers.get("etag"),
                cast(dict[str, object], response.json()),
            )

    titles = ("Concurrent writer A", "Concurrent writer B")
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(patch_in_worker, title) for title in titles]
        results = [future.result(timeout=30) for future in futures]

    assert sorted(result[0] for result in results) == [200, 412]
    expected_etag = _task_etag(task_id, 2)
    assert {result[1] for result in results} == {expected_etag}
    winner = next(result for result in results if result[0] == 200)
    assert winner[2]["version"] == 2
    assert winner[2]["etag"] == expected_etag
    assert winner[2]["title"] in titles

    stored = asyncio.run(_stored_task(task_database_url, UUID(task_id)))
    assert stored is not None
    assert stored.version == 2
    assert stored.title == winner[2]["title"]


@pytest.mark.integration
def test_delete_soft_deletes_returns_task_and_hides_deleted_rows(
    task_client: TestClient,
    task_database_url: str,
) -> None:
    access_token, _ = _register(task_client)
    task, current_etag = _create_task(task_client, access_token, title="Delete me")
    task_id = str(task["id"])

    missing = task_client.delete(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token))
    stale = task_client.delete(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 99)),
    )
    assert missing.status_code == 428
    assert stale.status_code == 412
    assert (
        task_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token)).status_code
        == 200
    )

    deleted = task_client.delete(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=current_etag),
    )
    assert deleted.status_code == 200, deleted.text
    body = cast(dict[str, object], deleted.json())
    assert body["title"] == "Delete me"
    assert body["version"] == 2
    assert body["deleted_at"] is not None
    deleted_at = datetime.fromisoformat(str(body["deleted_at"]))
    assert deleted_at.tzinfo is not None
    assert deleted.headers["etag"] == _task_etag(task_id, 2)
    assert body["etag"] == deleted.headers["etag"]

    stored = asyncio.run(_stored_task(task_database_url, UUID(task_id)))
    assert stored is not None
    assert stored.version == 2

    assert (
        task_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token)).status_code
        == 404
    )
    list_payload = _list_payload(task_client, access_token)
    assert list_payload["total"] == 0
    searched = _list_payload(task_client, access_token, params={"search": "Delete me"})
    assert searched["total"] == 0

    again = task_client.delete(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=_task_etag(task_id, 2)),
    )
    assert again.status_code == 404


@pytest.mark.integration
def test_restore_within_window_clears_deletion_and_bumps_version(
    task_client: TestClient,
) -> None:
    access_token, _ = _register(task_client)
    task, current_etag = _create_task(task_client, access_token, title="Restore me")
    task_id = str(task["id"])

    deleted = task_client.delete(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=current_etag),
    )
    deleted_etag = deleted.headers["etag"]

    missing = task_client.post(f"{TASKS_PATH}/{task_id}/restore", headers=_headers(access_token))
    stale = task_client.post(
        f"{TASKS_PATH}/{task_id}/restore",
        headers=_headers(access_token, if_match=_task_etag(task_id, 99)),
    )
    assert missing.status_code == 428
    assert stale.status_code == 412

    restored = task_client.post(
        f"{TASKS_PATH}/{task_id}/restore",
        headers=_headers(access_token, if_match=deleted_etag),
    )
    assert restored.status_code == 200, restored.text
    body = cast(dict[str, object], restored.json())
    assert body["title"] == "Restore me"
    assert body["deleted_at"] is None
    assert body["version"] == 3
    assert restored.headers["etag"] == _task_etag(task_id, 3)

    detail = task_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token))
    assert detail.status_code == 200
    assert detail.headers["etag"] == _task_etag(task_id, 3)
    assert _list_payload(task_client, access_token)["total"] == 1

    already_restored = task_client.post(
        f"{TASKS_PATH}/{task_id}/restore",
        headers=_headers(access_token, if_match=_task_etag(task_id, 3)),
    )
    assert already_restored.status_code == 404

    random_task_id = uuid4()
    missing_task = task_client.post(
        f"{TASKS_PATH}/{random_task_id}/restore",
        headers=_headers(access_token, if_match=_task_etag(random_task_id, 1)),
    )
    assert missing_task.status_code == 404


@pytest.mark.integration
def test_restore_after_window_returns_410_gone(
    task_client: TestClient,
    task_database_url: str,
) -> None:
    access_token, _ = _register(task_client)
    task, current_etag = _create_task(task_client, access_token, title="Too late")
    task_id = str(task["id"])

    deleted = task_client.delete(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=current_etag),
    )
    deleted_etag = deleted.headers["etag"]
    asyncio.run(_backdate_deletion(task_database_url, UUID(task_id), minutes=10))

    expired = task_client.post(
        f"{TASKS_PATH}/{task_id}/restore",
        headers=_headers(access_token, if_match=deleted_etag),
    )
    assert expired.status_code == 410
    assert (
        task_client.get(f"{TASKS_PATH}/{task_id}", headers=_headers(access_token)).status_code
        == 404
    )


@pytest.mark.integration
def test_remind_me_defaults_off_and_can_be_toggled_by_patch(
    task_client: TestClient,
) -> None:
    access_token, _ = _register(task_client)
    task, current_etag = _create_task(task_client, access_token, title="Remind me")
    assert task["remind_me"] is False

    opted_in = task_client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(access_token, if_match=current_etag),
        json={"remind_me": True},
    )
    assert opted_in.status_code == 200, opted_in.text
    assert opted_in.json()["remind_me"] is True
    assert opted_in.json()["version"] == 2

    opted_out = task_client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(access_token, if_match=opted_in.headers["etag"]),
        json={"remind_me": False},
    )
    assert opted_out.status_code == 200, opted_out.text
    assert opted_out.json()["remind_me"] is False


@pytest.mark.integration
def test_digest_due_today_emails_reminder_opted_tasks(task_database_url: str) -> None:
    now = datetime.now(UTC)
    due_today = (now + timedelta(hours=1)).isoformat()
    due_tomorrow = (now + timedelta(days=1)).isoformat()
    mailer = CapturingDigestMailer()
    with TestClient(
        create_app(_test_settings(task_database_url), mailer=mailer)
    ) as client:
        access_token, _ = _register(client)
        _target, _ = _create_task(
            client,
            access_token,
            title="Digest target",
            due_at=due_today,
            remind_me=True,
        )
        _create_task(client, access_token, title="No reminder", due_at=due_today)
        _create_task(
            client,
            access_token,
            title="Tomorrow only",
            due_at=due_tomorrow,
            remind_me=True,
        )
        _create_task(
            client,
            access_token,
            title="Already done",
            status_value="done",
            due_at=due_today,
            remind_me=True,
        )
        deleted, deleted_etag = _create_task(
            client,
            access_token,
            title="Deleted before digest",
            due_at=due_today,
            remind_me=True,
        )
        client.delete(
            f"{TASKS_PATH}/{deleted['id']}",
            headers=_headers(access_token, if_match=deleted_etag),
        )

        other_token, _ = _register(
            client,
            email="digest-other@example.com",
            display_name="Digest Other",
        )
        _create_task(
            client,
            other_token,
            title="Someone else's task",
            due_at=due_today,
            remind_me=True,
        )

        response = client.post(
            f"{TASKS_PATH}/digest/due-today",
            headers=_headers(access_token),
        )
    assert response.status_code == 200, response.text
    body = cast(dict[str, object], response.json())
    assert body == {"task_count": 1, "emailed": True}

    assert len(mailer.digests) == 1
    digest = mailer.digests[0]
    assert digest.recipient == "task-owner@example.com"
    assert digest.display_name == "Task Owner"
    assert [item.title for item in digest.tasks] == ["Digest target"]
    assert digest.subject == "TaskFlow: 1 task due today"
    assert "Digest target" in digest.content


@pytest.mark.integration
def test_digest_due_today_skips_email_when_nothing_qualifies(task_database_url: str) -> None:
    mailer = CapturingDigestMailer()
    with TestClient(
        create_app(_test_settings(task_database_url), mailer=mailer)
    ) as client:
        access_token, _ = _register(client)
        _create_task(client, access_token, title="Quiet day")

        response = client.post(
            f"{TASKS_PATH}/digest/due-today",
            headers=_headers(access_token),
        )
    assert response.status_code == 200, response.text
    assert response.json() == {"task_count": 0, "emailed": False}
    assert mailer.digests == []


@pytest.mark.integration
def test_digest_due_today_requires_authentication(task_client: TestClient) -> None:
    response = task_client.post(f"{TASKS_PATH}/digest/due-today")
    assert response.status_code == 401


@pytest.mark.integration
def test_task_cors_allows_preconditions_and_exposes_resource_headers(
    task_client: TestClient,
) -> None:
    origin = "http://localhost:5173"
    preflight = task_client.options(
        f"{TASKS_PATH}/{uuid4()}",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "authorization,content-type,if-match",
        },
    )
    assert preflight.status_code == 200, preflight.text
    allowed_headers = {
        value.strip().casefold()
        for value in preflight.headers["access-control-allow-headers"].split(",")
    }
    assert {"authorization", "content-type", "if-match"} <= allowed_headers

    access_token, _ = _register(task_client)
    created = task_client.post(
        TASKS_PATH,
        headers={**_headers(access_token), "Origin": origin},
        json={"title": "CORS resource"},
    )
    assert created.status_code == 201, created.text
    exposed_headers = {
        value.strip().casefold()
        for value in created.headers["access-control-expose-headers"].split(",")
    }
    assert {"etag", "location"} <= exposed_headers
    assert created.headers["etag"] == created.json()["etag"]
    assert created.headers["location"] == f"{TASKS_PATH}/{created.json()['id']}"


@pytest.mark.integration
def test_openapi_marks_if_match_as_required(task_client: TestClient) -> None:
    response = task_client.get("/openapi.json")
    assert response.status_code == 200
    schema = cast(dict[str, object], response.json())
    paths = cast(dict[str, dict[str, object]], schema["paths"])
    task_path = paths["/api/v1/tasks/{task_id}"]

    for operation_name in ("patch", "delete"):
        operation = cast(dict[str, object], task_path[operation_name])
        parameters = cast(list[dict[str, object]], operation["parameters"])
        if_match_parameters = [
            parameter
            for parameter in parameters
            if parameter.get("in") == "header" and parameter.get("name") == "If-Match"
        ]
        assert len(if_match_parameters) == 1
        assert if_match_parameters[0]["required"] is True


@pytest.mark.integration
def test_recurrence_defaults_is_none_and_validates_unknown_values(
    task_client: TestClient,
) -> None:
    access_token, _ = _register(task_client)
    body, _ = _create_task(task_client, access_token)
    assert body["recurrence"] == "none"

    invalid = task_client.post(
        TASKS_PATH,
        headers=_headers(access_token),
        json={"title": "Bad cadence", "recurrence": "hourly"},
    )
    assert invalid.status_code == 422, invalid.text

    task_id = str(body["id"])
    null_recurrence = task_client.patch(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=etag_of(body)),
        json={"recurrence": None},
    )
    assert null_recurrence.status_code == 422, null_recurrence.text

    updated = task_client.patch(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=etag_of(body)),
        json={"recurrence": "weekly"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["recurrence"] == "weekly"
    assert updated.json()["next_task_id"] is None


def etag_of(body: dict[str, object]) -> str:
    return str(body["etag"])


@pytest.mark.integration
def test_completing_a_recurring_task_regenerates_the_next_instance(
    task_client: TestClient,
) -> None:
    access_token, _ = _register(task_client)
    recurring, etag = _create_task(
        task_client,
        access_token,
        title="Water the plants",
        description="Check the soil first",
        priority="high",
        recurrence="daily",
        due_at="2027-01-15T09:30:00Z",
    )
    task_id = str(recurring["id"])

    completed = task_client.patch(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=etag),
        json={"status": "done"},
    )
    assert completed.status_code == 200, completed.text
    completed_body = cast(dict[str, object], completed.json())
    assert completed_body["status"] == "done"
    next_task_id = completed_body["next_task_id"]
    assert isinstance(next_task_id, str)

    successor = task_client.get(
        f"{TASKS_PATH}/{next_task_id}", headers=_headers(access_token)
    )
    assert successor.status_code == 200, successor.text
    successor_body = cast(dict[str, object], successor.json())
    assert successor_body["title"] == "Water the plants"
    assert successor_body["description"] == "Check the soil first"
    assert successor_body["priority"] == "high"
    assert successor_body["recurrence"] == "daily"
    assert successor_body["status"] == "todo"
    assert successor_body["due_at"] == "2027-01-16T09:30:00Z"
    assert successor_body["version"] == 1

    listed = _list_payload(task_client, access_token, params={"page_size": 100})
    assert listed["total"] == 2

    # Completing an already-done task or editing it does not regenerate again.
    renamed = task_client.patch(
        f"{TASKS_PATH}/{task_id}",
        headers=_headers(access_token, if_match=str(completed_body["etag"])),
        json={"title": "Water the plants thoroughly"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["next_task_id"] is None
    assert _list_payload(task_client, access_token, params={"page_size": 100})["total"] == 2

    # The regenerated instance recurses the same way.
    regenerated = task_client.patch(
        f"{TASKS_PATH}/{successor_body['id']}",
        headers=_headers(access_token, if_match=str(successor_body["etag"])),
        json={"status": "done"},
    )
    assert regenerated.status_code == 200, regenerated.text
    assert isinstance(cast(dict[str, object], regenerated.json())["next_task_id"], str)
    assert _list_payload(task_client, access_token, params={"page_size": 100})["total"] == 3


@pytest.mark.integration
def test_monthly_recurrence_clamps_month_ends_and_weekly_uses_original_anchor(
    task_client: TestClient,
) -> None:
    access_token, _ = _register(task_client)
    monthly, monthly_etag = _create_task(
        task_client,
        access_token,
        title="Send the invoice",
        recurrence="monthly",
        due_at="2027-01-31T10:00:00Z",
    )

    completed = task_client.patch(
        f"{TASKS_PATH}/{monthly['id']}",
        headers=_headers(access_token, if_match=monthly_etag),
        json={"status": "done"},
    )
    assert completed.status_code == 200, completed.text
    successor_id = cast(dict[str, object], completed.json())["next_task_id"]
    successor = task_client.get(f"{TASKS_PATH}/{successor_id}", headers=_headers(access_token))
    assert successor.json()["due_at"] == "2027-02-28T10:00:00Z"

    weekly, weekly_etag = _create_task(
        task_client,
        access_token,
        title="Weekly review",
        recurrence="weekly",
        due_at="2027-03-20T15:00:00Z",
    )
    shifted = task_client.patch(
        f"{TASKS_PATH}/{weekly['id']}",
        headers=_headers(access_token, if_match=weekly_etag),
        json={"status": "done", "due_at": "2027-04-10T15:00:00Z"},
    )
    assert shifted.status_code == 200, shifted.text
    weekly_successor_id = cast(dict[str, object], shifted.json())["next_task_id"]
    weekly_successor = task_client.get(
        f"{TASKS_PATH}/{weekly_successor_id}", headers=_headers(access_token)
    )
    assert weekly_successor.json()["due_at"] == "2027-03-27T15:00:00Z"


@pytest.mark.integration
def test_recurrence_without_a_due_date_anchors_to_the_completion_time(
    task_client: TestClient,
) -> None:
    access_token, _ = _register(task_client)
    task, etag = _create_task(
        task_client,
        access_token,
        title="Stretch break",
        recurrence="weekly",
    )
    assert task["due_at"] is None

    before = datetime.now(tz=UTC)
    completed = task_client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(access_token, if_match=etag),
        json={"status": "done"},
    )
    after = datetime.now(tz=UTC)
    assert completed.status_code == 200, completed.text
    successor_id = cast(dict[str, object], completed.json())["next_task_id"]
    successor = task_client.get(f"{TASKS_PATH}/{successor_id}", headers=_headers(access_token))
    due_at = datetime.fromisoformat(str(successor.json()["due_at"]))
    assert before <= due_at <= after + timedelta(weeks=1)
    assert successor.json()["status"] == "todo"


@pytest.mark.integration
def test_stats_endpoint_aggregates_owner_scoped_activity(task_client: TestClient) -> None:
    assert task_client.get(f"{TASKS_PATH}/stats").status_code == 401

    access_token, _ = _register(task_client)
    empty = task_client.get(f"{TASKS_PATH}/stats", headers=_headers(access_token))
    assert empty.status_code == 200, empty.text
    empty_body = cast(dict[str, object], empty.json())
    assert empty_body["completion_rate_30d"] == 0.0
    assert empty_body["current_streak"] == 0
    assert empty_body["overdue_count"] == 0
    empty_activity = cast(list[dict[str, object]], empty_body["activity_7d"])
    assert len(empty_activity) == 7
    assert all(day["completed"] == 0 for day in empty_activity)
    assert empty_body["open_by_priority"] == {"low": 0, "medium": 0, "high": 0}

    overdue, overdue_etag = _create_task(
        task_client,
        access_token,
        title="Overdue chore",
        priority="low",
        due_at="2020-01-01T00:00:00Z",
    )
    assert overdue["status"] == "todo"
    _create_task(
        task_client,
        access_token,
        title="Open escalation",
        priority="high",
    )
    finishable, finishable_etag = _create_task(
        task_client,
        access_token,
        title="Finished today",
        priority="medium",
    )

    completed = task_client.patch(
        f"{TASKS_PATH}/{finishable['id']}",
        headers=_headers(access_token, if_match=finishable_etag),
        json={"status": "done"},
    )
    assert completed.status_code == 200, completed.text
    del overdue_etag

    other_token, _ = _register(
        task_client,
        email="stats-other-owner@example.com",
        display_name="Stats Other Owner",
    )
    other_stats = task_client.get(f"{TASKS_PATH}/stats", headers=_headers(other_token))
    other_body = cast(dict[str, object], other_stats.json())
    assert other_body["overdue_count"] == 0
    assert other_body["current_streak"] == 0
    assert other_body["open_by_priority"] == {"low": 0, "medium": 0, "high": 0}

    stats = task_client.get(f"{TASKS_PATH}/stats", headers=_headers(access_token))
    assert stats.status_code == 200, stats.text
    body = cast(dict[str, object], stats.json())
    activity = cast(list[dict[str, object]], body["activity_7d"])
    assert body["completion_rate_30d"] == 33.3
    assert body["current_streak"] == 1
    assert activity[-1]["completed"] == 1
    assert activity[0]["completed"] == 0
    assert body["overdue_count"] == 1
    assert body["open_by_priority"] == {"low": 1, "medium": 0, "high": 1}
