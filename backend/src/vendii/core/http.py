"""HTTP plumbing: error → problem+json, request context, security headers, idempotency keys."""

from __future__ import annotations

import hashlib
import secrets
import time
from collections.abc import Awaitable, Callable
from typing import Any, ClassVar

import orjson
import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from vendii.core import db
from vendii.core.errors import DomainError
from vendii.core.logging import log

PROBLEM = "application/problem+json"


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(request: Request, exc: DomainError) -> JSONResponse:
        headers = {}
        if exc.status == 429 and "retry_after_s" in exc.details:
            headers["Retry-After"] = str(exc.details["retry_after_s"])
        return JSONResponse(exc.to_problem(request.url.path), status_code=exc.status, media_type=PROBLEM,
                            headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [
            {"field": ".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]), "code": e["type"], "message": e["msg"]}
            for e in exc.errors()
        ]
        body = {"type": "https://errors.vendii.com/validation_failed", "title": "request is invalid",
                "status": 422, "code": "validation_failed", "instance": request.url.path,
                "details": {"fields": fields}}
        return JSONResponse(body, status_code=422, media_type=PROBLEM)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", path=request.url.path)
        body = {"type": "https://errors.vendii.com/internal", "title": "something went wrong on our side",
                "status": 500, "code": "internal", "instance": request.url.path,
                "trace_id": getattr(request.state, "trace_id", None)}
        return JSONResponse(body, status_code=500, media_type=PROBLEM)


class RequestContextMiddleware:
    """Trace id, access log, security headers. Pure ASGI (no BaseHTTPMiddleware buffering)."""

    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        incoming = headers.get(b"x-request-id", b"").decode()[:64]
        trace_id = incoming if incoming.replace("-", "").isalnum() and incoming else secrets.token_hex(8)
        scope.setdefault("state", {})["trace_id"] = trace_id
        structlog.contextvars.bind_contextvars(trace_id=trace_id)
        start = time.perf_counter()
        status = 500

        async def _send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                extra = [
                    (b"x-request-id", trace_id.encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                    (b"x-frame-options", b"DENY"),
                    (b"cross-origin-opener-policy", b"same-origin"),
                ]
                if self.hsts:
                    extra.append((b"strict-transport-security", b"max-age=63072000; includeSubDomains; preload"))
                message["headers"] = list(message.get("headers", [])) + extra
            await send(message)

        try:
            await self.app(scope, receive, _send)
        finally:
            log.info("http", method=scope["method"], path=scope["path"], status=status,
                     ms=round((time.perf_counter() - start) * 1000, 1))
            structlog.contextvars.clear_contextvars()


class IdempotencyMiddleware:
    """Safe retries for POST/PUT/PATCH/DELETE that carry an `Idempotency-Key` header.

    First request claims the key (row with NULL response), runs, stores status+body.
    A retry with the same key and same request body replays the stored response.
    Same key with a different body → 422. Concurrent duplicate while the first runs → 409.
    Keys are scoped per caller (Authorization header hash) so users cannot collide.
    """

    METHODS: ClassVar[frozenset[str]] = frozenset({"POST", "PUT", "PATCH", "DELETE"})
    MAX_BODY = 1024 * 1024

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in self.METHODS:
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        raw_key = headers.get(b"idempotency-key", b"").decode().strip()
        if not raw_key:
            await self.app(scope, receive, send)
            return
        if len(raw_key) > 200:
            await _problem(send, 400, "bad_idempotency_key", "Idempotency-Key is too long")
            return

        body = b""
        more = True
        while more:
            msg = await receive()
            body += msg.get("body", b"")
            more = msg.get("more_body", False)
            if len(body) > self.MAX_BODY:
                await _problem(send, 413, "too_large", "request body too large")
                return
        caller = hashlib.sha256(headers.get(b"authorization", b"anon")).hexdigest()[:16]
        key = f"{caller}:{scope['method']}:{scope['path']}:{raw_key}"
        req_hash = hashlib.sha256(body).hexdigest()

        async with db.engine().begin() as conn:
            claimed = (await conn.execute(
                text("INSERT INTO core.idempotency_keys (key, request_hash) VALUES (:k, :h) "
                     "ON CONFLICT (key) DO UPDATE SET request_hash = EXCLUDED.request_hash, response_code = NULL,"
                     " response_body = NULL, created_at = now(), expires_at = now() + interval '24 hours'"
                     " WHERE core.idempotency_keys.expires_at <= now()"   # an expired key may be reused
                     " RETURNING key"), {"k": key, "h": req_hash})).first()
            existing = None
            if not claimed:
                existing = (await conn.execute(
                    text("SELECT request_hash, response_code, response_body FROM core.idempotency_keys "
                         "WHERE key = :k AND expires_at > now()"), {"k": key})).mappings().first()
        if existing:
            if existing["request_hash"] != req_hash:
                await _problem(send, 422, "idempotency_key_reused", "Idempotency-Key was used with a different request")
                return
            if existing["response_code"] is None:
                await _problem(send, 409, "request_in_progress", "the original request is still running")
                return
            payload = orjson.dumps(existing["response_body"])
            await send({"type": "http.response.start", "status": existing["response_code"],
                        "headers": [(b"content-type", b"application/json"), (b"idempotent-replayed", b"true")]})
            await send({"type": "http.response.body", "body": payload})
            return

        replayed = False

        async def _receive() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        status = 500
        chunks: list[bytes] = []

        async def _send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, _receive, _send)
        finally:
            async with db.engine().begin() as conn:
                if status >= 400:
                    # Only a success is remembered. A rejected request (validation error, server failure) frees
                    # the key, so the client can fix its input and send it again with the same key.
                    await conn.execute(text("DELETE FROM core.idempotency_keys WHERE key = :k"), {"k": key})
                else:
                    try:
                        stored: Any = orjson.loads(b"".join(chunks) or b"null")
                    except orjson.JSONDecodeError:
                        stored = None
                    await conn.execute(
                        text("UPDATE core.idempotency_keys SET response_code = :c, response_body = CAST(:b AS jsonb) "
                             "WHERE key = :k"),
                        {"c": status, "b": orjson.dumps(stored).decode(), "k": key})


async def _problem(send: Send, status: int, code: str, title: str) -> None:
    body = orjson.dumps({"type": f"https://errors.vendii.com/{code}", "title": title, "status": status, "code": code})
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", PROBLEM.encode())]})
    await send({"type": "http.response.body", "body": body})


Handler = Callable[..., Awaitable[Any]]
