# Task Management API

FastAPI service for the Task Management application.

## Local development

1. Copy `.env.example` to `.env` and replace the development secrets.
2. Create a Python 3.12, 3.13, or 3.14 virtual environment.
3. Install the package with its development dependencies:

   ```shell
   python -m pip install -e ".[dev]"
   ```

4. Start PostgreSQL from the repository root, then run:

   ```shell
   uvicorn app.main:app --reload
   ```

The liveness and readiness endpoints are available at `/health/live` and
`/health/ready`. Interactive API documentation is available at `/docs` in
non-production environments when `TASK_API_API_DOCS_ENABLED` is enabled.

All backend environment variables use the `TASK_API_` prefix. Run
`pip-audit --skip-editable` after installing development dependencies to scan
all third-party packages in the resolved environment.
