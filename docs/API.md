# Task Management API

The FastAPI service exposes interactive OpenAPI documentation at `/docs`, ReDoc at
`/redoc`, and its machine-readable schema at `/openapi.json` when
`TASK_API_API_DOCS_ENABLED=true`.

Local base URL: `http://127.0.0.1:8000`

## Authentication endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/auth/register` | Create an account and authentication session. |
| `POST` | `/api/v1/auth/login` | Authenticate an existing account. |
| `POST` | `/api/v1/auth/refresh` | Rotate the refresh session and issue a new access token. |
| `POST` | `/api/v1/auth/logout` | Revoke the current refresh session and clear its cookies. |
| `POST` | `/api/v1/auth/logout-all` | Revoke every refresh session for the authenticated user. |
| `POST` | `/api/v1/auth/password/change` | Verify and replace the current password, then revoke all sessions. |
| `POST` | `/api/v1/auth/password/forgot` | Request generic email reset instructions. |
| `POST` | `/api/v1/auth/password/reset` | Consume a single-use reset token and replace the password. |
| `GET` | `/api/v1/auth/me` | Return the user represented by a valid bearer token. |

Registration accepts a normalized email address, a display name, and a 15-128 character
password. Passwords may contain spaces and Unicode; there are no arbitrary character-class
rules.

```json
{
  "email": "person@example.com",
  "display_name": "Example Person",
  "password": "a long example passphrase"
}
```

Successful registration, login, and refresh responses contain a short-lived access token:

```json
{
  "access_token": "<signed JWT>",
  "token_type": "bearer",
  "expires_in": 900,
  "user": {
    "id": "00000000-0000-0000-0000-000000000000",
    "email": "person@example.com",
    "display_name": "Example Person",
    "is_active": true,
    "created_at": "2026-11-19T00:00:00Z",
    "updated_at": "2026-11-19T00:00:00Z"
  }
}
```

Send the access token in the `Authorization` header for protected endpoints:

```text
Authorization: Bearer <access_token>
```

## Refresh cookies and CSRF

The raw refresh credential is never returned in JSON or stored in the database. It is sent
as the HttpOnly, host-only `task_refresh` cookie, restricted to `/api/v1/auth`. PostgreSQL
stores only its SHA-256 digest. Each successful refresh consumes that credential once,
creates a replacement in the same family, and retains the rotated record to detect replay.

The readable `task_csrf` cookie is a signed token bound to the current refresh-session ID.
For refresh and logout requests, the browser client must:

1. Include credentials so the cookies are sent.
2. Read `task_csrf` from `document.cookie`.
3. Copy that exact value into the `X-CSRF-Token` request header.

The API compares the cookie and header in constant time, then validates the signature and
session binding. A successful refresh rotates both cookies. Cookie-authenticated requests
without valid CSRF proof receive `403`.

In production, both cookies are `Secure`; `task_refresh` remains HttpOnly. Token-bearing
responses include `Cache-Control: no-store` and `Pragma: no-cache`.

Login failures are counted persistently per account. Reaching the configured threshold returns
`429` with `Retry-After` until the temporary lock expires. The response remains generic, and the
separate bounded in-memory limiter protects login, registration, and password-reset requests by
direct client address.

Password-reset requests always return `202` with the same message, including for unknown or
inactive accounts and delivery failures. Reset credentials are generated from 48 random bytes;
only their SHA-256 digests are stored. A new request invalidates earlier unused credentials, and a
successful reset consumes the credential, clears any login lock, and revokes every refresh session.

### Password recovery and account security

| Endpoint suffix | Authentication | JSON body | Success |
| --- | --- | --- | --- |
| `/password/change` | Bearer token | `{"current_password":"...","new_password":"..."}` | `204`, clears cookies and revokes all sessions and unused reset links. |
| `/password/forgot` | None | `{"email":"person@example.com"}` | `202` with a generic `detail` message. |
| `/password/reset` | Reset token in body | `{"token":"...","new_password":"..."}` | `204`, clears cookies and revokes all sessions and unused reset links. |
| `/logout-all` | Bearer token | No body | `204`, clears cookies and revokes all sessions. |

All suffixes above are relative to `/api/v1/auth`. New passwords must contain 15–128
characters and differ from the current password. Invalid current passwords, reused passwords,
and invalid, expired, or consumed reset tokens return `400`. Invalid request fields return
`422`; invalid bearer sessions return `401`. Recovery responses are not cacheable.
Login and recovery rate limits return `429` with `Retry-After` in seconds, exposed to
cross-origin browser clients. Reset links expire after 30 minutes by default.

Session creation, rotation, and account-wide revocation are serialized per user, so a
concurrent refresh cannot preserve an older session through password change or logout-all.

## Task endpoints

All task routes require a live bearer access token and operate only on the authenticated
user's rows.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/tasks` | Create a task, optionally assigned to another user. |
| `GET` | `/api/v1/tasks` | List, filter, sort, and paginate tasks. |
| `GET` | `/api/v1/tasks/shared` | List the tasks other users assigned to the caller. |
| `GET` | `/api/v1/tasks/stats` | Read the authenticated user's task statistics. |
| `GET` | `/api/v1/tasks/{task_id}` | Read one owned or shared task. |
| `PATCH` | `/api/v1/tasks/{task_id}` | Partially update a task at a known version. |
| `DELETE` | `/api/v1/tasks/{task_id}` | Delete a task at a known version. |

Create requests require a title. Description, status, priority, recurrence, and due date are
optional:

```json
{
  "title": "Prepare release",
  "description": "Verify the deployment checklist",
  "status": "todo",
  "priority": "high",
  "recurrence": "weekly",
  "due_at": "2027-01-15T09:30:00+05:30"
}
```

Titles are trimmed and limited to 200 characters; descriptions are trimmed and limited to
10,000 characters. Blank descriptions become `null`. Status is one of `todo`, `in_progress`,
or `done`; priority is one of `low`, `medium`, or `high`; recurrence is one of `none`, `daily`,
`weekly`, or `monthly` and defaults to `none`. Due dates must include a timezone offset and
are returned in UTC. Defaults are `todo` and `medium`.

A task representation includes its owner, version, timestamps, and an opaque strong entity
tag:

```json
{
  "id": "c700475d-8f0a-4f06-b7de-bb1754c131f7",
  "owner_id": "d628a701-dc00-465f-b81a-cea73cf40a40",
  "assignee_id": "2f1c46f8-52ea-4a0e-8f6d-38e94db1c12c",
  "assignee_email": "assignee@example.com",
  "title": "Prepare release",
  "description": "Verify the deployment checklist",
  "status": "todo",
  "priority": "high",
  "recurrence": "none",
  "due_at": "2027-01-15T04:00:00Z",
  "version": 1,
  "created_at": "2026-11-19T10:00:00Z",
  "updated_at": "2026-11-19T10:00:00Z",
  "etag": "\"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v1\""
}
```

Create, detail, and successful update responses also return this value in the `ETag`
header. The browser may read `ETag` and `Location` through CORS. List items carry their own
`etag` so the dashboard can mutate them without an extra detail request.

### Recurring tasks

When a task whose recurrence is not `none` transitions from a not-done status to `done`
through `PATCH`, the API also creates its next instance in the same transaction and returns
that identifier:

```json
{
  "id": "c700475d-8f0a-4f06-b7de-bb1754c131f7",
  "status": "done",
  "recurrence": "weekly",
  "next_task_id": "8bd0f3a1-9e01-4c26-8c5f-27aa38d4b6c2",
  "...": "the completed task's remaining fields"
}
```

The regenerated task is a fresh `todo` row with the same title, description, priority, and
recurrence. Its due date is the completed task's original `due_at` shifted by one day, week,
or month; when the original task had no due date, the completion time is used instead.
Monthly shifts clamp month ends sanely, so January 31 becomes February 28. Responses for
tasks without regeneration, and every non-recurring update, return `"next_task_id": null`.
Read the regenerated task with `GET /api/v1/tasks/{next_task_id}` to show its due date.

### Statistics

`GET /api/v1/tasks/stats` aggregates the authenticated user's tasks. Completions are bucketed
by UTC calendar day using the `updated_at` of tasks currently marked `done`:

```json
{
  "completion_rate_30d": 66.7,
  "current_streak": 3,
  "activity_7d": [
    { "day": "2027-03-18", "completed": 0 },
    { "day": "2027-03-19", "completed": 2 },
    { "day": "2027-03-20", "completed": 0 },
    { "day": "2027-03-21", "completed": 4 },
    { "day": "2027-03-22", "completed": 1 },
    { "day": "2027-03-23", "completed": 0 },
    { "day": "2027-03-24", "completed": 3 }
  ],
  "overdue_count": 2,
  "open_by_priority": { "low": 5, "medium": 1, "high": 2 }
}
```

- `completion_rate_30d`: tasks currently `done` with an `updated_at` in the last 30 days,
  divided by tasks created in the last 30 days, capped at `100.0`; `0.0` when nothing was
  created.
- `current_streak`: consecutive UTC days, ending today or yesterday, each with at least one
  completed task.
- `activity_7d`: exactly seven entries, oldest to newest, each labelled with its UTC day.
- `overdue_count`: not-done tasks whose `due_at` is in the past.
- `open_by_priority`: not-done counts for every priority, always including all three keys.

### Listing and filtering

`GET /api/v1/tasks` accepts these query parameters:

| Parameter | Values and behavior |
| --- | --- |
| `status` | `todo`, `in_progress`, or `done` |
| `priority` | `low`, `medium`, or `high` |
| `due_from` / `due_to` | Inclusive timezone-aware ISO 8601 bounds |
| `search` | Case-insensitive literal search of title and description, 1-100 characters |
| `tag_id` | UUID of one of the authenticated user's tags; only tasks carrying that tag are returned. Unknown or foreign ids return an empty list. |
| `page` | Positive page number; default `1` |
| `page_size` | `1`-`100`; default `20` |
| `sort_by` | `created_at`, `updated_at`, `due_at`, or `title`; default `updated_at` |
| `sort_order` | `asc` or `desc`; default `desc` |

Ordering is deterministic, and tasks without due dates sort after dated tasks in both
directions. The response shape is:

```json
{
  "items": [],
  "total": 0,
  "page": 1,
  "page_size": 20,
  "pages": 0
}
```

### Safe updates and deletes

`PATCH` accepts any non-empty subset of the create fields. `description` and `due_at` may be
set to `null`; title, status, priority, and recurrence may not. `PATCH` and `DELETE` require
the exact single strong validator from the latest representation:

```text
If-Match: "task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v1"
```

The validator is opaque: clients should store and replay the returned value instead of
constructing or modifying it. Weak validators, wildcard validators, validator lists, and a
validator belonging to another task are rejected. The API atomically compares the owner,
task identifier, and version before writing, then increments the version on a successful
update.

- Missing `If-Match` returns `428 Precondition Required`.
- Malformed or wrong-resource `If-Match` returns `400 Bad Request`.
- A stale version returns `412 Precondition Failed` with the current `ETag` header.
- Missing tasks, task IDs owned by another user, and tasks not shared with the caller all
  return `404 Not Found`.
- A successful delete returns `200 OK` with the deleted representation and its new `ETag`.

### Task sharing

Create and update requests accept `assignee_email` to share a task with exactly one other
registered user. Only the task owner may set it. Assigning or clearing the assignment is an
edit like any other: it must pass the same `If-Match` precondition and it bumps `version` by
one. On assignment the server sends the assignee a notification email through the transactional
mailer; email delivery happens after the HTTP response and never fails the request.

```json
{ "assignee_email": "assignee@example.com" }
```

- The email is trimmed and must resolve to a registered, active user; unknown addresses are
  rejected with `422 Unprocessable Content` and do not reveal whether an account exists.
- An empty string or `null` clears the assignment. Leaving the field out entirely keeps it.
- Responses expose `assignee_id` and `assignee_email` (`null` when unassigned). Deleting the
  assignee's account clears `assignee_id` (ON DELETE SET NULL) and leaves the owner's task
  intact.

Shared visibility rules:

- The assignee can `GET /api/v1/tasks/{task_id}` and receives the full representation with
  its `ETag`, but never sees the owner's other tasks.
- `GET /api/v1/tasks/shared` lists the tasks assigned to the caller using the same filters,
  sorting, and pagination as the owned-task listing. It never returns the caller's own tasks.
- The assignee may `PATCH` only the `status` field (completing a shared task); any other
  field, including `assignee_email`, returns `403 Forbidden`.
- `DELETE`, restore, subtask, and tag operations stay owner-scoped: the assignee receives
  `404 Not Found` for all of them.
- Version conflicts (`412`) apply to assignee writes exactly as to owner writes, so shared
  completion is safe under concurrent edits.

## Live task updates

`GET /api/v1/ws/tasks` upgrades to an authenticated WebSocket channel. Browsers cannot set
headers on a WebSocket handshake, so the access token is passed as a query parameter:

```text
GET /api/v1/ws/tasks?token=<access token>
```

The token is validated exactly like a bearer header: expired, revoked, or malformed tokens
receive one JSON error frame and the socket closes with code `1008`. After connecting the
client sends JSON control messages:

```json
{ "type": "subscribe", "task_ids": ["c700475d-8f0a-4f06-b7de-bb1754c131f7"] }
{ "type": "unsubscribe", "task_ids": ["c700475d-8f0a-4f06-b7de-bb1754c131f7"] }
```

Only task ids the connection's user owns or is assigned to are accepted; every other id is
listed in the reply's `rejected` array without revealing anything about the task. The server
acknowledges with `{"type": "subscribed", "task_ids": [...], "rejected": [...]}` (and an
`unsubscribed` echo). `{"type": "ping"}` answers with `{"type": "pong"}`.

Whenever a subscribed task is updated, restored, or deleted through the service layer, the
server pushes one JSON frame with the new snapshot and version:

```json
{
  "type": "task.updated",
  "task_id": "c700475d-8f0a-4f06-b7de-bb1754c131f7",
  "version": 2,
  "task": { "id": "c700475d-8f0a-4f06-b7de-bb1754c131f7", "status": "done", "...": "..." }
}
```

`type` is `task.updated` for updates and restores, `task.deleted` after a soft delete. The
`task` object is the same representation the REST endpoints return. Frame fan-out is
per-process (see docs/OPERATIONS.md); clients should still refresh on reconnect.

## Subtask endpoints

Every task can carry an ordered checklist. Subtask writes are task writes: they require
the same single strong task validator in `If-Match`, and the task version advances once
per successful subtask create, update, or delete. Responses return the new validator in
the `ETag` header, including `204 No Content` deletes.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/tasks/{task_id}/subtasks` | List a task's checklist in display order. |
| `POST` | `/api/v1/tasks/{task_id}/subtasks` | Append a checklist entry. |
| `PATCH` | `/api/v1/tasks/{task_id}/subtasks/{subtask_id}` | Rename, move, or complete one entry. |
| `DELETE` | `/api/v1/tasks/{task_id}/subtasks/{subtask_id}` | Remove one entry. |

Create accepts a trimmed 1-200 character `title` and an optional non-negative `position`;
omitted positions append after the current last entry:

```json
{
  "title": "Draft the release notes",
  "position": 0,
  "is_done": false,
  "task_id": "c700475d-8f0a-4f06-b7de-bb1754c131f7",
  "id": "a1b2c3d4-0001-4001-8001-000000000001",
  "created_at": "2026-11-24T10:00:00Z",
  "updated_at": "2026-11-24T10:00:00Z"
}
```

`PATCH` accepts any non-empty subset of `title`, `position`, and `is_done`; none of them
may be null. Listing, creating, and updating return `SubtaskResponse` bodies, while delete
returns `204 No Content` with the new task validator. A missing task returns `404`; a
missing subtask returns `404`; both stay invisible across owners.

## Tag endpoints

Tags are colored labels scoped to one owner. Name and color are trimmed on input; colors
are lowercase seven-character hexadecimal values such as `#64748b`, which is also the
default.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/tags` | List the caller's tags alphabetically. |
| `POST` | `/api/v1/tags` | Create a tag. |
| `GET` | `/api/v1/tags/{tag_id}` | Return one tag. |
| `PATCH` | `/api/v1/tags/{tag_id}` | Rename or recolor one tag. |
| `DELETE` | `/api/v1/tags/{tag_id}` | Delete a tag and detach it everywhere. |
| `GET` | `/api/v1/tasks/{task_id}/tags` | List the tags attached to a task. |
| `PUT` | `/api/v1/tasks/{task_id}/tags/{tag_id}` | Attach a tag to a task. |
| `DELETE` | `/api/v1/tasks/{task_id}/tags/{tag_id}` | Detach a tag from a task. |

Tag CRUD uses the same error contract as tasks: duplicate names return `409`, foreign
tags return `404`, and validation failures return `422`. Attachment and detachment are
task writes: they require the task's current strong validator in `If-Match` and advance
the task version once per new attachment, returning the new validator in `ETag`
(including `204 No Content` detaches). Re-attaching an already-attached tag is idempotent
and leaves the version unchanged; detaching a tag that is not attached returns `404`.

## Error behavior

- Registration returns `409` when the normalized email is already registered.
- Login returns the same `401` response for an unknown email, incorrect password, or
  inactive account.
- Missing, malformed, expired, revoked, or replayed sessions return a generic `401`.
- Invalid CSRF proof returns `403`.
- Temporary account and client limits return `429` with `Retry-After`.
- Invalid, expired, or consumed reset credentials return a generic `400`.
- Task writes enforce the `If-Match` preconditions described above.
- Request validation failures return FastAPI's structured `422` response.

## Production authentication checklist

- Generate `TASK_API_JWT_SECRET_KEY` from at least 32 random bytes, such as a 64-character
  hexadecimal value, and store it in a secret manager.
- Terminate TLS before the API and keep `TASK_API_COOKIE_SECURE=true`.
- Configure exact CORS origins and trusted hosts; wildcard production CORS origins are
  rejected.
- Configure the public HTTPS reset URL and SMTP host, sender, TLS mode, and credentials. Keep SMTP
  credentials in the same secret manager as database and JWT secrets.
- Apply shared rate limits for registration and login at the API gateway or another
  distributed store. A per-process limiter is not sufficient across replicas.
- Apply `alembic upgrade head` before starting a new API release.
- Never log passwords, access tokens, refresh cookies, or CSRF values.
