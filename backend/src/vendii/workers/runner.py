"""`vendii worker` — relay + consumers + periodic jobs in one process (scale by running more)."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from collections.abc import Awaitable, Callable

from vendii.config import Settings, get_settings
from vendii.core import db
from vendii.core.logging import configure_logging, log
from vendii.core.redis import close_redis, init_redis
from vendii.workers.consumers import GROUPS, run_group
from vendii.workers.health import serve_health
from vendii.workers.relay import run_relay

PERIODIC: list[tuple[str, int, str]] = [
    ("release_holds", 60, "SELECT booking.release_expired_holds()"),
    ("expire_offers", 300,
     "UPDATE negotiation.offers SET status = 'expired', decided_at = now() WHERE status = 'pending' AND expires_at < now()"),
    ("cleanup_idempotency", 3600, "DELETE FROM core.idempotency_keys WHERE expires_at < now()"),
    ("cleanup_otps", 3600, "DELETE FROM identity.otp_challenges WHERE expires_at < now() - interval '1 day'"),
    ("cleanup_inbound_events", 86400, "DELETE FROM integrations.inbound_events WHERE received_at < now() - interval '14 days'"),
    ("cleanup_refresh", 86400, "DELETE FROM identity.refresh_tokens WHERE expires_at < now() - interval '7 days'"),
    ("anonymize_query_log", 86400,
     "UPDATE search.query_log SET account_id = NULL, session_id = NULL WHERE created_at < now() - interval '90 days' "
     "AND (account_id IS NOT NULL OR session_id IS NOT NULL)"),
]


PYTHON_JOBS: list[tuple[str, int, str]] = [
    ("fx_refresh", 6 * 3600, "vendii.modules.geo.fx:refresh"),
    ("trust_scores", 900, "vendii.modules.trust.service:recompute_recent"),
    ("promotions", 60, "vendii.modules.promotions.service:refresh_all"),
    ("plans", 300, "vendii.modules.billing.service:tick"),
    ("marketing", 60, "vendii.modules.marketing.service:tick"),  # campaigns start and end
    ("listing_lifetime", 300, "vendii.modules.listing.lifetime:tick"),  # remind, expire, remove
    ("presence_sweep", 20, "vendii.modules.messaging.presence:sweep"),
    ("invoices", 60, "vendii.modules.billing.invoices:tick"),
    ("reviews", 600, "vendii.modules.reputation.service:tick"),  # an invoice per payment, a credit note per refund
    ("viewings", 300, "vendii.modules.scheduling.service:tick"),  # day-before reminders, lapsed requests
    ("rentals", 300, "vendii.modules.listing.rentals:tick"),  # lapsed requests, stays done, documents deleted
    ("car_rentals", 120, "vendii.modules.carrental.service:tick"),  # lapsed requests and holds, reminders, late cars, payouts due
    ("stays", 120, "vendii.modules.stays.service:tick"),  # lapsed requests and holds, check-in reminders, stays closed, payouts due
    ("mediation", 300, "vendii.modules.listing.mediation:tick"),  # unanswered requests lapse, old papers deleted
    ("listing_verifications", 3600, "vendii.modules.listing.verification:tick"),  # "Verified" badges that ran out
    ("listing_feeds", 300, "vendii.modules.listing.feeds:tick"),  # agencies' XML/CSV feeds and their photos
    ("job_stage_news", 60, "vendii.modules.jobs.news:tick"),  # applicants hear when a company moves them on
    ("negotiation_agents", 60, "vendii.modules.negotiation.service:tick"),
    ("messaging_hub", 60, "vendii.modules.integrations.hub:tick"),  # listing chats close when the listing ends  # agents told to wait answer when due
    ("chat_negotiator", 30, "vendii.modules.integrations.chat_negotiator:tick"),  # the agent comes back with the next price after its pause
    ("email_log_cleanup", 86400, "vendii.modules.notify.email_log:cleanup"),
    ("email_news", 60, "vendii.modules.notify.broadcasts:tick"),  # announcements go out a batch a minute  # tabs that vanished go offline for others
]


async def python_job(name: str, every_s: int, target: str, stop: asyncio.Event) -> None:
    import importlib

    from sqlalchemy import text

    module, fn = target.split(":")
    while not stop.is_set():
        try:
            async with db.engine().begin() as conn:
                got = (await conn.execute(text("SELECT pg_try_advisory_xact_lock(hashtext(:n))"), {"n": name})).scalar()
                if got:
                    await getattr(importlib.import_module(module), fn)(conn)
        except Exception:
            log.exception("periodic_failed", job=name)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=every_s)


async def periodic(name: str, every_s: int, sql: str, stop: asyncio.Event) -> None:
    from sqlalchemy import text

    while not stop.is_set():
        try:
            async with db.engine().begin() as conn:
                # Only one worker runs a job at a time across the fleet.
                got = (await conn.execute(text("SELECT pg_try_advisory_xact_lock(hashtext(:n))"), {"n": name})).scalar()
                if got:
                    await conn.execute(text(sql))
        except Exception:
            log.exception("periodic_failed", job=name)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=every_s)


async def main(only: list[str] | None = None) -> None:
    settings = get_settings()
    configure_logging(settings.log_level, json=settings.log_json)
    db.init_engine(settings)
    init_redis(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    tasks = []
    if not only or "relay" in only:
        tasks.append(asyncio.create_task(supervised("relay", lambda: run_relay(stop), stop)))
    for group, handler in GROUPS.items():
        if not only or group in only:
            tasks.append(asyncio.create_task(supervised(group, lambda g=group, h=handler: run_group(settings, g, h, stop), stop)))  # type: ignore[misc]
    if not only or "periodic" in only:
        tasks += [asyncio.create_task(periodic(n, s, q, stop)) for n, s, q in PERIODIC]
        tasks += [asyncio.create_task(python_job(n, s, t, stop)) for n, s, t in PYTHON_JOBS]
    health = await serve_health(tasks) if os.environ.get("PORT") else None
    await stop.wait()
    log.info("worker_stopping")
    if health is not None:
        health.close()
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await close_redis()
    await db.dispose_engine()


async def supervised(name: str, make: Callable[[], Awaitable[None]], stop: asyncio.Event) -> None:
    """Keep one background loop alive: if it crashes (database blip, Redis restart), log it and start it again,
    waiting a little longer each time (up to a minute)."""
    delay = 1.0
    while not stop.is_set():
        try:
            await make()
            return
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("worker_task_crashed", task=name, restart_in_s=delay)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=delay)
        delay = min(delay * 2, 60.0)


async def start_embedded(settings: Settings) -> Callable[[], Awaitable[None]]:
    """Start the relay, consumers and periodic jobs as tasks inside the API process (see
    Settings.embedded_worker). Returns an awaitable that stops them. Engine and Redis are already open."""
    stop = asyncio.Event()
    tasks = [asyncio.create_task(supervised("relay", lambda: run_relay(stop), stop))]
    tasks += [asyncio.create_task(supervised(g, lambda g=g, h=h: run_group(settings, g, h, stop), stop))  # type: ignore[misc]
              for g, h in GROUPS.items()]
    tasks += [asyncio.create_task(periodic(n, s, q, stop)) for n, s, q in PERIODIC]
    tasks += [asyncio.create_task(python_job(n, s, t, stop)) for n, s, t in PYTHON_JOBS]
    log.info("embedded_worker_started", tasks=len(tasks))

    async def shutdown() -> None:
        stop.set()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    return shutdown
