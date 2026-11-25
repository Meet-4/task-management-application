# Production operations guide

This runbook covers the Docker Compose production profile in `compose.production.yml`. It is a
single-host reference deployment for TaskFlow. For multi-host or high-availability deployments,
use a managed PostgreSQL service, an orchestrator, centralized secrets, and a shared edge rate
limiter while preserving the same container contracts.

## Runtime architecture

```text
Internet
   |
TLS edge / load balancer
   |
127.0.0.1:8080 -> unprivileged Nginx web container
                     |-- static React application
                     `-- /api/* -> FastAPI container -> PostgreSQL
```

The browser uses `/api/v1` on the same origin as the frontend. This is important: refresh and CSRF
cookies remain host-only, and Nginx forwards `Set-Cookie` without rewriting it. PostgreSQL and the
API are available only on an internal Docker network. The web port binds to loopback by default so
a host-level TLS proxy can be the only public listener.

## Prerequisites

- A Linux host with a supported Docker Engine and Compose plugin.
- A DNS name and TLS termination in front of the loopback web port.
- Encrypted, off-host storage for database backups.
- A log collector for container stdout/stderr.
- A shared gateway or distributed rate limiter for public authentication traffic. The API's
  in-memory limiter is an additional per-process defense, not a cross-replica control.

The TLS edge must preserve the public `Host`, overwrite `X-Forwarded-For` and
`X-Forwarded-Proto`, redirect HTTP to HTTPS, and add HSTS on HTTPS responses. Do not add HSTS to
the container's loopback HTTP listener.

## Production environment

Copy `production.env.example` outside the repository, for example to
`/etc/taskflow/production.env`, replace every placeholder, and set its mode to `0600`.

Generate independent database and JWT secrets with a cryptographically secure secret manager.
Use a URL-safe database password (for example, 32 random bytes encoded as hex) because Compose
also interpolates it into the async PostgreSQL URL. Never put real values in `.env`, Compose files,
CI variables printed to logs, or container images. The JWT secret is intentionally not shared with
the frontend.

The production profile enforces secure cookies, disables API documentation, disables wildcard
CORS, runs the API and web containers with read-only filesystems and dropped Linux capabilities,
and starts them as non-root users. Because browser traffic is same-origin, production CORS origins
are empty. Add an explicit origin only if a separately hosted trusted client genuinely requires it.

Authentication limits are configured with the `TASK_API_AUTH_RATE_LIMIT_*` values in
`production.env.example`. They use the direct client address seen by the API and deliberately do
not trust user-supplied forwarding headers. Keep the TLS edge's shared limiter enabled: each API
process has its own bounded in-memory window, and restarting a process clears its counters.

Password recovery additionally requires `TASK_API_PASSWORD_RESET_URL` and the
`TASK_API_SMTP_*` settings. Production startup rejects a non-HTTPS reset URL or incomplete SMTP
configuration. Unencrypted SMTP is rejected in production. Use either implicit TLS
(`SMTP_SSL=true`, `SMTP_STARTTLS=false`) or STARTTLS, never both. Treat the SMTP
password as a secret and monitor mail delivery failures without logging recipients or reset links.
Recovery messages are sent after the HTTP response, so SMTP latency does not expose account
existence. Delivery is best-effort within the API process; a restart can interrupt it. Users can
request a fresh link if mail does not arrive. Configure delivery monitoring before deployment.
Account lockout thresholds use `TASK_API_LOGIN_LOCKOUT_MAX_ATTEMPTS` and
`TASK_API_LOGIN_LOCKOUT_SECONDS`; the database preserves them across API restarts.

## First deployment

Set a shell variable for the environment-file path to keep commands consistent:

```sh
TASKFLOW_ENV=/etc/taskflow/production.env
docker compose --env-file "$TASKFLOW_ENV" -f compose.production.yml config --quiet
docker compose --env-file "$TASKFLOW_ENV" -f compose.production.yml build --pull
docker compose --env-file "$TASKFLOW_ENV" -f compose.production.yml up -d
docker compose --env-file "$TASKFLOW_ENV" -f compose.production.yml ps
```

The one-shot `migrate` service waits for PostgreSQL and runs `alembic upgrade head`. The API starts
only after migrations succeed, and the web container starts only after API readiness succeeds. A
failed migration therefore prevents the new application version from serving traffic.

Verify from the host and through the public TLS endpoint:

```sh
curl --fail --silent http://127.0.0.1:8080/healthz
curl --silent --output /dev/null --write-out '%{http_code}\n' \
  https://tasks.example.com/api/v1/auth/me
```

The unauthenticated `/api/v1/auth/me` request should return `401`; that verifies routing without
creating data. Also verify registration, login, refresh, task CRUD, logout, and SPA route fallback
with the release's end-to-end suite.

## Routine release

1. Build or pull images with an immutable `TASK_APP_VERSION` such as the Git commit SHA.
2. Run the full CI pipeline and review dependency/security reports.
3. Take and verify a fresh database backup.
4. Review the Alembic upgrade and downgrade behavior for the release.
5. Deploy with `docker compose ... up -d --build` (or pull prebuilt registry images).
6. Confirm that `migrate` exited successfully and every long-running service is healthy.
7. Run smoke tests through the public TLS endpoint and watch logs/error rates.

Inspect migration and service logs with:

```sh
docker compose --env-file "$TASKFLOW_ENV" -f compose.production.yml logs migrate
docker compose --env-file "$TASKFLOW_ENV" -f compose.production.yml logs --since 10m api web
```

Only one release process should run migrations at a time. For a larger deployment, move migration
execution into a serialized release job rather than running it in every application replica.

## Backup and restore

Create a compressed logical backup and immediately copy it to encrypted off-host storage:

```sh
docker compose --env-file "$TASKFLOW_ENV" -f compose.production.yml exec -T postgres \
  pg_dump --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --format=custom \
  > "taskflow-$(date -u +%Y%m%dT%H%M%SZ).dump"
```

When the shell does not load variables from the environment file, replace the two variable
references with the configured non-secret database username and database name. `pg_dump` reads the
password inside the container; never place it on the command line.

Restore tests are part of backup verification. Rehearse them regularly against an isolated
database and record recovery time and recovery point results. A production restore is destructive:

1. Stop web and API traffic and take a final backup if the database is reachable.
2. Provision a clean PostgreSQL database with the expected owner.
3. Run `pg_restore --clean --if-exists --no-owner` against the selected, verified backup.
4. Run `alembic upgrade head` using the application version being restored.
5. Start the API, verify readiness and data, then restore web traffic.

Never test restoration against the active production database.

## Monitoring and alerting

Collect container stdout/stderr logs centrally and retain them according to the organization's
data policy. Alert on:

- Public web health and latency.
- API `/health/live` and `/health/ready` failures.
- Sustained HTTP `5xx`, authentication `429`, and unexpected `401`/`403` increases.
- PostgreSQL availability, connections, storage, replication/backup status, and slow queries.
- Container restarts, memory pressure, filesystem exhaustion, and certificate expiry.
- Failed migrations, backup jobs, or restore-verification jobs.

Health endpoints prove process/database availability; they are not substitutes for user-journey
checks. Run a synthetic login/task/logout flow with a dedicated low-privilege account and protect
its credentials in the monitoring platform.

## Incident response and rollback

First preserve evidence: note the deployment version, timestamps, failing requests, health state,
and relevant logs. If a new release is unhealthy but its migration is backward compatible, set
`TASK_APP_VERSION` to the last known-good immutable version and redeploy the web and API images.

Database rollback is a separate decision. Do not run `alembic downgrade` automatically. Confirm
that the downgrade is reviewed, data-safe, and compatible with the old application. When it is not,
restore a verified pre-release backup into a replacement database, validate it, then switch traffic.

After rollback, verify public health, authentication rotation, owner-scoped task CRUD, and logs.
Rotate the JWT secret only for a suspected secret compromise; rotation invalidates all active
sessions. Rotate the database password through the secret manager and database together, then
restart the API.

## Live updates channel

The API exposes an authenticated WebSocket endpoint at `/api/v1/ws/tasks` for live task
refreshes (see docs/API.md for the protocol). Two operational properties matter:

- **Fan-out is per-process.** Updates are published by an in-process broker right after the
  task service commits; there is no Redis, message queue, or cross-replica delivery. With
  more than one API replica, a socket only receives the events published by the replica it
  is connected to. Clients reconnect and refresh on reconnect, so correctness is preserved,
  but for seamless multi-replica live updates add a shared pub/sub backend before scaling out.
- **The access token travels as a query parameter** (`?token=...`) because browsers cannot
  set headers on a WebSocket handshake. Tokens are short-lived (15 minutes) and rejected
  once the session is revoked or expired. Treat reverse-proxy and load-balancer access
  logs as sensitive, or scrub the `token` query parameter at the edge.

Both are documented for the single-process deployment this profile targets; no action is
required while the API runs as one replica.

## Scaling boundaries

This Compose profile is deliberately a single-host baseline. Before horizontal scaling:

- Move PostgreSQL to a backed-up, monitored managed service or replicated cluster.
- Replace host-local rate limits with a shared edge limiter.
- Publish immutable, signed images from CI instead of building on production hosts.
- Use centralized secret injection and automated certificate management.
- Serialize schema migrations as a dedicated release job.
- Add distributed tracing and metrics appropriate to the target platform.
- Replace the in-process WebSocket broker with a shared pub/sub backend so live task
  updates reach sockets on every replica.
