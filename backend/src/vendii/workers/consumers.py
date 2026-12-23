"""Event consumers (Redis Streams consumer groups). Each group sees every event once; handlers
are idempotent because delivery is at-least-once. Failed events are retried, then dead-lettered."""

from __future__ import annotations

import asyncio
import io
import socket
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

import orjson
from redis.exceptions import ResponseError

from vendii.config import Settings
from vendii.core import db
from vendii.core.logging import log
from vendii.core.redis import EVENTS_STREAM, redis


@dataclass(frozen=True)
class Event:
    id: str
    type: str
    aggregate_type: str
    aggregate_id: uuid.UUID
    actor_account_id: str
    payload: dict[str, Any]


Handler = Callable[[Settings, Event], Awaitable[None]]
MAX_DELIVERIES = 5
DEAD_LETTER = "vendii:events:dead"


# --- handlers --------------------------------------------------------------------------------------

async def search_indexer(settings: Settings, ev: Event) -> None:
    from vendii.modules.search.indexer import reindex

    if ev.aggregate_type != "listing":
        return
    async with db.engine().begin() as conn:
        await reindex(conn, ev.aggregate_id)


async def saved_search_matcher(settings: Settings, ev: Event) -> None:
    """New listing → run every active saved search restricted to this one listing (same SQL as search)."""
    from vendii.modules.catalog.service import filterable_attributes
    from vendii.modules.notify.service import notify, push_realtime
    from vendii.modules.search.query import SearchQuery, build, parse_attr_params, seller_param

    if ev.type not in {"listing.published", "listing.halo_started"}:  # Halo re-alerts matching buyers
        return
    async with db.engine().begin() as conn:
        doc = await db.fetch_one(conn, "SELECT listing_id, country_code, category_path::text AS cat FROM "
                                       "search.listing_documents WHERE listing_id = :id", {"id": ev.aggregate_id})
        if doc is None:
            return
        searches = await db.fetch_all(
            conn,
            "SELECT s.id, s.account_id, s.structured_query AS p, s.name FROM search.saved_searches s "
            "JOIN listing.listings l ON l.id = :id WHERE s.is_active AND s.notify <> 'off' "
            "AND 'new_listing' = ANY(s.watch_events) AND s.account_id <> l.account_id "
            "AND (s.structured_query->>'category' IS NULL OR CAST(:cat AS ltree) <@ CAST(s.structured_query->>'category' AS ltree))",
            {"id": ev.aggregate_id, "cat": doc["cat"]})
        attrs = await filterable_attributes(conn)
        for s in searches:
            p = s["p"]
            try:
                ranges, options, flags = parse_attr_params(p)
                q = SearchQuery(country=p.get("country", doc["country_code"]), q=p.get("q"), sector=p.get("sector"),
                                category_path=p.get("category"), transaction_type=p.get("tx"),
                                location_path=p.get("location"), ranges=ranges, options=options, flags=flags,
                                verified=str(p.get("verified", "")).lower() in {"true", "1"},
                                seller=seller_param(p.get("seller")),
                                only_listing_id=str(ev.aggregate_id), limit=1)
                built = build(q, attrs)
            except Exception as exc:  # a stale saved search must not stop the others
                log.warning("saved_search_invalid", saved_search_id=str(s["id"]), error=str(exc))
                continue
            if not await db.fetch_all(conn, built.sql, built.params):
                continue
            inserted = await db.execute(
                conn, "INSERT INTO search.saved_search_hits (saved_search_id, listing_id, reason) "
                      "VALUES (:s, :l, 'new_listing') ON CONFLICT DO NOTHING", {"s": s["id"], "l": ev.aggregate_id})
            if not inserted:
                continue
            await db.execute(conn, "UPDATE search.saved_searches SET last_match_at = now() WHERE id = :id", {"id": s["id"]})
            code = await db.fetch_val(conn, "SELECT public_code FROM listing.listings WHERE id = :id", {"id": ev.aggregate_id})
            title = await db.fetch_val(conn, "SELECT title FROM listing.listings WHERE id = :id", {"id": ev.aggregate_id})
            await notify(conn, account_id=s["account_id"], kind="saved_search_match", title_key="notify.saved_search_match",
                         params={"saved_search": s["name"], "listing_id": str(ev.aggregate_id)}, link=f"/l/{code}")
            from vendii.modules.notify.service import email_account

            await email_account(conn, settings, s["account_id"], "saved_search_match",
                                {"title": title, "search": s["name"] or ""}, f"/l/{code}")
            await push_realtime(s["account_id"], {"type": "saved_search_match", "listing_id": str(ev.aggregate_id)})
            hunt = await db.fetch_val(conn, "SELECT id FROM negotiation.hunts WHERE saved_search_id = :s AND status = 'active'",
                                      {"s": s["id"]})
            if hunt:  # the buyer's agent takes it from here (negotiation-agent group)
                from vendii.core.outbox import emit

                await emit(conn, None, event_type="hunt.matched", aggregate_type="hunt", aggregate_id=hunt,
                           payload={"listing_id": str(ev.aggregate_id)})


async def notifier(settings: Settings, ev: Event) -> None:
    from vendii.modules.notify.service import email_account, notify, push_realtime

    if ev.type in ACCOUNT_MAIL_EVENTS:
        await account_mail(settings, ev)
        return
    if ev.type == "listing.published":
        # Followers of a business page hear about its new listing or job. Its own transaction, first: if it fails
        # the event is retried before the owner's email goes out, and a post already announced is skipped.
        from vendii.modules.profiles.follows import tell_followers

        async with db.engine().begin() as conn:
            await tell_followers(conn, ev.aggregate_id)

    async with db.engine().begin() as conn:
        if ev.type in {"listing.published", "listing.rejected"} and ev.payload.get("by") == "staff":
            row = await db.fetch_one(conn, "SELECT id, account_id, title, public_code, promotion_pick IS NOT NULL AS has_pick "
                                           "FROM listing.listings WHERE id = :id", {"id": ev.aggregate_id})
            if row:
                published = ev.type == "listing.published"
                template = ("listing_approved_promo" if row["has_pick"] else "listing_approved") if published \
                    else "listing_rejected"
                link = (f"/account/listings/{row['id']}/promote" if row["has_pick"] else f"/l/{row['public_code']}") \
                    if published else "/account/listings"
                await email_account(conn, settings, row["account_id"], template,
                                    {"title": row["title"], "reason": ev.payload.get("reason") or ""}, link)
            return
        if ev.type in {"listing.published", "listing.submitted_for_review"} and ev.payload.get("by") != "staff":
            row = await db.fetch_one(conn, "SELECT account_id, title, public_code, status, "
                                           "GREATEST(1, ceil(EXTRACT(EPOCH FROM expires_at - now()) / 86400))::int AS days "
                                           "FROM listing.listings WHERE id = :id", {"id": ev.aggregate_id})
            if row and not ev.payload.get("released"):
                live = ev.type == "listing.published"
                code = row["public_code"]
                shown = f"{code[:2]}-{code[2:]}" if len(code) > 2 and code[:2].isalpha() and code[2:].isdigit() else code
                await email_account(conn, settings, row["account_id"], "listing_published" if live else "listing_in_review",
                                    {"title": row["title"], "code": shown, "days": row["days"] or 30},
                                    f"/l/{code}" if live else "/account/listings")
            return
        if ev.type == "message.created":
            recipients = await db.fetch_all(
                conn, "SELECT account_id FROM messaging.participants WHERE conversation_id = :c AND left_at IS NULL "
                      "AND account_id IS DISTINCT FROM CAST(NULLIF(:a, '') AS uuid) "
                      "AND (muted_until IS NULL OR muted_until < now())",
                {"c": ev.aggregate_id, "a": ev.actor_account_id})
            for r in recipients:
                await push_realtime(r["account_id"], {"type": "message", "conversation_id": str(ev.aggregate_id),
                                                      **ev.payload})
                if ev.payload.get("kind") == "agreement":
                    continue  # the "price agreed" line: both people already get the deal_agreed notice and email
                fresh = await notify(conn, account_id=r["account_id"], kind="new_message", title_key="notify.new_message",
                                     link=f"/inbox?c={ev.aggregate_id}", dedupe_window_s=600)
                # A job application opens its chat with the CV: the company gets the applicant email instead.
                if fresh and await db.fetch_val(
                        conn, "SELECT 1 FROM listing.job_applications WHERE conversation_id = :c "
                              "AND created_at > now() - interval '10 minutes'", {"c": ev.aggregate_id}):
                    fresh = None
                if fresh:  # one email per conversation burst, not one per message
                    conv = await db.fetch_one(
                        conn, "SELECT c.title, a.display_name FROM messaging.conversations c "
                              "LEFT JOIN identity.accounts a ON a.id = CAST(NULLIF(:s, '') AS uuid) WHERE c.id = :c",
                        {"c": ev.aggregate_id, "s": ev.actor_account_id})
                    await email_account(conn, settings, r["account_id"], "new_message",
                                        {"title": (conv or {}).get("title") or "", "sender": (conv or {}).get("display_name") or ""},
                                        f"/inbox?c={ev.aggregate_id}")
        elif ev.type == "offer.created":
            to = ev.payload.get("to_account_id")
            if to:
                link = f"/account/deals/{ev.aggregate_id}"
                await push_realtime(to, {"type": "offer", "negotiation_id": str(ev.aggregate_id), **ev.payload})
                await notify(conn, account_id=to, kind="offer_received", title_key="notify.offer_received",
                             params={"amount": ev.payload.get("amount"), "currency": ev.payload.get("currency")},
                             link=link, dedupe_window_s=600 if ev.payload.get("made_by") == "agent" else 0)
                if ev.payload.get("made_by") != "agent":  # agent-to-agent rounds would flood inboxes
                    await email_account(conn, settings, to, "offer_received",
                                        {"amount": _money(ev.payload.get("amount"), ev.payload.get("currency"))}, link)
        elif ev.type == "negotiation.confirmation_needed":
            link = f"/account/deals/{ev.aggregate_id}"
            title = await db.fetch_val(conn, "SELECT l.title FROM negotiation.negotiations n JOIN listing.listings l "
                                             "ON l.id = n.listing_id WHERE n.id = :id", {"id": ev.aggregate_id})
            for acc in ev.payload.get("to_account_ids", []):
                await notify(conn, account_id=acc, kind="confirm_needed", title_key="notify.confirm_needed",
                             params={"amount": ev.payload.get("amount"), "currency": ev.payload.get("currency")}, link=link)
                await push_realtime(acc, {"type": ev.type, "negotiation_id": str(ev.aggregate_id)})
                await email_account(conn, settings, acc, "confirm_needed",
                                    {"title": title or "", "amount": _money(ev.payload.get("amount"), ev.payload.get("currency"))},
                                    link)
        elif ev.type in {"negotiation.agreed", "negotiation.escalated", "negotiation.declined", "negotiation.closed"}:
            parties = await db.fetch_one(conn, "SELECT n.buyer_account_id, n.seller_account_id, l.title FROM "
                                               "negotiation.negotiations n JOIN listing.listings l ON l.id = n.listing_id "
                                               "WHERE n.id = :id", {"id": ev.aggregate_id})
            if parties:
                link = f"/account/deals/{ev.aggregate_id}"
                for acc in (parties["buyer_account_id"], parties["seller_account_id"]):
                    await notify(conn, account_id=acc, kind=ev.type.replace(".", "_"),
                                 title_key=f"notify.{ev.type}", link=link)
                    await push_realtime(acc, {"type": ev.type, "negotiation_id": str(ev.aggregate_id)})
                    if ev.type == "negotiation.agreed":
                        await email_account(conn, settings, acc, "deal_agreed",
                                            {"title": parties["title"],
                                             "amount": _money(ev.payload.get("amount"), ev.payload.get("currency"))}, link)
        elif ev.type in {"conversation.read", "conversation.delivered"}:
            from vendii.modules.messaging.presence import prefs

            reader = str(ev.payload.get("account_id", ""))
            others = await db.fetch_all(conn, "SELECT account_id FROM messaging.participants WHERE conversation_id = :c "
                                              "AND account_id <> CAST(:a AS uuid) AND left_at IS NULL",
                                        {"c": ev.aggregate_id, "a": reader})
            p = await prefs(conn, [uuid.UUID(reader), *[r["account_id"] for r in others]])
            for r in others:
                # "Seen" travels only when both people share read receipts; "delivered" always does.
                if ev.type == "conversation.read" and not (p[reader]["read_receipts"] and p[str(r["account_id"])]["read_receipts"]):
                    continue
                await push_realtime(r["account_id"], {"type": "read" if ev.type == "conversation.read" else "delivered",
                                                      "conversation_id": str(ev.aggregate_id), **ev.payload})


ACCOUNT_MAIL_EVENTS = frozenset({"identity.user_registered", "identity.email_verified", "identity.security_changed",
                                 "identity.session_reuse_detected", "identity.member_added", "listing.sold",
                                 "listing.rented", "job.application_received"})


async def account_mail(settings: Settings, ev: Event) -> None:
    """Emails about the account itself and the moments around it: welcome, security alerts, a colleague joining the
    team, a listing marked sold or rented, a new job applicant. Each is sent at most once per event (the worker
    retries a failed event, so the email log is checked where a resend would be wrong)."""
    from datetime import UTC, datetime

    from vendii.modules.notify.service import email_account, email_user

    async with db.engine().begin() as conn:
        if ev.type in {"identity.user_registered", "identity.email_verified"}:
            # A welcome, once, and only to an address its owner proved (anyone can type someone else's email).
            u = await db.fetch_one(
                conn, "SELECT u.email::text AS email, u.email_verified_at IS NOT NULL AS verified, a.display_name "
                      "FROM identity.users u LEFT JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' "
                      "WHERE u.id = :u", {"u": ev.aggregate_id})
            if not u or not u["email"] or not u["verified"]:
                return
            if await db.fetch_val(conn, "SELECT 1 FROM notify.email_log WHERE kind = 'welcome' AND to_email = :e "
                                        "AND status <> 'failed'", {"e": u["email"]}):
                return
            name = (u["display_name"] or "").strip()
            name = "" if name == "VENDII user" else name
            await email_user(conn, settings, ev.aggregate_id, "welcome", {"name": name, "variant": "" if name else "anon"},
                             "/", name=name or None)
            return
        if ev.type in {"identity.security_changed", "identity.session_reuse_detected"}:
            change = "session_reuse" if ev.type == "identity.session_reuse_detected" else str(ev.payload.get("change", ""))
            when = datetime.now(UTC).strftime("%d %b %Y, %H:%M UTC")
            await email_user(conn, settings, ev.aggregate_id, "security_alert", {"variant": change},
                             "/login" if change == "session_reuse" else "/account/security", details=[("when", when)])
            return
        if ev.type == "identity.member_added":
            member = await db.fetch_one(
                conn, "SELECT coalesce(a.display_name, u.email::text) AS name, m.role, m.work_email::text AS work_email "
                      "FROM identity.users u LEFT JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' "
                      "LEFT JOIN identity.organization_members m ON m.user_id = u.id AND m.organization_id = "
                      "(SELECT organization_id FROM identity.accounts WHERE id = :acc) WHERE u.id = CAST(:u AS uuid)",
                {"u": ev.payload.get("user_id"), "acc": ev.aggregate_id})
            if member:
                company = str(ev.payload.get("business") or "")
                await email_account(conn, settings, ev.aggregate_id, "team_joined",
                                    {"name": member["name"] or "", "company": company}, "/account/business/team",
                                    details=[("member", member["name"] or ""), ("role", str(member["role"] or "")),
                                             ("work_email", member["work_email"] or "")],
                                    exclude_user=ev.payload.get("user_id"))
            return
        if ev.type in {"listing.sold", "listing.rented"}:
            from vendii.core.platform_settings import setting_int

            row = await db.fetch_one(conn, "SELECT account_id, title, public_code FROM listing.listings WHERE id = :id",
                                     {"id": ev.aggregate_id})
            if row:
                days = await setting_int(conn, "listing.sold_purge_days", 15, lo=1, hi=365)
                await email_account(conn, settings, row["account_id"], "listing_closed",
                                    {"title": row["title"], "days": days,
                                     "variant": "rented" if ev.type == "listing.rented" else ""},
                                    "/account/listings", details=[("listing", row["title"]), ("code", row["public_code"])])
            return
        if ev.type == "job.application_received":
            row = await db.fetch_one(
                conn, "SELECT l.account_id, l.title, a.display_name AS name, j.match_score, j.needs_visa "
                      "FROM listing.job_applications j JOIN listing.listings l ON l.id = j.listing_id "
                      "JOIN identity.accounts a ON a.id = j.applicant_account_id WHERE j.id = CAST(:id AS uuid)",
                {"id": ev.payload.get("application_id")})
            if row:
                facts = [("applicant", row["name"] or ""), ("job", row["title"])]
                if row["match_score"] is not None:
                    facts.append(("match", f"{int(row['match_score'])}%"))
                await email_account(conn, settings, row["account_id"], "job_application",
                                    {"name": row["name"] or "", "title": row["title"]},
                                    f"/account/listings/{ev.aggregate_id}/applicants", details=facts)
            return


def _money(amount: object, currency: object) -> str:
    try:
        return f"{int(amount) / 100:,.0f} {currency or ''}".strip()  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return ""


async def assistant(settings: Settings, ev: Event) -> None:
    """Personal reply agents and agent-to-agent sessions."""
    from vendii.modules.messaging import agent

    if ev.type == "message.created" and ev.payload.get("kind") == "text":
        await agent.on_message(settings, ev.aggregate_id, uuid.UUID(ev.payload["message_id"]))
    elif ev.type == "hub.buyer_message":
        # A buyer wrote in a listing chat on the messages hub: the seller's assistant may answer there.
        from vendii.modules.integrations import deal_agent

        await deal_agent.on_buyer_message(settings, ev.payload)
    elif ev.type == "agent_session.started":
        await agent.run_session(settings, uuid.UUID(ev.payload["session_id"]))


async def translator(settings: Settings, ev: Event) -> None:
    """Chat messages translated for readers of another language (Q-pip engine, paid from AI credits)."""
    from vendii.modules.messaging import translate

    if ev.type == "message.created" and ev.payload.get("kind") == "text":
        await translate.on_message(settings, ev.aggregate_id, uuid.UUID(ev.payload["message_id"]))


async def workspace_sync(settings: Settings, ev: Event) -> None:
    """Keep each business's Q-pip workspace in step: plan, suspension, who may sign in."""
    from vendii.modules.integrations import workspace

    if not settings.qpip_enabled:
        return
    if ev.type in {"subscription.activated", "subscription.expired", "account.status_changed"}:
        await workspace.sync_plan(settings, ev.aggregate_id)
    elif ev.type in {"organization.member_removed", "organization.member_restored"}:
        await workspace.sign_out_person(settings, ev.aggregate_id, ev.payload["user_id"],
                                        disabled=ev.type == "organization.member_removed")
    if ev.type in {"organization.member_removed", "organization.member_restored", "identity.member_removed",
                   "identity.member_added"}:
        # Someone who left the company leaves its groups; the groups' chats follow.
        from vendii.modules.identity import groups

        await groups.sync_account(settings, ev.aggregate_id)
    elif ev.type == "identity.user_suspended":
        async with db.engine().begin() as conn:
            orgs = await db.fetch_all(conn, "SELECT w.account_id FROM integrations.qpip_workspaces w JOIN identity.accounts a "
                                            "ON a.id = w.account_id JOIN identity.organization_members m ON m.organization_id "
                                            "= a.organization_id WHERE m.user_id = :u", {"u": ev.aggregate_id})
        for o in orgs:
            await workspace.sign_out_person(settings, o["account_id"], ev.aggregate_id, disabled=True)


async def negotiation_agent(settings: Settings, ev: Event) -> None:
    from vendii.modules.integrations import deal_agent
    from vendii.modules.negotiation import agents
    from vendii.modules.negotiation.service import agent_step

    if ev.type == "offer.created":
        other = "seller" if ev.payload.get("side") == "buyer" else "buyer"
        await agent_step(settings, ev.aggregate_id, other)  # type: ignore[arg-type]
        if settings.qpip_enabled:  # where it stands shows in the buyer's listing chat too
            await deal_agent.on_offer(settings, ev.aggregate_id, ev.payload)
        if ev.payload.get("side") == "buyer":
            await deal_agent.report_ready(ev.aggregate_id)
    elif ev.type in {"negotiation.confirmation_needed", "negotiation.agreed"} and settings.qpip_enabled:
        await deal_agent.on_offer(settings, ev.aggregate_id, {
            **ev.payload, "event": "agreed" if ev.type == "negotiation.confirmation_needed" else "confirmed"})
    elif ev.type == "negotiation.agent_enabled":
        await agent_step(settings, ev.aggregate_id, ev.payload["side"])
    elif ev.type == "hunt.matched":
        await agents.hunt_matched(settings, ev.aggregate_id, uuid.UUID(ev.payload["listing_id"]))
    elif ev.type == "hunt.started":
        await agents.hunt_scan(settings, ev.aggregate_id)


async def media_importer(settings: Settings, ev: Event) -> None:
    """Copies a photo from the page a seller imported, then hands it to the normal media pipeline."""
    import hashlib

    from vendii.core.outbox import emit
    from vendii.modules.listing.importer import MAX_IMAGE_BYTES, ImportBlocked, safe_get
    from vendii.modules.media.service import s3

    if ev.type != "media.import_requested":
        return
    async with db.engine().begin() as conn:
        a = await db.fetch_one(conn, "SELECT id, storage_key, status FROM media.assets WHERE id = :id FOR UPDATE",
                               {"id": ev.aggregate_id})
        if a is None or a["status"] != "uploaded":
            return
        try:
            _, ctype, data = await safe_get(ev.payload["url"], max_bytes=MAX_IMAGE_BYTES,
                                            accept="image/avif,image/webp,image/jpeg,image/png,image/*;q=0.8",
                                            proxy=settings.import_proxy_url or None, timeout_s=15)
            if ctype not in {"image/jpeg", "image/png", "image/webp", "image/avif", "image/heic", "image/heif"}:
                raise ImportBlocked(f"not a photo ({ctype or 'unknown type'})", code="import_not_image")
        except Exception as exc:
            reason = getattr(exc, "message", None) or "could not download"
            await db.execute(conn, "UPDATE media.assets SET status = 'rejected', moderation = moderation || "
                                   "jsonb_build_object('rejected', CAST(:r AS text)) WHERE id = :id", {"r": reason, "id": a["id"]})
            return
        await asyncio.to_thread(s3(settings).upload_fileobj, io.BytesIO(data), settings.s3_bucket, a["storage_key"],
                                ExtraArgs={"ContentType": ctype})
        await db.execute(conn, "UPDATE media.assets SET mime_type = :m, bytes = :b, sha256 = :s, status = 'processing' "
                               "WHERE id = :id", {"m": ctype, "b": len(data), "s": hashlib.sha256(data).hexdigest(),
                                                  "id": a["id"]})
        await emit(conn, None, event_type="media.uploaded", aggregate_type="media", aggregate_id=a["id"])


async def media_processor(settings: Settings, ev: Event) -> None:
    from vendii.modules.media.processing import ImageRejected, hamming, process
    from vendii.modules.media.service import s3, variant_key

    if ev.type != "media.uploaded":
        return
    async with db.engine().begin() as conn:
        a = await db.fetch_one(conn, "SELECT * FROM media.assets WHERE id = :id FOR UPDATE", {"id": ev.aggregate_id})
        if a is None or a["status"] != "processing":
            return
        if a["kind"] != "image":
            await db.execute(conn, "UPDATE media.assets SET status = 'ready' WHERE id = :id", {"id": a["id"]})
            return
        client = s3(settings)
        obj = await asyncio.to_thread(client.get_object, Bucket=settings.s3_bucket, Key=a["storage_key"])
        data = await asyncio.to_thread(obj["Body"].read)
        try:
            from vendii.core.platform_settings import setting

            marked = str(await setting(conn, "media.watermark_listings", True)).lower() != "false"
            result = await asyncio.to_thread(partial(process, data, a["purpose"], add_watermark=marked))
        except ImageRejected as exc:
            await db.execute(conn, "UPDATE media.assets SET status = 'rejected', moderation = "
                                   "jsonb_set(moderation, '{rejected}', to_jsonb(CAST(:r AS text))) WHERE id = :id",
                             {"r": str(exc), "id": a["id"]})
            return
        if result.sha256 != a["sha256"]:
            await db.execute(conn, "UPDATE media.assets SET status = 'rejected' WHERE id = :id", {"id": a["id"]})
            return
        cache = "private, max-age=3600" if a["is_private"] else "public, max-age=31536000, immutable"
        for v in result.variants:
            key = variant_key(a["purpose"], a["id"], v.name, private=bool(a["is_private"]))
            await asyncio.to_thread(client.upload_fileobj, io.BytesIO(v.data), settings.s3_bucket, key,
                                    ExtraArgs={"ContentType": v.mime, "CacheControl": cache})
            await db.execute(conn, "INSERT INTO media.variants (asset_id, variant, storage_key, width, height, bytes) "
                                   "VALUES (:a, :v, :k, :w, :h, :b) ON CONFLICT (asset_id, variant) DO UPDATE SET "
                                   "storage_key = EXCLUDED.storage_key",
                             {"a": a["id"], "v": v.name, "k": key, "w": v.width, "h": v.height, "b": len(v.data)})
        # Same photo used by someone else = strong duplicate/scam signal (stolen listing photos).
        near = await db.fetch_all(conn, "SELECT id, owner_account_id, dhash FROM media.assets WHERE dhash IS NOT NULL "
                                        "AND purpose = 'listing' AND owner_account_id <> :o AND id <> :id "
                                        "AND (sha256 = :sha OR phash = :ph) LIMIT 20",
                                  {"o": a["owner_account_id"], "id": a["id"], "sha": result.sha256, "ph": result.phash})
        reused = [r for r in near if hamming(r["dhash"], result.dhash) <= 6]
        moderation = {"reused_by_other_accounts": len(reused)}
        await db.execute(conn, "UPDATE media.assets SET status = 'ready', width = :w, height = :h, dhash = :d, phash = :p, "
                               "exif_stripped = true, moderation = moderation || CAST(:m AS jsonb) WHERE id = :id",
                         {"w": result.width, "h": result.height, "d": result.dhash, "p": result.phash,
                          "m": db.jsonb(moderation), "id": a["id"]})
        if reused:
            await db.execute(conn, "INSERT INTO trust.signals (subject_type, subject_id, signal_key, polarity, source, evidence) "
                                   "VALUES ('account', :a, 'image_reused_from_other_account', 'negative', 'system', "
                                   "CAST(:e AS jsonb))",
                             {"a": a["owner_account_id"], "e": db.jsonb({"asset_id": str(a["id"]),
                                                                         "matches": [str(r["id"]) for r in reused]})})


async def duplicate_detector(settings: Settings, ev: Event) -> None:
    """On publish: compare with active neighbours (same category + transaction, nearby or same area)."""
    from vendii.modules.trust.service import duplicate_probability

    if ev.type not in {"listing.published", "listing.submitted_for_review"}:
        return
    async with db.engine().begin() as conn:
        me = await db.fetch_one(conn, "SELECT id, account_id, category_id, transaction_type, location_id, point, "
                                      "price_eur_minor, attributes, title FROM listing.listings WHERE id = :id", {"id": ev.aggregate_id})
        if me is None:
            return
        others = await db.fetch_all(conn, """
            SELECT o.id, o.account_id, o.location_id, o.price_eur_minor, o.attributes, o.title,
                   CASE WHEN o.point IS NOT NULL AND m.point IS NOT NULL THEN ST_Distance(o.point, m.point) END AS distance_m,
                   (SELECT count(*) FROM listing.listing_media a JOIN media.assets x ON x.id = a.asset_id
                      JOIN listing.listing_media b ON b.listing_id = m.id JOIN media.assets y ON y.id = b.asset_id
                     WHERE a.listing_id = o.id AND (x.sha256 = y.sha256 OR (x.dhash IS NOT NULL AND x.dhash = y.dhash))) AS image_matches
              FROM listing.listings m JOIN listing.listings o ON o.category_id = m.category_id
               AND o.transaction_type = m.transaction_type AND o.id <> m.id AND o.deleted_at IS NULL
               AND o.status IN ('active','pending_review','reserved','under_offer')
               AND (o.location_id = m.location_id OR (o.point IS NOT NULL AND m.point IS NOT NULL
                    AND ST_DWithin(o.point, m.point, 300)))
             WHERE m.id = :id LIMIT 200""", {"id": ev.aggregate_id})
        worst = 0
        for o in others:
            prob, comp = duplicate_probability(me, o, image_matches=o["image_matches"], distance_m=o["distance_m"])
            if prob < 60:
                continue
            worst = max(worst, prob)
            a, b = sorted([me["id"], o["id"]], key=str)
            await db.execute(conn, "INSERT INTO trust.duplicate_candidates (listing_a_id, listing_b_id, probability, components, "
                                   "same_owner) VALUES (:a, :b, :p, CAST(:c AS jsonb), :so) ON CONFLICT (listing_a_id, listing_b_id) "
                                   "DO UPDATE SET probability = EXCLUDED.probability, components = EXCLUDED.components",
                             {"a": a, "b": b, "p": prob, "c": db.jsonb(comp), "so": o["account_id"] == me["account_id"]})
            if o["account_id"] != me["account_id"] and prob >= 75:
                await db.execute(conn, "INSERT INTO trust.moderation_cases (queue, subject_type, subject_id, priority, "
                                       "ai_recommendation) SELECT 'duplicates', 'listing', :id, 2, CAST(:r AS jsonb) WHERE NOT EXISTS "
                                       "(SELECT 1 FROM trust.moderation_cases WHERE subject_id = :id AND queue = 'duplicates' "
                                       "AND status <> 'resolved')",
                                 {"id": me["id"], "r": db.jsonb({"duplicate_of": str(o["id"]), "probability": prob})})
        await db.execute(conn, "UPDATE listing.listings SET duplicate_risk = :w WHERE id = :id", {"w": worst, "id": me["id"]})


async def trust_updater(settings: Settings, ev: Event) -> None:
    from vendii.modules.trust.service import recompute

    targets: list[str] = []
    if ev.aggregate_type == "account":
        targets.append(str(ev.aggregate_id))
    if (ev.type in {"deal.state_changed", "trust.report_received"} or ev.type.startswith("identity.")) \
            and ev.actor_account_id:
        targets.append(ev.actor_account_id)
    if targets:
        async with db.engine().begin() as conn:
            await recompute(conn, [uuid.UUID(t) for t in dict.fromkeys(targets)])


async def nearby_prefetch(settings: Settings, ev: Event) -> None:
    """On publish or when the location changes: look up nearby places so the listing page has them at once."""
    from vendii.modules.geo import nearby

    if ev.type not in {"listing.published", "listing.updated"}:
        return
    if ev.type == "listing.updated" and "location" not in (ev.payload.get("fields") or []):
        return
    await nearby.for_listing(ev.aggregate_id)


async def pusher(settings: Settings, ev: Event) -> None:
    """Sends each stored notification as a push to the account's phones and browsers."""
    if ev.type != "notification.created":
        return
    from vendii.modules.notify.push import send_to_account

    p = ev.payload
    async with db.engine().begin() as conn:
        await send_to_account(conn, settings, ev.aggregate_id, {
            "id": p.get("notification_id"), "kind": p.get("kind"), "title_key": p.get("title_key"),
            "params": p.get("params") or {}, "link": p.get("link")})


GROUPS: dict[str, Handler] = {
    "pusher": pusher,
    "duplicate-detector": duplicate_detector,
    "nearby-places": nearby_prefetch,
    "trust-updater": trust_updater,
    "search-indexer": search_indexer,
    "saved-search-matcher": saved_search_matcher,
    "notifier": notifier,
    "assistant": assistant,
    "translator": translator,
    "workspace-sync": workspace_sync,
    "negotiation-agent": negotiation_agent,
    "media-importer": media_importer,
    "media-processor": media_processor,
}


def _decode(entry_id: str, f: dict[str, str]) -> Event:
    return Event(id=f["id"], type=f["type"], aggregate_type=f["agg"], aggregate_id=uuid.UUID(f["agg_id"]),
                 actor_account_id=f.get("actor", ""), payload=orjson.loads(f["payload"]))


async def run_group(settings: Settings, group: str, handler: Handler, stop: asyncio.Event) -> None:
    r = redis()
    consumer = f"{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
    try:
        await r.xgroup_create(EVENTS_STREAM, group, id="0", mkstream=True)
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise
    log.info("consumer_started", group=group, consumer=consumer)
    last_claim = 0.0
    from vendii.workers.relay import heartbeat

    while not stop.is_set():
        await heartbeat(f"group:{group}")
        loop_time = asyncio.get_running_loop().time()
        batch: list[tuple[str, dict[str, str]]] = []
        if loop_time - last_claim > 30:  # pick up events whose consumer died mid-flight
            last_claim = loop_time
            claimed_resp: Any = await r.xautoclaim(EVENTS_STREAM, group, consumer, min_idle_time=60_000, count=50)
            batch.extend(claimed_resp[1])
        if not batch:
            resp: Any = await r.xreadgroup(group, consumer, {EVENTS_STREAM: ">"}, count=50, block=2000)
            batch = [e for _, entries in resp for e in entries] if resp else []
        for entry_id, fields in batch:
            try:
                await handler(settings, _decode(entry_id, fields))
                await r.xack(EVENTS_STREAM, group, entry_id)
            except Exception as exc:
                pending: Any = await r.xpending_range(EVENTS_STREAM, group, min=entry_id, max=entry_id, count=1)
                deliveries = pending[0]["times_delivered"] if pending else 1
                log.exception("event_handler_failed", group=group, event=fields.get("type"), deliveries=deliveries)
                if deliveries >= MAX_DELIVERIES:
                    dead: dict[Any, Any] = {**fields, "group": group, "error": str(exc)[:500]}
                    await r.xadd(DEAD_LETTER, dead, maxlen=100_000)
                    await r.xack(EVENTS_STREAM, group, entry_id)
