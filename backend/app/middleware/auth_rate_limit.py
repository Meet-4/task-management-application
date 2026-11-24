from __future__ import annotations

import asyncio
import json
import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from starlette.types import ASGIApp, Message, Receive, Scope, Send


@dataclass(frozen=True, slots=True)
class WindowLimit:
    requests: int
    window_seconds: int


class AuthRateLimitMiddleware:
    """Bound authentication requests by client IP within a single API process."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        enabled: bool = True,
        login_requests: int = 10,
        login_window_seconds: int = 60,
        register_requests: int = 10,
        register_window_seconds: int = 300,
        forgot_password_requests: int = 5,
        forgot_password_window_seconds: int = 300,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.enabled = enabled
        self.max_keys = max_keys
        self.clock = clock
        self._limits = {
            "/api/v1/auth/login": WindowLimit(login_requests, login_window_seconds),
            "/api/v1/auth/register": WindowLimit(register_requests, register_window_seconds),
            "/api/v1/auth/password/forgot": WindowLimit(
                forgot_password_requests,
                forgot_password_window_seconds,
            ),
        }
        self._attempts: dict[tuple[str, str], deque[float]] = {}
        self._lock = asyncio.Lock()

    @property
    def tracked_key_count(self) -> int:
        return len(self._attempts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.enabled or scope["type"] != "http" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        limit = self._limits.get(path)
        if limit is None:
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        client_ip = str(client[0]) if client else "unknown"
        retry_after = await self._record_attempt((client_ip, path), limit)
        if retry_after is None:
            await self.app(scope, receive, send)
            return

        await self._send_rate_limited(send, retry_after)

    async def _record_attempt(
        self,
        key: tuple[str, str],
        limit: WindowLimit,
    ) -> int | None:
        now = self.clock()
        async with self._lock:
            bucket = self._attempts.get(key)
            if bucket is not None:
                self._drop_expired(bucket, now - limit.window_seconds)
                if not bucket:
                    del self._attempts[key]
                    bucket = None

            if bucket is None and len(self._attempts) >= self.max_keys:
                self._prune_stale(now)
                if len(self._attempts) >= self.max_keys:
                    self._evict_oldest()

            bucket = self._attempts.setdefault(key, deque())
            if len(bucket) >= limit.requests:
                retry_after = math.ceil(bucket[0] + limit.window_seconds - now)
                return max(1, retry_after)

            bucket.append(now)
            return None

    def _prune_stale(self, now: float) -> None:
        stale_keys: list[tuple[str, str]] = []
        for key, bucket in self._attempts.items():
            limit = self._limits[key[1]]
            self._drop_expired(bucket, now - limit.window_seconds)
            if not bucket:
                stale_keys.append(key)

        for key in stale_keys:
            del self._attempts[key]

    def _evict_oldest(self) -> None:
        if not self._attempts:
            return
        oldest_key = min(self._attempts, key=lambda key: self._attempts[key][0])
        del self._attempts[oldest_key]

    @staticmethod
    def _drop_expired(bucket: deque[float], cutoff: float) -> None:
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    @staticmethod
    async def _send_rate_limited(send: Send, retry_after: int) -> None:
        body = json.dumps(
            {"detail": "Too many authentication attempts. Try again later."},
            separators=(",", ":"),
        ).encode()
        start: Message = {
            "type": "http.response.start",
            "status": 429,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"cache-control", b"no-store"),
                (b"retry-after", str(retry_after).encode()),
            ],
        }
        response_body: Message = {
            "type": "http.response.body",
            "body": body,
            "more_body": False,
        }
        await send(start)
        await send(response_body)
