from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import cast

from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from app.core.config import Settings
from app.main import create_app
from app.middleware.auth_rate_limit import AuthRateLimitMiddleware


@dataclass(slots=True)
class FakeClock:
    value: float = 0.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


@dataclass(frozen=True, slots=True)
class CapturedResponse:
    status: int
    headers: dict[str, str]
    body: bytes


def _downstream(counter: list[str]) -> Callable[[Scope, Receive, Send], Awaitable[None]]:
    async def app(scope: Scope, _receive: Receive, send: Send) -> None:
        counter.append(str(scope.get("path")))
        await send(
            {
                "type": "http.response.start",
                "status": 204,
                "headers": [],
            }
        )
        await send({"type": "http.response.body", "body": b""})

    return app


async def _request(
    app: AuthRateLimitMiddleware,
    path: str,
    *,
    method: str = "POST",
    client_ip: str = "203.0.113.10",
) -> CapturedResponse:
    scope = cast(
        Scope,
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method,
            "scheme": "https",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": (client_ip, 12345),
            "server": ("testserver", 443),
            "state": {},
        },
    )
    messages: list[Message] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        messages.append(message)

    await app(scope, receive, send)
    start = messages[0]
    body = b"".join(
        cast(bytes, message.get("body", b""))
        for message in messages
        if message["type"] == "http.response.body"
    )
    headers = {
        key.decode(): value.decode()
        for key, value in cast(list[tuple[bytes, bytes]], start.get("headers", []))
    }
    return CapturedResponse(status=cast(int, start["status"]), headers=headers, body=body)


async def test_disabled_non_post_and_unmatched_requests_bypass_limiter() -> None:
    downstream_calls: list[str] = []
    disabled = AuthRateLimitMiddleware(
        _downstream(downstream_calls),
        enabled=False,
        login_requests=1,
    )
    enabled = AuthRateLimitMiddleware(_downstream(downstream_calls), login_requests=1)

    assert (await _request(disabled, "/api/v1/auth/login")).status == 204
    assert (await _request(disabled, "/api/v1/auth/login")).status == 204
    assert (await _request(enabled, "/api/v1/auth/login", method="GET")).status == 204
    assert (await _request(enabled, "/api/v1/tasks")).status == 204
    assert len(downstream_calls) == 4


async def test_limits_are_isolated_by_endpoint_and_client_ip() -> None:
    downstream_calls: list[str] = []
    limiter = AuthRateLimitMiddleware(
        _downstream(downstream_calls),
        login_requests=1,
        register_requests=1,
    )

    assert (await _request(limiter, "/api/v1/auth/login")).status == 204
    assert (await _request(limiter, "/api/v1/auth/login")).status == 429
    assert (await _request(limiter, "/api/v1/auth/register")).status == 204
    assert (
        await _request(limiter, "/api/v1/auth/login", client_ip="198.51.100.44")
    ).status == 204
    assert len(downstream_calls) == 3


async def test_rate_limit_response_reports_bounded_retry_and_expires() -> None:
    clock = FakeClock(value=100.0)
    limiter = AuthRateLimitMiddleware(
        _downstream([]),
        login_requests=2,
        login_window_seconds=10,
        clock=clock,
    )

    assert (await _request(limiter, "/api/v1/auth/login")).status == 204
    assert (await _request(limiter, "/api/v1/auth/login")).status == 204

    limited = await _request(limiter, "/api/v1/auth/login")
    assert limited.status == 429
    assert limited.headers["retry-after"] == "10"
    assert limited.headers["cache-control"] == "no-store"
    assert json.loads(limited.body) == {
        "detail": "Too many authentication attempts. Try again later."
    }

    clock.advance(3.2)
    assert (await _request(limiter, "/api/v1/auth/login")).headers["retry-after"] == "7"

    clock.advance(6.8)
    assert (await _request(limiter, "/api/v1/auth/login")).status == 204


async def test_stale_keys_are_pruned_and_key_count_stays_bounded() -> None:
    clock = FakeClock()
    limiter = AuthRateLimitMiddleware(
        _downstream([]),
        login_requests=5,
        login_window_seconds=10,
        max_keys=2,
        clock=clock,
    )

    await _request(limiter, "/api/v1/auth/login", client_ip="192.0.2.1")
    await _request(limiter, "/api/v1/auth/login", client_ip="192.0.2.2")
    assert limiter.tracked_key_count == 2

    clock.advance(11)
    await _request(limiter, "/api/v1/auth/login", client_ip="192.0.2.3")
    assert limiter.tracked_key_count == 1

    await _request(limiter, "/api/v1/auth/login", client_ip="192.0.2.4")
    await _request(limiter, "/api/v1/auth/login", client_ip="192.0.2.5")
    assert limiter.tracked_key_count == 2


async def test_concurrent_attempts_are_counted_atomically() -> None:
    limiter = AuthRateLimitMiddleware(_downstream([]), login_requests=1)

    responses = await asyncio.gather(
        _request(limiter, "/api/v1/auth/login"),
        _request(limiter, "/api/v1/auth/login"),
    )

    assert sorted(response.status for response in responses) == [204, 429]


def test_browser_can_read_retry_after_on_rate_limit(test_settings: Settings) -> None:
    settings = test_settings.model_copy(update={"auth_rate_limit_login_requests": 1})
    with TestClient(create_app(settings)) as client:
        headers = {"Origin": "http://localhost:5173"}
        first = client.post("/api/v1/auth/login", json={}, headers=headers)
        assert first.status_code == 422
        limited = client.post("/api/v1/auth/login", json={}, headers=headers)
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0
    assert "retry-after" in limited.headers["access-control-expose-headers"].lower()
    assert limited.headers["cache-control"] == "no-store"
