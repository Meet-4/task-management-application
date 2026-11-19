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

## Task endpoints

All task routes require a live bearer access token and operate only on the authenticated
user's rows.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/tasks` | Create a task. |
| `GET` | `/api/v1/tasks` | List, filter, sort, and paginate tasks. |
| `GET` | `/api/v1/tasks/{task_id}` | Read one task. |
| `PATCH` | `/api/v1/tasks/{task_id}` | Partially update a task at a known version. |
| `DELETE` | `/api/v1/tasks/{task_id}` | Delete a task at a known version. |

Create requests require a title. Description, status, priority, and due date are optional:

```json
{
  "title": "Prepare release",
  "description": "Verify the deployment checklist",
  "status": "todo",
  "priority": "high",
  "due_at": "2027-01-15T09:30:00+05:30"
}
```

Titles are trimmed and limited to 200 characters; descriptions are trimmed and limited to
10,000 characters. Blank descriptions become `null`. Status is one of `todo`,
`in_progress`, or `done`, and priority is one of `low`, `medium`, or `high`. Due dates must
include a timezone offset and are returned in UTC. Defaults are `todo` and `medium`.

A task representation includes its owner, version, timestamps, and an opaque strong entity
tag:

```json
{
  "id": "c700475d-8f0a-4f06-b7de-bb1754c131f7",
  "owner_id": "d628a701-dc00-465f-b81a-cea73cf40a40",
  "title": "Prepare release",
  "description": "Verify the deployment checklist",
  "status": "todo",
  "priority": "high",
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

### Listing and filtering

`GET /api/v1/tasks` accepts these query parameters:

| Parameter | Values and behavior |
| --- | --- |
| `status` | `todo`, `in_progress`, or `done` |
| `priority` | `low`, `medium`, or `high` |
| `due_from` / `due_to` | Inclusive timezone-aware ISO 8601 bounds |
| `search` | Case-insensitive literal search of title and description, 1-100 characters |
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
set to `null`; title, status, and priority may not. `PATCH` and `DELETE` require the exact
single strong validator from the latest representation:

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
- Missing tasks and task IDs owned by another user both return `404 Not Found`.
- A successful delete returns `204 No Content`.

## Error behavior

- Registration returns `409` when the normalized email is already registered.
- Login returns the same `401` response for an unknown email, incorrect password, or
  inactive account.
- Missing, malformed, expired, revoked, or replayed sessions return a generic `401`.
- Invalid CSRF proof returns `403`.
- Task writes enforce the `If-Match` preconditions described above.
- Request validation failures return FastAPI's structured `422` response.

## Production authentication checklist

- Generate `TASK_API_JWT_SECRET_KEY` from at least 32 random bytes, such as a 64-character
  hexadecimal value, and store it in a secret manager.
- Terminate TLS before the API and keep `TASK_API_COOKIE_SECURE=true`.
- Configure exact CORS origins and trusted hosts; wildcard production CORS origins are
  rejected.
- Apply shared rate limits for registration and login at the API gateway or another
  distributed store. A per-process limiter is not sufficient across replicas.
- Apply `alembic upgrade head` before starting a new API release.
- Never log passwords, access tokens, refresh cookies, or CSRF values.
