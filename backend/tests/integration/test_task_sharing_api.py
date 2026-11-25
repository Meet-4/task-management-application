"""PostgreSQL integration tests for task sharing and the live WS channel."""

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
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.main import create_app
from app.services.email import DueTodayDigestTask

TEST_DATABASE_ENV = "TASK_API_TEST_DATABASE_URL"
BACKEND_DIR = Path(__file__).resolve().parents[2]
AUTH_PREFIX = "/api/v1/auth"
TASKS_PATH = "/api/v1/tasks"
SHARED_PATH = "/api/v1/tasks/shared"
WS_PATH = "/api/v1/ws/tasks"
VALID_PASSWORD = "correct horse battery staple"  # noqa: S105 - test fixture


class CapturingSharingMailer:
    """Stand-in mailer that records assignment notices instead of sending."""

    def __init__(self) -> None:
        self.assignments: list[dict[str, str]] = []
        self.digest_recipients: list[str] = []

    async def send_password_reset(self, **_kwargs: object) -> None:
        raise RuntimeError("password reset mail is not expected in sharing tests")

    async def send_due_today_digest(
        self,
        *,
        recipient: str,
        display_name: str,
        tasks: list[DueTodayDigestTask],
    ) -> None:
        self.digest_recipients.append(recipient)

    async def send_task_assignment(
        self,
        *,
        recipient: str,
        owner_display_name: str,
        task_id: str,
        task_title: str,
    ) -> None:
        self.assignments.append(
            {
                "recipient": recipient,
                "owner_display_name": owner_display_name,
                "task_id": task_id,
                "task_title": task_title,
            }
        )


def _require_test_database_url() -> str:
    database_url = os.getenv(TEST_DATABASE_ENV)
    if database_url is None:
        pytest.skip(f"set {TEST_DATABASE_ENV} to run PostgreSQL sharing tests")

    parsed_url = make_url(database_url)
    if parsed_url.get_backend_name() != "postgresql":
        pytest.fail(f"{TEST_DATABASE_ENV} must use PostgreSQL")
    if not (parsed_url.database or "").endswith("__test".replace("__", "_")):
        pytest.fail(f"{TEST_DATABASE_ENV} database name must end with '_test'")
    return database_url


def _test_settings(database_url: str) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        jwt_secret_key="sharing-integration-signing-secret-with-more-than-32-characters",
    )


async def _truncate_user_data(database_url: str) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE users CASCADE"))
    finally:
        await engine.dispose()


async def _delete_assignee_row(database_url: str, assignee_id: UUID) -> None:
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM users WHERE id = :user_id"),
                {"user_id": assignee_id},
            )
    finally:
        await engine.dispose()


async def _stored_assignee(database_url: str, task_id: UUID) -> UUID | None:
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            value = await connection.scalar(
                text("SELECT assignee_id FROM tasks WHERE id = :task_id"),
                {"task_id": task_id},
            )
            return cast(UUID | None, value)
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def sharing_database_url() -> Iterator[str]:
    database_url = _require_test_database_url()
    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    with patch.dict(os.environ, {"TASK_API_DATABASE_URL": database_url}):
        command.upgrade(alembic_config, "head")
    asyncio.run(_truncate_user_data(database_url))
    yield database_url
    asyncio.run(_truncate_user_data(database_url))


@pytest.fixture(autouse=True)
def isolated_sharing_rows(sharing_database_url: str) -> Iterator[None]:
    asyncio.run(_truncate_user_data(sharing_database_url))
    yield
    asyncio.run(_truncate_user_data(sharing_database_url))


@pytest.fixture
def sharing_client(
    sharing_database_url: str,
) -> Iterator[tuple[TestClient, CapturingSharingMailer]]:
    mailer = CapturingSharingMailer()
    with TestClient(create_app(_test_settings(sharing_database_url), mailer=mailer)) as client:
        yield client, mailer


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


def _task_etag(task_id: object, version: int) -> str:
    return f'"task:{task_id}:v{version}"'


def _create_task(
    client: TestClient,
    access_token: str,
    *,
    title: str = "Shared work item",
    assignee_email: str | None = None,
) -> tuple[dict[str, object], str]:
    payload: dict[str, object] = {"title": title}
    if assignee_email is not None:
        payload["assignee_email"] = assignee_email
    response = client.post(TASKS_PATH, headers=_headers(access_token), json=payload)
    assert response.status_code == 201, response.text
    return cast(dict[str, object], response.json()), response.headers["etag"]


def _household(client: TestClient) -> dict[str, tuple[str, UUID]]:
    """Register the canonical owner/assignee/stranger trio for one test."""

    owner = _register(
        client,
        email="share-owner@example.com",
        display_name="Share Owner",
    )
    assignee = _register(
        client,
        email="share-assignee@example.com",
        display_name="Share Assignee",
    )
    stranger = _register(
        client,
        email="share-stranger@example.com",
        display_name="Share Stranger",
    )
    return {"owner": owner, "assignee": assignee, "stranger": stranger}


def _assign(
    client: TestClient,
    owner_token: str,
    task: dict[str, object],
    *,
    assignee_email: str,
) -> tuple[dict[str, object], str]:
    response = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(owner_token, if_match=str(task["etag"])),
        json={"assignee_email": assignee_email},
    )
    assert response.status_code == 200, response.text
    return cast(dict[str, object], response.json()), response.headers["etag"]


@pytest.mark.integration
def test_owner_assigns_a_task_and_the_assignee_is_emailed(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, mailer = sharing_client
    users = _household(client)
    owner_token, owner_id = users["owner"]
    assignee_token, assignee_id = users["assignee"]
    task, _etag = _create_task(client, owner_token)

    updated, updated_etag = _assign(
        client, owner_token, task, assignee_email="share-assignee@example.com"
    )

    assert updated["assignee_id"] == str(assignee_id)
    assert updated["assignee_email"] == "share-assignee@example.com"
    assert updated["owner_id"] == str(owner_id)
    assert updated["version"] == int(str(task["version"])) + 1
    assert updated_etag == _task_etag(updated["id"], int(str(updated["version"])))

    assert len(mailer.assignments) == 1
    notice = mailer.assignments[0]
    assert notice["recipient"] == "share-assignee@example.com"
    assert notice["owner_display_name"] == "Share Owner"
    assert notice["task_title"] == "Shared work item"
    assert notice["task_id"] == str(task["id"])

    # The assignee cannot assign; that stays owner-only.
    forbidden = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(assignee_token, if_match=updated_etag),
        json={"assignee_email": "share-stranger@example.com"},
    )
    assert forbidden.status_code == 403, forbidden.text
    assert len(mailer.assignments) == 1


@pytest.mark.integration
def test_assignment_requires_a_registered_active_user(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, _mailer = sharing_client
    owner_token, _ = _household(client)["owner"]
    task, etag = _create_task(client, owner_token)

    unknown = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(owner_token, if_match=etag),
        json={"assignee_email": "ghost@example.com"},
    )
    assert unknown.status_code == 422, unknown.text

    create_unknown = client.post(
        TASKS_PATH,
        headers=_headers(owner_token),
        json={"title": "Never created", "assignee_email": "ghost@example.com"},
    )
    assert create_unknown.status_code == 422, create_unknown.text

    invalid_create = client.post(
        TASKS_PATH,
        headers=_headers(owner_token),
        json={"title": "Never created", "assignee_email": "x" * 400},
    )
    assert invalid_create.status_code == 422, invalid_create.text


@pytest.mark.integration
def test_owner_clears_the_assignment_with_an_empty_email(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, mailer = sharing_client
    owner_token, _owner_id = _household(client)["owner"]
    task, _etag = _create_task(client, owner_token)

    assigned, _assigned_etag = _assign(
        client, owner_token, task, assignee_email="share-assignee@example.com"
    )
    assert len(mailer.assignments) == 1

    cleared, _ = _assign(client, owner_token, assigned, assignee_email="")
    assert cleared["assignee_id"] is None
    assert cleared["assignee_email"] is None
    assert cleared["version"] == int(str(assigned["version"])) + 1

    null_cleared = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(owner_token, if_match=str(cleared["etag"])),
        json={"assignee_email": None},
    )
    assert null_cleared.status_code == 200, null_cleared.text
    body = cast(dict[str, object], null_cleared.json())
    assert body["assignee_id"] is None
    assert len(mailer.assignments) == 1


@pytest.mark.integration
def test_reassigning_the_same_user_does_not_email_again(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, mailer = sharing_client
    owner_token, _ = _household(client)["owner"]
    task, _etag = _create_task(client, owner_token)

    _assigned, assigned_etag = _assign(
        client, owner_token, task, assignee_email="share-assignee@example.com"
    )
    again = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(owner_token, if_match=assigned_etag),
        json={"assignee_email": "share-assignee@example.com"},
    )
    assert again.status_code == 200, again.text
    assert len(mailer.assignments) == 1


@pytest.mark.integration
def test_assignee_reads_the_shared_task_and_shared_listing(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, _mailer = sharing_client
    users = _household(client)
    owner_token, owner_id = users["owner"]
    assignee_token, _assignee_id = users["assignee"]
    stranger_token, _stranger_id = users["stranger"]

    shared_task, _etag = _create_task(client, owner_token, title="Do this for me")
    _assigned, _ = _assign(
        client, owner_token, shared_task, assignee_email="share-assignee@example.com"
    )
    unshared_task, _ = _create_task(client, owner_token, title="Only mine")
    _stranger_task, _ = _create_task(client, stranger_token, title="Stranger task")

    # Assignee can GET the shared task with its ETag; strangers cannot.
    visible = client.get(
        f"{TASKS_PATH}/{shared_task['id']}",
        headers=_headers(assignee_token),
    )
    assert visible.status_code == 200, visible.text
    body = cast(dict[str, object], visible.json())
    assert body["title"] == "Do this for me"
    assert body["owner_id"] == str(owner_id)
    assert visible.headers["etag"] == str(body["etag"])

    stranger_view = client.get(
        f"{TASKS_PATH}/{shared_task['id']}",
        headers=_headers(stranger_token),
    )
    assert stranger_view.status_code == 404
    unshared_view = client.get(
        f"{TASKS_PATH}/{unshared_task['id']}",
        headers=_headers(assignee_token),
    )
    assert unshared_view.status_code == 404

    # The shared listing shows only the tasks assigned to the caller.
    listed = client.get(SHARED_PATH, headers=_headers(assignee_token))
    assert listed.status_code == 200, listed.text
    listing = cast(dict[str, object], listed.json())
    items = cast(list[dict[str, object]], listing["items"])
    assert listing["total"] == 1
    assert [item["id"] for item in items] == [str(shared_task["id"])]
    assert items[0]["title"] == "Do this for me"
    assert items[0]["owner_id"] == str(owner_id)
    assert items[0]["assignee_email"] == "share-assignee@example.com"

    # Filters apply on the shared listing exactly like the owned listing.
    done_only = client.get(
        SHARED_PATH,
        headers=_headers(assignee_token),
        params={"status": "done"},
    )
    assert cast(dict[str, object], done_only.json())["total"] == 0

    # An uninvolved user sees nothing shared, and the owner sees nothing either.
    stranger_shared = cast(
        dict[str, object], client.get(SHARED_PATH, headers=_headers(stranger_token)).json()
    )
    assert stranger_shared["total"] == 0
    assert cast(dict[str, object], client.get(SHARED_PATH, headers=_headers(owner_token)).json())[
        "total"
    ] == 0

    # The owner's own listing never includes strangers' tasks.
    owned = cast(
        dict[str, object],
        client.get(TASKS_PATH, headers=_headers(owner_token)).json(),
    )
    owned_items = cast(list[dict[str, object]], owned["items"])
    assert {item["title"] for item in owned_items} == {"Do this for me", "Only mine"}

    assert client.get(SHARED_PATH).status_code == 401


@pytest.mark.integration
def test_assignee_updates_only_the_status(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, _mailer = sharing_client
    users = _household(client)
    owner_token, _ = users["owner"]
    assignee_token, _ = users["assignee"]
    stranger_token, _ = users["stranger"]

    task, _etag = _create_task(client, owner_token)
    _assigned, assigned_etag = _assign(
        client, owner_token, task, assignee_email="share-assignee@example.com"
    )

    completed = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(assignee_token, if_match=assigned_etag),
        json={"status": "done"},
    )
    assert completed.status_code == 200, completed.text
    done = cast(dict[str, object], completed.json())
    assert done["status"] == "done"
    assert done["version"] == int(str(task["version"])) + 2

    reopened = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(assignee_token, if_match=str(done["etag"])),
        json={"status": "todo"},
    )
    assert reopened.status_code == 200, reopened.text
    reopened_body = cast(dict[str, object], reopened.json())

    for payload in ({"title": "Hijacked"}, {"priority": "high"}, {"remind_me": True}):
        rejected = client.patch(
            f"{TASKS_PATH}/{task['id']}",
            headers=_headers(assignee_token, if_match=str(reopened_body["etag"])),
            json=payload,
        )
        assert rejected.status_code == 403, rejected.text

    # Strangers never see the task, let alone update it.
    invisible = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(stranger_token, if_match=assigned_etag),
        json={"status": "done"},
    )
    assert invisible.status_code == 404, invisible.text

    # Stale assignee ETags get the standard conflict, like the owner's.
    stale = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(assignee_token, if_match=_task_etag(task["id"], 1)),
        json={"status": "in_progress"},
    )
    assert stale.status_code == 412, stale.text


@pytest.mark.integration
def test_owner_only_operations_stay_owner_scoped(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, _mailer = sharing_client
    users = _household(client)
    owner_token, _ = users["owner"]
    assignee_token, _ = users["assignee"]

    task, _etag = _create_task(client, owner_token)
    _assigned, assigned_etag = _assign(
        client, owner_token, task, assignee_email="share-assignee@example.com"
    )

    assert (
        client.delete(
            f"{TASKS_PATH}/{task['id']}",
            headers=_headers(assignee_token, if_match=assigned_etag),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{TASKS_PATH}/{task['id']}/subtasks",
            headers=_headers(assignee_token, if_match=assigned_etag),
            json={"title": "Sneaky"},
        ).status_code
        == 404
    )
    own_tag = client.post("/api/v1/tags", headers=_headers(assignee_token), json={"name": "sneaky"})
    assert own_tag.status_code == 201, own_tag.text
    tag_id = cast(dict[str, object], own_tag.json())["id"]
    assert (
        client.put(
            f"{TASKS_PATH}/{task['id']}/tags/{tag_id}",
            headers=_headers(assignee_token, if_match=assigned_etag),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{TASKS_PATH}/{task['id']}/restore",
            headers=_headers(assignee_token, if_match=assigned_etag),
        ).status_code
        == 404
    )


@pytest.mark.integration
def test_deleting_the_assignee_account_keeps_the_owner_task(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
    sharing_database_url: str,
) -> None:
    client, _mailer = sharing_client
    users = _household(client)
    owner_token, owner_id = users["owner"]
    _assignee_token, assignee_id = users["assignee"]

    task, _etag = _create_task(client, owner_token)
    _assigned, _ = _assign(client, owner_token, task, assignee_email="share-assignee@example.com")

    asyncio.run(_delete_assignee_row(sharing_database_url, assignee_id))

    stored = asyncio.run(_stored_assignee(sharing_database_url, UUID(str(task["id"]))))
    assert stored is None

    still_here = client.get(f"{TASKS_PATH}/{task['id']}", headers=_headers(owner_token))
    assert still_here.status_code == 200, still_here.text
    body = cast(dict[str, object], still_here.json())
    assert body["owner_id"] == str(owner_id)
    assert body["assignee_id"] is None
    assert body["assignee_email"] is None


@pytest.mark.integration
def test_assignee_completing_a_recurring_task_regenerates_for_the_owner(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, _mailer = sharing_client
    users = _household(client)
    owner_token, _ = users["owner"]
    assignee_token, _ = users["assignee"]

    task, _etag = _create_task(client, owner_token, title="Daily standup notes")
    recurrence = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(owner_token, if_match=str(task["etag"])),
        json={"recurrence": "daily", "due_at": "2027-03-01T09:00:00Z"},
    )
    assert recurrence.status_code == 200, recurrence.text
    recurring = cast(dict[str, object], recurrence.json())

    _assigned, assigned_etag = _assign(
        client, owner_token, recurring, assignee_email="share-assignee@example.com"
    )

    completed = client.patch(
        f"{TASKS_PATH}/{task['id']}",
        headers=_headers(assignee_token, if_match=assigned_etag),
        json={"status": "done"},
    )
    assert completed.status_code == 200, completed.text
    body = cast(dict[str, object], completed.json())
    next_task_id = body.get("next_task_id")
    assert isinstance(next_task_id, str)

    successor = client.get(f"{TASKS_PATH}/{next_task_id}", headers=_headers(owner_token))
    assert successor.status_code == 200, successor.text
    successor_body = cast(dict[str, object], successor.json())
    assert successor_body["title"] == "Daily standup notes"
    assert successor_body["status"] == "todo"
    assert successor_body["recurrence"] == "daily"


@pytest.mark.integration
def test_websocket_rejects_bad_tokens_and_foreign_subscriptions(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, _mailer = sharing_client
    users = _household(client)
    owner_token, _ = users["owner"]
    stranger_token, _ = users["stranger"]
    task, _etag = _create_task(client, owner_token)

    with client.websocket_connect(f"{WS_PATH}?token=not-a-token") as socket:
        assert socket.receive_json() == {"type": "error", "detail": "authentication required"}
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()

    with client.websocket_connect(f"{WS_PATH}?token={owner_token}") as socket:
        socket.send_json({"type": "subscribe", "task_ids": [str(task["id"]), str(uuid4())]})
        reply = socket.receive_json()
        assert reply["type"] == "subscribed"
        assert reply["task_ids"] == [str(task["id"])]
        assert reply["rejected"] != []

    with client.websocket_connect(f"{WS_PATH}?token={stranger_token}") as socket:
        socket.send_json({"type": "subscribe", "task_ids": [str(task["id"])]})
        reply = socket.receive_json()
        assert reply == {
            "type": "subscribed",
            "task_ids": [],
            "rejected": [str(task["id"])],
        }
        socket.send_json({"type": "ping"})
        assert socket.receive_json() == {"type": "pong"}
        socket.send_json({"type": "nonsense"})
        assert socket.receive_json()["type"] == "error"
        socket.send_json({"type": "subscribe", "task_ids": ["not-a-uuid"]})
        assert socket.receive_json()["type"] == "error"


@pytest.mark.integration
def test_websocket_pushes_updates_and_deletes_to_owner_and_assignee(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, _mailer = sharing_client
    users = _household(client)
    owner_token, _ = users["owner"]
    assignee_token, _ = users["assignee"]

    task, _etag = _create_task(client, owner_token, title="Live updates please")
    _assigned, assigned_etag = _assign(
        client, owner_token, task, assignee_email="share-assignee@example.com"
    )

    with (
        client.websocket_connect(f"{WS_PATH}?token={owner_token}") as owner_socket,
        client.websocket_connect(f"{WS_PATH}?token={assignee_token}") as assignee_socket,
    ):
        for socket in (owner_socket, assignee_socket):
            socket.send_json({"type": "subscribe", "task_ids": [str(task["id"])]})
            assert socket.receive_json()["type"] == "subscribed"

        renamed = client.patch(
            f"{TASKS_PATH}/{task['id']}",
            headers=_headers(owner_token, if_match=assigned_etag),
            json={"title": "Live updates delivered"},
        )
        assert renamed.status_code == 200, renamed.text
        renamed_body = cast(dict[str, object], renamed.json())

        for socket in (owner_socket, assignee_socket):
            event = socket.receive_json()
            assert event["type"] == "task.updated"
            assert event["task_id"] == str(task["id"])
            assert event["version"] == renamed_body["version"]
            assert event["task"]["title"] == "Live updates delivered"
            assert event["task"]["assignee_email"] == "share-assignee@example.com"

        # An assignee status write is published through the same path.
        done = client.patch(
            f"{TASKS_PATH}/{task['id']}",
            headers=_headers(assignee_token, if_match=str(renamed_body["etag"])),
            json={"status": "done"},
        )
        assert done.status_code == 200, done.text
        done_body = cast(dict[str, object], done.json())
        for socket in (owner_socket, assignee_socket):
            event = socket.receive_json()
            assert event["type"] == "task.updated"
            assert event["task"]["status"] == "done"
            assert event["version"] == done_body["version"]

        deleted = client.delete(
            f"{TASKS_PATH}/{task['id']}",
            headers=_headers(owner_token, if_match=str(done_body["etag"])),
        )
        assert deleted.status_code == 200, deleted.text
        deleted_body = cast(dict[str, object], deleted.json())
        for socket in (owner_socket, assignee_socket):
            event = socket.receive_json()
            assert event["type"] == "task.deleted"
            assert event["task_id"] == str(task["id"])
            assert event["version"] == deleted_body["version"]
            assert event["task"]["deleted_at"] is not None


@pytest.mark.integration
def test_websocket_unsubscribe_stops_delivery(
    sharing_client: tuple[TestClient, CapturingSharingMailer],
) -> None:
    client, _mailer = sharing_client
    owner_token, _ = _household(client)["owner"]
    task, etag = _create_task(client, owner_token)

    with client.websocket_connect(f"{WS_PATH}?token={owner_token}") as socket:
        socket.send_json({"type": "subscribe", "task_ids": [str(task["id"])]})
        assert socket.receive_json()["type"] == "subscribed"

        socket.send_json({"type": "unsubscribe", "task_ids": [str(task["id"])]})
        assert socket.receive_json() == {
            "type": "unsubscribed",
            "task_ids": [str(task["id"])],
        }

        renamed = client.patch(
            f"{TASKS_PATH}/{task['id']}",
            headers=_headers(owner_token, if_match=etag),
            json={"title": "Nobody is listening"},
        )
        assert renamed.status_code == 200, renamed.text

        socket.send_json({"type": "ping"})
        assert socket.receive_json() == {"type": "pong"}
