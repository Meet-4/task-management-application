# Task Management Application

A production-quality full-stack task management application built with React, FastAPI, and PostgreSQL.

## Stack

- Frontend: React, Vite, TypeScript, and Tailwind CSS
- Backend: Python, FastAPI, SQLAlchemy, and Alembic
- Database: PostgreSQL
- Authentication: short-lived JWT access tokens with rotating refresh sessions
- Testing: Pytest, Vitest, React Testing Library, and Playwright

## Project status

The application now has its complete core product flow: responsive registration and login,
protected React routes, in-memory access tokens, rotating-session restoration, and a responsive
task dashboard backed by the FastAPI task API. Users can create, search, filter, sort, paginate,
edit, complete, reopen, and delete their own tasks. Task edits and deletions use ETags to prevent
one browser from silently overwriting a newer change from another session.

Release hardening is also in place: real-stack Playwright coverage, GitHub Actions CI, automated
dependency updates, hardened non-root containers, a migration-gated production Compose profile,
and a production operations runbook.

## Structure

```text
.
|-- frontend/
|-- backend/
|-- docs/
|-- .github/
|-- compose.production.yml
|-- compose.yml
`-- README.md
```

## Prerequisites

- Node.js 20.19 or newer
- Docker Desktop with Docker Compose
- Python 3.12 through 3.14 only if you want to run the API outside Docker

## Local setup

1. Create local environment files. These files are ignored by Git:

   ```powershell
   Copy-Item .env.example .env
   Copy-Item frontend/.env.example frontend/.env.local
   ```

2. Replace `POSTGRES_PASSWORD` and `TASK_API_JWT_SECRET_KEY` in the root `.env` with
   long random values. Hex-encoded random values are URL-safe for the local database URL.

3. Build the API image and start PostgreSQL:

   ```powershell
   docker compose build api
   docker compose up -d postgres
   ```

4. Apply the database migrations, then start the API:

   ```powershell
   docker compose run --rm api alembic upgrade head
   docker compose up -d api
   ```

5. Install and start the frontend:

   ```powershell
   Set-Location frontend
   npm ci
   npm run dev
   ```

The frontend is served at `http://127.0.0.1:5173`. The API is served at
`http://127.0.0.1:8000`, with Swagger UI at `/docs`, ReDoc at `/redoc`, and
liveness/readiness checks at `/health/live` and `/health/ready`.

Authentication endpoints live under `/api/v1/auth`, and task endpoints live under
`/api/v1/tasks`. See the [API guide](docs/API.md) for requests, responses, filtering,
concurrency control, cookie rotation, CSRF handling, and production requirements.

The frontend exposes `/login`, `/register`, and the protected `/app` route. The task dashboard
supports server-side search, status/priority/due-date filters, sorting, pagination, and safe
conflict resolution. Keep the frontend and API hostnames consistent during local development
(`127.0.0.1` by default), because host-only refresh cookies intentionally do not move between
`localhost` and `127.0.0.1`.

## Install as an app (PWA)

The frontend ships a web app manifest and a hand-written service worker, so TaskFlow installs
like a native app on desktop and mobile:

- **Install** — open the deployed app in Chrome, Edge, or Safari and choose _Install_ /
  _Add to Home Screen_ from the browser menu. The app then launches in its own window
  (standalone display) with the TaskFlow mark as its icon.
- **Offline shell** — the service worker precaches the app shell (`index.html`,
  `offline.html`, the manifest, and the icons) and keeps hashed build assets in a
  self-maintained cache using stale-while-revalidate. Open the installed app without a
  connection and the shell still loads; navigations that fail while the browser reports it
  is offline fall back to a small offline page.
- **API calls are never cached.** Task data always comes straight from the API, so no task
  content or credentials are stored by the service worker.
- **Offline banner** — when the browser goes offline, a fixed banner announces it politely
  (`aria-live`). When connectivity returns, the banner shows a reconnecting state, refetches
  the current task list, and dismisses itself once the reload settles.
- **Updates** — each deploy bumps the service worker cache version; the previous cache is
  deleted when the new worker activates.

The service worker only registers in production builds (`import.meta.env.PROD`), so the dev
server and the Playwright e2e stack never load it.

## Database schema and migrations

PostgreSQL stores users, their tasks, and revocable refresh-token sessions. A user owns
many tasks and authentication sessions; database foreign keys cascade those records when
the owning user is removed. Task status and priority use PostgreSQL enums, and task rows
carry a version number for optimistic concurrency control.

Run Alembic from the `backend/` directory when developing outside Docker:

```powershell
Copy-Item .env.example .env
python -m pip install -e ".[dev]"
alembic upgrade head
alembic current
```

The database credentials in `backend/.env` must match the PostgreSQL credentials in the
root `.env`. To create a schema change, update the SQLAlchemy models and then run:

```powershell
alembic revision --autogenerate -m "describe the schema change"
alembic check
```

Always review an autogenerated revision before applying it. In a deployed environment,
run `alembic upgrade head` as a release step before starting the new API version. Do not
run Alembic against a database backup or test URL that you have not verified.

## Quality checks

Frontend checks run from `frontend/`:

```powershell
npm run format:check
npm run lint
npm run typecheck
npm test
npm run test:coverage
npm run build
npm run test:e2e
```

Backend checks run from `backend/` in a supported Python environment:

```powershell
python -m pip install -e ".[dev]"
ruff check .
mypy app tests
pytest --cov=app --cov-report=term-missing
pip-audit --skip-editable
```

Migration integration tests require a separate PostgreSQL database whose name ends in
`_test`; they intentionally upgrade and downgrade that database. With the default local
credentials, create it once and run the integration suite as follows:

```powershell
docker compose exec postgres createdb -U task_app task_management_test
$env:TASK_API_TEST_DATABASE_URL = "postgresql+asyncpg://task_app:replace-with-a-long-random-local-password@localhost:5432/task_management_test"
Set-Location backend
pytest -m integration
```

Use the password and username from your root `.env`, URL-encoding the password when
necessary. Never point `TASK_API_TEST_DATABASE_URL` at development, staging, or production
data.

The Playwright suite expects the migrated API at `http://127.0.0.1:8000`; its configuration starts
the Vite frontend automatically. Install Chromium once with `npx playwright install chromium`.

## Production deployment

The reference production deployment serves the static frontend and `/api/` from one origin,
keeps PostgreSQL and FastAPI on an internal network, applies migrations before API startup, and
runs the application containers as non-root with read-only filesystems. Copy
`production.env.example` outside the repository, replace every placeholder, and place a TLS edge
in front of the loopback-bound web service.

See the [production operations guide](docs/OPERATIONS.md) for deployment, secrets, migrations,
health checks, backup and restore, monitoring, incident response, rollback, and scaling guidance.

## Security notes

- Never commit `.env` files or real credentials.
- Local services bind to the loopback interface by default.
- The API rejects unsafe production defaults, documented placeholder secrets, wildcard hosts,
  insecure cookies, and non-HTTPS production CORS origins at startup.
- Authentication secrets in the examples are placeholders and must be replaced.
- Passwords use Argon2id; raw refresh tokens are kept in HttpOnly cookies and only their
  SHA-256 digests are stored in PostgreSQL.
- Password changes, one-time email reset tokens, temporary account lockouts, and log-out-all
  session revocation are supported. Raw reset credentials are never stored.
- The browser keeps access tokens in React memory rather than `localStorage`; reloads use the
  rotating HttpOnly refresh cookie with signed double-submit CSRF proof.
- Login, registration, and password-recovery traffic is protected by a bounded per-process rate
  limiter. Multi-replica public deployments still require a shared gateway or distributed limiter.
- Task updates and deletions replay the exact server-issued ETag in `If-Match`; `412` conflicts
  require an explicit user decision and are never overwritten automatically.
- CI runs frontend, backend, PostgreSQL integration, migration-parity, audit, and real-browser
  checks on every pull request and push to `main`.
