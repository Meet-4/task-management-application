# Task Management API

FastAPI service for the Task Management application.

## Local development

1. Copy `.env.example` to `.env` and replace the development secrets. The database
   credentials in its URL must match the PostgreSQL credentials in the root `.env`.
2. Create a Python 3.12, 3.13, or 3.14 virtual environment.
3. Install the package with its development dependencies:

   ```shell
   python -m pip install -e ".[dev]"
   ```

4. Start PostgreSQL from the repository root, apply the schema, then run the API:

   ```shell
   alembic upgrade head
   uvicorn app.main:app --reload
   ```

The liveness and readiness endpoints are available at `/health/live` and
`/health/ready`. Interactive API documentation is available at `/docs` in
non-production environments when `TASK_API_API_DOCS_ENABLED` is enabled.

All backend environment variables use the `TASK_API_` prefix. Run
`pip-audit --skip-editable` after installing development dependencies to scan
all third-party packages in the resolved environment.

## Authentication API

Authentication routes are mounted at `/api/v1/auth`:

- `POST /register` creates a user and initial refresh session.
- `POST /login` verifies an Argon2id password hash.
- `POST /refresh` atomically rotates a single-use refresh token.
- `POST /logout` revokes the current refresh session.
- `GET /me` validates the bearer JWT and its live database session.

Access JWTs are short-lived and must be sent as `Authorization: Bearer <token>`. Refresh
credentials are opaque, stored only as SHA-256 hashes, and delivered through the HttpOnly
`task_refresh` cookie. Refresh and logout also require the readable `task_csrf` cookie to
match `X-CSRF-Token`; the signed value is bound to the refresh-session ID.

See [`../docs/API.md`](../docs/API.md) for the complete HTTP contract and production
checklist. Before public deployment, configure shared rate limiting for registration and
login at a gateway or distributed store.

Production mode also rejects development or documented placeholder secrets, insecure cookies,
wildcard trusted hosts, wildcard CORS, and non-HTTPS CORS origins. The reference deployment uses
same-origin browser traffic and therefore disables CORS entirely.

## Task API

Authenticated task routes are mounted at `/api/v1/tasks`:

- `POST /api/v1/tasks` creates a task.
- `GET /api/v1/tasks` returns the current user's filtered, sorted, paginated tasks.
- `GET /api/v1/tasks/{task_id}` returns one owner-visible task.
- `PATCH /api/v1/tasks/{task_id}` applies a partial update.
- `DELETE /api/v1/tasks/{task_id}` removes a task.

Every query and mutation is owner-scoped; another user's task identifier is reported as
`404`, not `403`. Task representations include an opaque strong `etag`. Send that exact
value in `If-Match` for `PATCH` and `DELETE`; missing, malformed, and stale validators return
`428`, `400`, and `412`, respectively. Updates and deletes compare the owner, identifier, and
version in one atomic PostgreSQL statement to prevent lost updates.

The list route supports status, priority, due-date range, literal text search, pagination,
and deterministic sorting. See [`../docs/API.md`](../docs/API.md) for the complete parameter
and response contract.

## Database schema

The SQLAlchemy model layer contains three related tables:

- `users` stores normalized account identities and password hashes.
- `tasks` belongs to a user, uses database-backed status and priority enums, and includes
  a version counter for optimistic updates.
- `auth_sessions` belongs to a user and stores hashed refresh tokens plus rotation,
  expiration, and revocation state.

User foreign keys use `ON DELETE CASCADE`. Constraints enforce normalized values and
valid timestamp/token state, while owner, status, due-date, session-family, and expiration
indexes support expected API access patterns.

## Alembic migrations

Alembic reads `TASK_API_DATABASE_URL` through the application settings layer; credentials
are never stored in `alembic.ini`. Run migration commands from this directory:

```shell
alembic upgrade head
alembic current
alembic history
```

For a model change, generate and inspect a candidate revision before applying it:

```shell
alembic revision --autogenerate -m "describe the schema change"
alembic check
alembic upgrade head
```

Autogeneration is a starting point, not a substitute for reviewing upgrade and downgrade
operations. Apply migrations as a release step before starting a newly deployed API. From
the repository root, the equivalent container command is:

```shell
docker compose run --rm api alembic upgrade head
```

## Migration integration tests

Migration tests upgrade, inspect, downgrade, and re-upgrade their target database. They
refuse a URL unless its database name ends in `_test`. Create a dedicated database and set
the explicit test URL before running them:

```powershell
docker compose exec postgres createdb -U task_app task_management_test
$env:TASK_API_TEST_DATABASE_URL = "postgresql+asyncpg://task_app:replace-with-a-long-random-local-password@localhost:5432/task_management_test"
Set-Location backend
pytest -m integration
```

Replace the sample credentials with the values in the root `.env` and URL-encode special
characters in the password. Never use a development, staging, or production database for
this test.

## Production operations

The backend image is built in two stages, runs as a non-root user, and contains only runtime
dependencies plus Alembic migrations. The production Compose profile runs `alembic upgrade head`
as a one-shot gate before starting the API.

See [`../docs/OPERATIONS.md`](../docs/OPERATIONS.md) for the complete deployment, backup, restore,
monitoring, incident-response, and rollback procedures.
