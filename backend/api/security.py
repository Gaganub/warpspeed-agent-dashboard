"""HTTP security middleware: API-key auth with roles + token-bucket rate limit.

Policy (ADR-0009): keys come only from settings/env. When no keys are
configured the API is open (local/Demo default) — the app logs a warning at
startup in that case. Viewer role may only read; operator may do everything.
Browser EventSource cannot send headers, so the SSE events endpoint also
accepts `?api_key=` (documented risk in SECURITY.md).
"""

from __future__ import annotations

import logging
import threading
import time

from backend.settings import Settings
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOGGER = logging.getLogger("warpspeed.api.security")

_OPEN_PATHS = {"/health", "/v1/health", "/api/health", "/docs", "/redoc", "/openapi.json"}
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class TokenBucketLimiter:
    """Per-client token bucket. `per_minute <= 0` disables limiting."""

    def __init__(self, per_minute: int) -> None:
        self._capacity = float(per_minute) if per_minute and per_minute > 0 else None
        self._refill_per_s = (per_minute / 60.0) if per_minute and per_minute > 0 else 0.0
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, client: str) -> bool:
        if self._capacity is None:
            return True
        now = time.monotonic()
        with self._lock:
            tokens, ts = self._buckets.get(client, (self._capacity, now))
            tokens = min(self._capacity, tokens + (now - ts) * self._refill_per_s)
            if tokens < 1.0:
                self._buckets[client] = (tokens, now)
                return False
            self._buckets[client] = (tokens - 1.0, now)
            return True


def _error(status: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail})


class SecurityMiddleware:
    """Pure ASGI middleware: auth (401/403) then rate limiting (429)."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.limiter = TokenBucketLimiter(settings.rate_limit_per_minute)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        method = str(scope.get("method", "GET")).upper()
        settings = self.settings

        key: str | None = None
        query: dict[str, str] = {}
        for raw in (scope.get("query_string") or b"").decode("latin-1").split("&"):
            if "=" in raw:
                k, _, v = raw.partition("=")
                query[k] = v
        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope.get("headers", [])}
        key = headers.get("x-api-key")
        if not key and path.endswith("/events"):
            key = query.get("api_key")

        if settings.auth_enabled and path not in _OPEN_PATHS:
            role = settings.role_for_key(key)
            if role is None:
                await _error(401, "missing or invalid API key (X-API-Key header)")(scope, receive, send)
                return
            if method not in _SAFE_METHODS and role != "operator":
                await _error(403, "viewer role is read-only; operator key required")(scope, receive, send)
                return

        if path not in _OPEN_PATHS:
            client = key or (str(scope.get("client", ("unknown", 0))[0]) if scope.get("client") else "unknown")
            if not self.limiter.allow(client):
                await _error(429, "rate limit exceeded; slow down and retry")(scope, receive, send)
                return

        await self.app(scope, receive, send)


def warn_if_auth_disabled(settings: Settings) -> None:
    if not settings.auth_enabled:
        LOGGER.warning(
            "API auth DISABLED: no WARPSPEED_API_KEYS_OPERATOR/VIEWER configured — "
            "anyone reachable can approve gates. Set keys before non-local deployment.",
            extra={"run_id": "", "step_id": ""})


__all__ = ["SecurityMiddleware", "TokenBucketLimiter", "warn_if_auth_disabled"]
