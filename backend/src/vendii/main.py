"""ASGI app factory.  uvicorn vendii.main:app"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from vendii import __version__
from vendii.config import get_settings
from vendii.core import db
from vendii.core.deps import EDGE_KEY_HEADER, came_through_edge
from vendii.core.http import IdempotencyMiddleware, RequestContextMiddleware, install_error_handlers
from vendii.core.logging import configure_logging
from vendii.core.redis import close_redis, init_redis, redis
from vendii.modules.admin.pricing import router as pricing_router
from vendii.modules.admin.router import router as admin_router
from vendii.modules.adslots.router import router as adslots_router
from vendii.modules.billing.router import router as billing_router
from vendii.modules.carrental.router import router as carrental_router
from vendii.modules.catalog.router import router as catalog_router
from vendii.modules.geo.router import router as geo_router
from vendii.modules.identity.router import router as identity_router
from vendii.modules.inbox.router import router as inbox_router
from vendii.modules.integrations.router import router as integrations_router
from vendii.modules.jobs.router import router as jobs_router
from vendii.modules.listing.router import router as listing_router
from vendii.modules.marketing.router import router as marketing_router
from vendii.modules.media.router import router as media_router
from vendii.modules.messaging.router import router as messaging_router
from vendii.modules.negotiation.router import router as negotiation_router
from vendii.modules.notify.router import router as notify_router
from vendii.modules.payouts.router import router as payouts_router
from vendii.modules.profiles.router import router as profiles_router
from vendii.modules.promotions.router import router as promotions_router
from vendii.modules.reputation.router import router as reputation_router
from vendii.modules.scheduling.router import router as scheduling_router
from vendii.modules.search.router import router as search_router
from vendii.modules.site.router import router as site_router
from vendii.modules.stays.router import router as stays_router
from vendii.modules.trust.router import router as trust_router


def create_app() -> FastAPI:
    settings = get_settings()
    settings.assert_safe_for_prod()
    configure_logging(settings.log_level, json=settings.log_json)
    for warning in settings.launch_warnings():
        structlog.get_logger("vendii.config").warning("config.check", problem=warning)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        db.init_engine(settings)
        init_redis(settings)
        worker = None
        if settings.embedded_worker:
            from vendii.workers.runner import start_embedded

            worker = await start_embedded(settings)
        yield
        if worker is not None:
            await worker()
        await close_redis()
        await db.dispose_engine()

    app = FastAPI(
        title="VENDII API",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if settings.is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_prod else "/openapi.json",
    )
    install_error_handlers(app)
    # Order: outermost first. Context wraps everything so even errors get a request id.
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.web_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Acting-Account", "Accept-Language",
                       "X-Request-Id"],
        expose_headers=["X-Request-Id", "Retry-After", "Idempotent-Replayed"],
        max_age=600,
    )
    app.add_middleware(RequestContextMiddleware, hsts=settings.is_prod)

    for r in (identity_router, geo_router, catalog_router, media_router, listing_router, search_router,
              messaging_router, negotiation_router, notify_router, site_router, trust_router, profiles_router, reputation_router, scheduling_router, carrental_router, stays_router, payouts_router, promotions_router, adslots_router, billing_router,
              integrations_router, jobs_router, marketing_router, pricing_router, inbox_router, admin_router):
        app.include_router(r)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/edge-check", include_in_schema=False)
    async def edge_check(request: Request, response: Response) -> dict[str, bool]:
        """Whether this request came through the web edge with its shared secret, for checking the setup by
        opening it on the site and on the API host. Before VENDII_EDGE_KEY is set here it reports whether the
        edge sent a key at all, so the edge can be confirmed before the API starts relying on it."""
        response.headers["Cache-Control"] = "no-store"
        if settings.edge_key.get_secret_value():
            return {"edge": came_through_edge(request, settings)}
        given = request.headers.get(EDGE_KEY_HEADER, "")
        return {"edge": len(given) >= 32 and not given.startswith("$")}

    @app.get("/readyz", include_in_schema=False)
    async def readyz() -> dict[str, Any]:
        async with db.engine().connect() as conn:
            from sqlalchemy import text

            await conn.execute(text("SELECT 1"))
        await redis().ping()
        return {"status": "ready", "version": __version__}

    return app


app = create_app()
