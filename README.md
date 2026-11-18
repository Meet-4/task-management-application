# Task Management Application

A production-quality full-stack task management application built with React, FastAPI, and PostgreSQL.

## Planned stack

- Frontend: React, Vite, TypeScript, and Tailwind CSS
- Backend: Python, FastAPI, SQLAlchemy, and Alembic
- Database: PostgreSQL
- Authentication: short-lived JWT access tokens with rotating refresh sessions
- Testing: Pytest, Vitest, React Testing Library, and Playwright

## Project status

The repository foundation is in place. It includes a tested React frontend scaffold,
a FastAPI service foundation, and a Docker Compose PostgreSQL development environment.
Authentication and task features will be delivered in the next milestones.

## Structure

```text
.
|-- frontend/
|-- backend/
|-- docs/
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

3. Start PostgreSQL and the API:

   ```powershell
   docker compose up --build -d
   ```

4. Install and start the frontend:

   ```powershell
   Set-Location frontend
   npm install
   npm run dev
   ```

The frontend is served at `http://127.0.0.1:5173`. The API is served at
`http://127.0.0.1:8000`, with Swagger UI at `/docs`, ReDoc at `/redoc`, and
liveness/readiness checks at `/health/live` and `/health/ready`.

## Quality checks

Frontend checks run from `frontend/`:

```powershell
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
```

Backend checks run from `backend/` in a supported Python environment:

```powershell
python -m pip install -e ".[dev]"
ruff check .
mypy app tests
pytest --cov=app --cov-report=term-missing
pip-audit --skip-editable
```

## Security notes

- Never commit `.env` files or real credentials.
- Local services bind to the loopback interface by default.
- The API rejects unsafe production defaults at startup.
- Authentication secrets in the examples are placeholders and must be replaced.

Detailed migrations, authentication, API usage, testing, and deployment documentation
will be expanded alongside the corresponding milestones.
