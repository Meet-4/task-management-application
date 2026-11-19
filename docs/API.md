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

## Error behavior

- Registration returns `409` when the normalized email is already registered.
- Login returns the same `401` response for an unknown email, incorrect password, or
  inactive account.
- Missing, malformed, expired, revoked, or replayed sessions return a generic `401`.
- Invalid CSRF proof returns `403`.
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
