# TaskFlow Frontend

React, Vite, TypeScript, and Tailwind CSS client for the Task Management application.

## Local development

Copy `.env.example` to `.env.local`, then keep the API hostname aligned with the Vite hostname:

```powershell
Copy-Item .env.example .env.local
npm ci
npm run dev
```

The default application URL is `http://127.0.0.1:5173`, and the default API base URL is
`http://127.0.0.1:8000/api/v1`. Do not casually mix `localhost` and `127.0.0.1`; refresh cookies
are host-only by design.

## Authentication architecture

- `/login` and `/register` are public-only routes.
- `/app` is protected and redirects anonymous visitors to login.
- Access JWTs exist only in React memory and are never written to browser storage.
- Reloads restore the session through the rotating HttpOnly refresh cookie.
- Refresh and logout copy the readable `task_csrf` cookie into `X-CSRF-Token`.
- Concurrent refreshes share one promise, preventing React Strict Mode or simultaneous requests
  from replaying a single-use refresh token.
- Authenticated API requests retry once after a `401` using a freshly rotated session.
- Network failures, API validation messages, and logout failures remain visible and recoverable.

## Task dashboard

The protected `/app` route provides a responsive task-management workspace with:

- Task creation, editing, completion/reopening, and confirmed deletion.
- Debounced search plus status, priority, due-date, sorting, and pagination controls.
- First-use, filtered-empty, loading, refresh, and recoverable error states.
- Local-time due-date entry with UTC API serialization.
- Exact ETag replay for updates and deletes. A `412 Precondition Failed` response preserves the
  user's edit draft and requires an explicit choice before applying it over the latest version.
- Per-task pending states, accessible dialogs, keyboard focus management, and live announcements.

The frontend consumes `/api/v1/tasks` through the authenticated request layer, so expired access
tokens retain the same single-refresh-and-retry behavior as the rest of the application.

## Quality checks

```powershell
npm run format:check
npm run lint
npm run typecheck
npm test
npm run test:coverage
npm run build
npm audit --audit-level=high
```

Component and API-client tests cover registration, login, protected routing, Strict Mode session
restoration, CSRF logout, automatic refresh/retry, task request mapping, task-form conversion,
ETag handling, dashboard mutations, error handling, environment validation, and cookie parsing.

## End-to-end tests

With the migrated API running at `http://127.0.0.1:8000`, install Chromium once and run the
real-browser flow:

```powershell
npx playwright install chromium
npm run test:e2e
```

The suite starts Vite automatically and covers registration, logout/login, rotating-session
restoration, and task creation, editing, completion, filtering, search, and deletion. Override
`E2E_BASE_URL`, `E2E_API_ORIGIN`, or `VITE_API_BASE_URL` only when testing an equivalent stack.

The production image builds the client with `/api/v1` and serves it through unprivileged Nginx,
which proxies `/api/` to FastAPI on the same origin. See the repository's
[operations guide](../docs/OPERATIONS.md) for the supported deployment contract.
