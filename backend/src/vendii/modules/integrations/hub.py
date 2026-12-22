"""VENDII's messaging hub on Q-pip: one company for support and for the chats between buyers and sellers.

How it is split and linked:

* The hub is one Q-pip company (`vendii:hub`). Everyone with a VENDII account signs in to it with a 5-minute
  SSO token. Staff whose role has messaging permissions sign in as agents (or admins), but only after their
  authenticator code when the dashboard asks for one; everyone else signs in as a customer.
* Support: a signed-in person writes to VENDII from the messages button; Q-pip routes it to a team (General
  support, Billing, Trust & Safety, Mediation, Jobs) and to the least busy agent who is online.
* Listing chats: only VENDII opens one, for one buyer and one listing. The people on the selling side are the
  seller (or, for a business, the person who answers for it) and the broker, if any. Nobody can add people or
  start a chat with a stranger. When the listing is sold, rented, ended or removed, VENDII closes its chats: the
  history stays, nobody can write. If the listing comes back, they reopen. Staff can read one only after one of
  its people reports it.
* Business team spaces stay separate (workspace.py): one Q-pip company per business, on its paid plan.
* `messaging.provider` decides where a new listing chat opens ('qpip' = the messages bar, the default once the hub
  is connected, or 'vendii' = VENDII's own messenger).
  `messaging.dock` shows the floating messages bar to signed-in people (on by default since 0047).
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotAvailable, NotFound, UpstreamFailed, ValidationFailed
from vendii.core.logging import log
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting
from vendii.modules.billing import quota
from vendii.modules.integrations import qpip
from vendii.modules.integrations.workspace import _open, _origin, _seal

HUB_SPACE = "vendii"
JOBS = "jobs"  # job ads keep VENDII's messenger: hiring (applications, interviews, offers) is built on it
OPEN_STATUSES = {"active", "reserved", "under_offer"}
# Listing state → why its chats closed (Q-pip shows the reason to both sides).
CLOSE_REASON = {"sold": "sold", "rented": "rented", "expired": "expired", "archived": "ended", "rejected": "removed"}
CLOSED_SQL = "(l.deleted_at IS NOT NULL OR l.status IN ('sold','rented','archived','expired','rejected'))"
BATCH = 50
# Looks of the messages bar (Q-pip dock skins); neon follows the site's light or dark theme.
SKINS = ("neon", "aurora", "sunset", "ocean", "glass")
# Q-pip company ids: "t_" and a random URL-safe tail.
_TENANT_ID = re.compile(r"t_[A-Za-z0-9_-]{4,64}")

SUPPORT_TEAMS: list[dict[str, str]] = [
    {"name": "General support", "description": "Accounts, listings and how VENDII works"},
    {"name": "Billing", "description": "Plans, payments, invoices and refunds"},
    {"name": "Trust & Safety", "description": "Reports, scams and blocked accounts"},
    {"name": "Mediation", "description": "Deals that VENDII mediates"},
    {"name": "Jobs", "description": "Job listings, applications and company pages"},
]
ORG_ANSWER_ROLES = ("owner", "admin", "manager", "agent")


def deal_key(listing_id: uuid.UUID | str, buyer_account_id: uuid.UUID | str) -> str:
    return f"listing:{listing_id}:{buyer_account_id}"


def hub_role(permissions: frozenset[str] | set[str], *, mfa_ok: bool) -> str:
    """Q-pip role for a VENDII person in the hub. Staff powers only after the authenticator code, when required."""
    if not permissions or not mfa_ok:
        return "customer"
    if "*" in permissions or (_grants(permissions, "messaging.write") and _grants(permissions, "staff.read")):
        return "admin"
    if _grants(permissions, "messaging.read"):
        return "agent"
    return "customer"


def _grants(p: frozenset[str] | set[str], permission: str) -> bool:
    if "*" in p or permission in p:
        return True
    area, _, verb = permission.partition(".")
    return f"{area}.*" in p or (verb == "read" and f"{area}.write" in p)


def price_label(amount: int | None, currency: str | None, minor_units: int | None) -> str | None:
    if amount is None or not currency:
        return None
    units = 2 if minor_units is None else minor_units
    value = amount / (10 ** units) if units else amount
    return f"{value:,.{units if value % 1 else 0}f} {currency}"


async def _row(conn: AsyncConnection) -> dict[str, Any] | None:
    return await db.fetch_one(conn, "SELECT * FROM integrations.qpip_hub WHERE id")


async def _flag(conn: AsyncConnection, key: str) -> bool:
    return str(await setting(conn, key, False)).lower() in {"true", "1", "yes"}


async def provider(conn: AsyncConnection) -> str:
    p = str(await setting(conn, "messaging.provider", "qpip") or "qpip")
    return p if p in {"vendii", "qpip"} else "qpip"


# --- status and set-up (owner dashboard) -------------------------------------------------------------------

async def status(settings: Settings) -> dict[str, Any]:
    async with db.read_only() as conn:
        hub = await _row(conn)
        out = {
            "available": settings.qpip_enabled,
            "embed_base": settings.qpip_public_url.rstrip("/") or None,
            "connected": hub is not None,
            "tenant_id": hub["tenant_id"] if hub else None,
            "last_synced_at": hub["last_synced_at"] if hub else None,
            "last_error": hub["last_error"] if hub else None,
            "provider": await provider(conn),
            "dock": await _flag(conn, "messaging.dock"),
            "dock_skin": await _skin(conn),
            "support_tenant_id": str(await setting(conn, "qpip.support_tenant_id", "") or "") or None,
            "listing_chats": await db.fetch_one(
                conn, "SELECT count(*) FILTER (WHERE closed_at IS NULL) AS open, count(*) FILTER (WHERE closed_at IS NOT NULL) "
                      "AS closed FROM integrations.qpip_deals"),
            "workspaces": await db.fetch_val(conn, "SELECT count(*) FROM integrations.qpip_workspaces WHERE status = 'active'"),
        }
    return out


def _tenant_ref(value: Any) -> str | None:
    """A Q-pip company id as people paste it: trimmed, without the quotes a JSON setting may leave around it."""
    ref = str(value or "").strip().strip('"').strip("'").strip()
    if not ref:
        return None
    if not _TENANT_ID.fullmatch(ref):
        raise ValidationFailed("A Q-pip company id looks like t_ followed by letters and digits.",
                               code="support_company_id_invalid")
    return ref


async def connect(settings: Settings, ctx: RequestContext, *, support_tenant_id: str | None = None) -> dict[str, Any]:
    """Create the hub, or link the support company made by hand, then set up teams and staff. Safe to repeat.

    The support company's id can come with the request (pasted on the hub page) or from qpip.support_tenant_id;
    the page's box wins (left empty, a new company is made) and, once Q-pip accepts it, is what the setting keeps.
    """
    uid = ctx.actor.require_user()
    if not settings.qpip_enabled:
        raise NotAvailable("Q-pip is not set up on this server", code="workspace_unavailable")
    pasted = _tenant_ref(support_tenant_id)
    async with db.read_only() as conn:
        hub = await _row(conn)
        if hub:
            adopt = None
        elif support_tenant_id is not None:  # sent from the hub page, even empty: an empty box means a new company
            adopt = pasted
        else:
            adopt = _tenant_ref(await setting(conn, "qpip.support_tenant_id", ""))
        me = await db.fetch_one(conn, "SELECT u.email::text AS email, u.locale, a.display_name FROM identity.users u "
                                      "LEFT JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' "
                                      "WHERE u.id = :u", {"u": uid})
    if me is None or not me["email"]:
        raise ValidationFailed("add an email address to your account first", code="email_required")
    try:
        res = await qpip.ensure_hub(settings, name="VENDII", admin_email=me["email"],
                                    admin_name=me["display_name"] or me["email"], lang=me["locale"] or "en",
                                    allowed_origins=[_origin(settings.public_web_url)], adopt_tenant_id=adopt)
    except UpstreamFailed as exc:
        # The support company named in qpip.support_tenant_id is kept rather than made again, so a wrong id stops
        # here with a message that says which setting to fix, instead of quietly creating a second company.
        upstream = (exc.details or {}).get("qpip_code")
        if adopt and upstream == "NOT_FOUND":
            raise ValidationFailed(f"Q-pip has no company with the id {adopt} (Settings → qpip.support_tenant_id). "
                                   "Copy the id of the support company from Q-pip's owner console, or clear the "
                                   "setting to create a new company.", code="support_company_not_found") from exc
        if adopt and upstream == "CONFLICT":
            raise ValidationFailed(f"The Q-pip company {adopt} is already linked to another platform reference.",
                                   code="support_company_linked") from exc
        raise
    tenant_id = res["company"]["id"]
    hook = res.get("webhook") or {}
    if hook and not hook.get("secret") and (hub is None or hub["webhook_secret_enc"] is None):
        # Q-pip never shows a webhook secret twice: rotate to learn one when VENDII has none.
        hook = (await qpip.rotate_hub(settings, "webhook")).get("webhook") or hook
    async with db.transaction(ctx) as conn:
        await db.execute(
            conn,
            "INSERT INTO integrations.qpip_hub (id, tenant_id, sso_secret_enc, webhook_id, webhook_secret_enc, last_synced_at, "
            "created_by) VALUES (true, :t, :sso, :wid, :wsec, now(), :u) ON CONFLICT (id) DO UPDATE SET "
            "tenant_id = EXCLUDED.tenant_id, sso_secret_enc = EXCLUDED.sso_secret_enc, "
            "webhook_id = coalesce(EXCLUDED.webhook_id, integrations.qpip_hub.webhook_id), "
            "webhook_secret_enc = coalesce(EXCLUDED.webhook_secret_enc, integrations.qpip_hub.webhook_secret_enc), "
            "last_synced_at = now(), last_error = NULL",
            {"t": tenant_id, "sso": _seal(settings, res["sso_secret"], "qpip-sso:hub"), "wid": hook.get("id"),
             "wsec": _seal(settings, hook["secret"], "qpip-webhook:hub") if hook.get("secret") else None, "u": uid})
        # The Help button for people who are not signed in talks to the same company.
        await db.execute(conn, "UPDATE admin.settings SET value = CAST(:v AS jsonb) WHERE key = 'qpip.support_tenant_id'",
                         {"v": db.jsonb(tenant_id)})
        await audit(conn, ctx, action="messaging.hub_connected", target_type="setting", target_id=None,
                    after={"tenant_id": tenant_id, "adopted": bool(adopt) and adopt == tenant_id})
    await qpip.hub_teams(settings, [{"name": t["name"], "description": t["description"]} for t in SUPPORT_TEAMS])
    await sync_staff(settings)
    return await status(settings)


async def _staff_people(conn: AsyncConnection) -> list[dict[str, Any]]:
    rows = await db.fetch_all(
        conn, "SELECT m.user_id, array_agg(DISTINCT p) AS permissions, u.email::text AS email, u.locale, "
              "a.display_name FROM admin.staff_members m JOIN admin.staff_roles r ON r.key = m.role_key "
              "JOIN identity.users u ON u.id = m.user_id "
              "LEFT JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' "
              "CROSS JOIN LATERAL unnest(r.permissions) AS p GROUP BY m.user_id, u.email, u.locale, a.display_name")
    out = []
    for r in rows:
        role = hub_role(frozenset(r["permissions"] or []), mfa_ok=True)
        if role != "customer":
            out.append({**r, "role": role})
    return out


async def sync_staff(settings: Settings) -> dict[str, int]:
    """Staff with messaging permissions become agents/admins in the hub; people who lost them go back to customer."""
    async with db.read_only() as conn:
        if await _row(conn) is None:
            raise NotFound("the messaging hub is not connected", code="hub_not_connected")
        staff = await _staff_people(conn)
    want = {qpip.person_ref(s["user_id"]) for s in staff}
    for s in staff:
        await qpip.hub_person(settings, s["user_id"], name=s["display_name"] or s["email"] or "VENDII", role=s["role"],
                              lang=s["locale"], email=s["email"])
    demoted = 0
    for p in (await qpip.hub_overview(settings)).get("staff") or []:
        uid = qpip.user_from_ref(p.get("external_id"))
        if uid is not None and p.get("external_id") not in want:
            await qpip.hub_person(settings, uid, name=p.get("name") or "VENDII", role="customer")
            demoted += 1
    async with db.engine().begin() as conn:
        await db.execute(conn, "UPDATE integrations.qpip_hub SET last_synced_at = now(), last_error = NULL WHERE id")
    return {"staff": len(staff), "demoted": demoted}


async def save_team(settings: Settings, ctx: RequestContext, name: str, description: str | None,
                    members: list[uuid.UUID]) -> dict[str, Any]:
    """Who answers for one support team. Members must be staff with messaging permissions."""
    async with db.read_only() as conn:
        if await _row(conn) is None:
            raise NotFound("the messaging hub is not connected", code="hub_not_connected")
        staff = {s["user_id"] for s in await _staff_people(conn)}
    unknown = [m for m in members if m not in staff]
    if unknown:
        raise ValidationFailed("only staff with messaging permissions can be in a support team", code="not_messaging_staff")
    team: dict[str, Any] = {"name": name, "members": [qpip.person_ref(m) for m in members]}
    if description is not None:
        team["description"] = description
    out = await qpip.hub_teams(settings, [team])
    async with db.transaction(ctx) as conn:
        await audit(conn, ctx, action="messaging.team_saved", target_type="setting", target_id=None,
                    after={"team": name, "members": len(members)})
    return out


# --- signing in (everyone) -----------------------------------------------------------------------------------

async def _me(conn: AsyncConnection, uid: uuid.UUID) -> dict[str, Any]:
    me = await db.fetch_one(conn, "SELECT u.email::text AS email, u.email_verified_at, u.locale, a.display_name "
                                  "FROM identity.users u LEFT JOIN identity.accounts a ON a.user_id = u.id "
                                  "AND a.kind = 'individual' WHERE u.id = :u AND u.deleted_at IS NULL", {"u": uid})
    if me is None:
        raise NotFound("account not found")
    return me


async def token(settings: Settings, ctx: RequestContext) -> dict[str, Any]:
    """A 5-minute, single-use SSO token for this person in the hub."""
    from vendii.core.staff import load_staff

    uid = ctx.actor.require_user()
    async with db.read_only() as conn:
        hub = await _row(conn)
        if hub is None:
            raise NotFound("messages are not available right now", code="hub_not_connected")
        me = await _me(conn, uid)
        grant = await load_staff(conn, uid)
        accounts = await my_accounts(conn, uid)
    role = "customer"
    if grant is not None:
        role = hub_role(grant.permissions, mfa_ok=bool(ctx.actor.mfa) or not grant.require_mfa)
    secret = _open(settings, hub["sso_secret_enc"], "qpip-sso:hub")
    tok = qpip.sso_token(secret, user_id=uid, name=me["display_name"] or (me["email"] or "VENDII user"),
                         email=me["email"] if me["email_verified_at"] else None, role=role, lang=me["locale"] or "en",
                         tenant_id=hub["tenant_id"], scopes=[qpip.account_scope(a) for a in accounts])
    del secret
    return {"space": HUB_SPACE, "tenant_id": hub["tenant_id"], "token": tok, "expires_in": qpip.SSO_TTL_S,
            "role": role, "embed_base": settings.qpip_public_url.rstrip("/") or None}


async def my_accounts(conn: AsyncConnection, uid: uuid.UUID) -> list[uuid.UUID]:
    """The accounts a person may act for: their own, then each business they are a member of."""
    rows = await db.fetch_all(
        conn, "SELECT a.id FROM identity.accounts a WHERE a.user_id = :u AND a.status = 'active' "
              "UNION SELECT a.id FROM identity.organization_members m JOIN identity.accounts a "
              "ON a.organization_id = m.organization_id AND a.status = 'active' "
              "WHERE m.user_id = :u AND m.removed_at IS NULL LIMIT 20", {"u": uid})
    return [r["id"] for r in rows]


async def dock(settings: Settings, ctx: RequestContext) -> dict[str, Any]:
    """What the floating messages bar shows, for the account the person is acting as right now.

    * Their own account: chats about listings (as the buyer, or on their own listings) and their chats with VENDII
      support.
    * A business: chats about the business's listings that this person answers, and the business's chats with
      VENDII support.
    * Acting for a business: also its workspace (its people and groups), in a tab of its own.
    The hub is one Q-pip company for everyone, so its space carries the acting account as a scope; deals and
    support chats are tagged with their accounts, and the bar shows only the matching ones.
    """
    uid = ctx.actor.require_user()
    base = settings.qpip_public_url.rstrip("/")
    acting = ctx.actor.account_id
    if acting is not None and settings.qpip_enabled:
        await _ensure_workspace(settings, ctx, uid, acting)
    async with db.read_only() as conn:
        hub = await _row(conn)
        company = None if acting is None else await db.fetch_one(
            conn, "SELECT a.display_name, (SELECT v.storage_key FROM media.variants v WHERE v.asset_id = a.avatar_media_id "
                  "AND v.variant IN ('square_256', 'square_96') ORDER BY v.variant = 'square_256' DESC LIMIT 1) AS logo_key "
                  "FROM identity.accounts a WHERE a.id = :a AND a.kind = 'organization'", {"a": acting})
        on = await _flag(conn, "messaging.dock")
        chats_in_hub = await provider(conn) == "qpip"
        spaces: list[dict[str, Any]] = []
        if hub is not None:
            # Acting for a company: the bar shows the company, not the person, so it is clear who is writing.
            acting_as = None
            if company is not None:
                logo = company["logo_key"]
                acting_as = {"name": company["display_name"],
                             "avatar": f"{settings.s3_public_url.rstrip('/')}/{logo}" if logo and settings.s3_public_url else None}
            spaces.append({"id": HUB_SPACE, "tenant_id": hub["tenant_id"], "label": "VENDII", "kind": "hub",
                           "scope": qpip.account_scope(acting) if acting is not None else None, "as": acting_as})
            # The Workspace tab belongs to the company being acted for, and only to it: acting as yourself, the
            # bar has your own chats and no workspace, so the two never mix.
            rows = [] if acting is None else await db.fetch_all(
                conn, "SELECT a.id, a.display_name, w.tenant_id FROM identity.organization_members m "
                      "JOIN identity.accounts a ON a.organization_id = m.organization_id AND a.status = 'active' "
                      "JOIN integrations.qpip_workspaces w ON w.account_id = a.id AND w.status = 'active' "
                      "WHERE m.user_id = :u AND m.removed_at IS NULL AND a.id = :a", {"u": uid, "a": acting})
            spaces += [{"id": f"ws:{r['id']}", "tenant_id": r["tenant_id"], "label": r["display_name"], "kind": "team"}
                       for r in rows]
        site_skin = await _skin(conn)
        mine = None
        if ctx.actor.account_id is not None:
            mine = await db.fetch_val(conn, "SELECT dock_skin FROM messaging.presence WHERE account_id = :a",
                                      {"a": ctx.actor.account_id})
    ready = bool(hub is not None and base and settings.qpip_enabled)
    # `enabled` shows the bar; the spaces are there whenever the hub is, for the full /messages page.
    # `listing_chats` says where "Message the seller" opens: "hub" lets the page open the bar straight away.
    return {"enabled": bool(on and ready), "embed_base": base or None, "spaces": spaces if ready else [],
            "listing_chats": "hub" if chats_in_hub and ready else "vendii",
            "skin": mine if mine in SKINS else site_skin, "site_skin": site_skin, "my_skin": mine}


async def _ensure_workspace(settings: Settings, ctx: RequestContext, uid: uuid.UUID, account_id: uuid.UUID) -> None:
    """A company's workspace (its people and groups in the bar) is made the first time its owner or an admin
    opens the bar while acting for it, when the plan includes it. Never fails the bar: a problem is logged and
    tried again on the next visit."""
    from vendii.modules.integrations import workspace

    async with db.read_only() as conn:
        row = await db.fetch_one(
            conn, "SELECT m.role, w.account_id AS has_ws FROM identity.accounts a "
                  "JOIN identity.organization_members m ON m.organization_id = a.organization_id AND m.user_id = :u "
                  "AND m.removed_at IS NULL LEFT JOIN integrations.qpip_workspaces w ON w.account_id = a.id "
                  "WHERE a.id = :a AND a.kind = 'organization' AND a.status = 'active'", {"a": account_id, "u": uid})
        if row is None or row["has_ws"] is not None or row["role"] not in workspace.ADMIN_ROLES:
            return
        plan = await quota.plan_for(conn, account_id)
    if not plan["entitlements"].get("workspace"):
        return
    try:
        await workspace.enable(settings, ctx, account_id)
    except Exception as exc:  # the bar must open even when Q-pip can't be reached
        log.warning(f"workspace_auto_enable_failed account={account_id} reason={getattr(exc, 'code', type(exc).__name__)}")


async def _skin(conn: AsyncConnection) -> str:
    value = await setting(conn, "messaging.dock_skin", "neon")
    return value if value in SKINS else "neon"


async def dock_token(settings: Settings, ctx: RequestContext, space: str) -> dict[str, Any]:
    from vendii.modules.integrations import workspace

    if space == HUB_SPACE:
        return await token(settings, ctx)
    if space.startswith("ws:"):
        try:
            account_id = uuid.UUID(space[3:])
        except ValueError as exc:
            raise NotFound("space not found") from exc
        out = await workspace.token(settings, ctx, account_id)
        return {**out, "space": space}
    raise NotFound("space not found")


# --- listing chats ------------------------------------------------------------------------------------------

async def _answerer(conn: AsyncConnection, account_id: uuid.UUID, listing: dict[str, Any],
                    current: uuid.UUID | None) -> dict[str, Any] | None:
    """The person who answers for an account: the person themself, or for a business, one of its people."""
    acc = await db.fetch_one(conn, "SELECT id, kind, user_id, organization_id, display_name, status FROM identity.accounts "
                                   "WHERE id = :a", {"a": account_id})
    if acc is None or acc["status"] != "active":
        return None
    if acc["kind"] == "individual":
        u = await _person(conn, acc["user_id"])
        return None if u is None else {**u, "business": None}
    # A business: who answered before, else the listing's agent, else who posted it, else its owner.
    candidates = [current, listing.get("agent_user_id"), listing.get("created_by_user_id")]
    for cand in candidates:
        if cand and await db.fetch_val(
                conn, "SELECT 1 FROM identity.organization_members WHERE organization_id = :o AND user_id = :u "
                      "AND removed_at IS NULL AND role = ANY(:r)", {"o": acc["organization_id"], "u": cand,
                                                                   "r": list(ORG_ANSWER_ROLES)}):
            u = await _person(conn, cand)
            if u is not None:
                return {**u, "business": acc["display_name"]}
    owner = await db.fetch_val(conn, "SELECT user_id FROM identity.organization_members WHERE organization_id = :o "
                                     "AND removed_at IS NULL ORDER BY array_position(ARRAY['owner','admin','manager'], role) "
                                     "NULLS LAST, joined_at LIMIT 1", {"o": acc["organization_id"]})
    u = await _person(conn, owner) if owner else None
    return None if u is None else {**u, "business": acc["display_name"]}


async def _person(conn: AsyncConnection, user_id: uuid.UUID) -> dict[str, Any] | None:
    return await db.fetch_one(conn, "SELECT u.id AS user_id, u.locale, coalesce(a.display_name, 'VENDII user') AS name "
                                    "FROM identity.users u LEFT JOIN identity.accounts a ON a.user_id = u.id "
                                    "AND a.kind = 'individual' WHERE u.id = :u AND u.deleted_at IS NULL", {"u": user_id})


def _deal_scopes(listing: dict[str, Any], buyer_account_id: uuid.UUID | str) -> list[str]:
    """Whose a listing chat is: the account that wrote (personal or a business), the listing's owner and its broker."""
    accs = [buyer_account_id, listing["account_id"], listing.get("managed_by_account_id")]
    return list(dict.fromkeys(qpip.account_scope(a) for a in accs if a))


def _member(person: dict[str, Any], side: str) -> dict[str, Any]:
    name = person["name"] if not person.get("business") else f"{person['name']} · {person['business']}"
    m = {"external_id": qpip.person_ref(person["user_id"]), "name": name[:120], "side": side}
    if person.get("locale"):
        m["lang"] = person["locale"]
    return m


async def _deal_parts(conn: AsyncConnection, settings: Settings, listing: dict[str, Any], buyer: dict[str, Any],
                      current: uuid.UUID | None) -> tuple[dict[str, Any], list[dict[str, Any]], uuid.UUID]:
    """Context and people of a listing chat. `current` is who answers for the business that handles the listing
    (the broker when there is one, else the seller); the person returned is who answers now."""
    handler = listing["managed_by_account_id"] or listing["account_id"]
    seller = await _answerer(conn, listing["account_id"], listing, current if handler == listing["account_id"] else None)
    if seller is None:
        raise NotFound("listing not found")
    members = [_member(buyer, "buyer"), _member(seller, "seller")]
    answers = seller
    if handler != listing["account_id"]:
        broker = await _answerer(conn, handler, listing, current)
        if broker is not None and broker["user_id"] != seller["user_id"]:
            members.append(_member(broker, "broker"))
            answers = broker
    cover = await db.fetch_val(
        conn, "SELECT v.storage_key FROM listing.listing_media lm JOIN media.variants v ON v.asset_id = lm.asset_id "
              "WHERE lm.listing_id = :l AND lm.is_cover AND v.variant = 'thumb_320' LIMIT 1", {"l": listing["id"]})
    minor = await db.fetch_val(conn, "SELECT minor_units FROM geo.currencies WHERE code = :c",
                               {"c": listing["price_currency"]}) if listing["price_currency"] else None
    context: dict[str, Any] = {
        "type": "listing", "ref": str(listing["id"]), "title": (listing["title"] or "")[:200],
        "url": f"{settings.public_web_url.rstrip('/')}/l/{listing['public_code']}",
        "price": price_label(listing["price_amount"], listing["price_currency"], minor),
    }
    if cover and settings.s3_public_url:
        context["image"] = f"{settings.s3_public_url.rstrip('/')}/{cover}"
    return context, members, answers["user_id"]


async def open_listing_chat(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID,
                            body: str | None = None, client_message_id: str | None = None) -> dict[str, Any]:
    """Opens (or brings back) the buyer's chat about a listing in the hub. Only VENDII opens these."""
    buyer_acc = ctx.actor.require_account()
    uid = ctx.actor.require_user()
    async with db.read_only() as conn:
        if await _row(conn) is None:
            raise NotAvailable("messages are not available right now", code="hub_not_connected")
        listing = await db.fetch_one(
            conn, "SELECT id, account_id, managed_by_account_id, created_by_user_id, agent_user_id, status, contact_options, "
                  "title, public_code, price_amount, price_currency, sector_key FROM listing.listings "
                  "WHERE id = :id AND deleted_at IS NULL",
            {"id": listing_id})
        if listing is None or listing["status"] not in OPEN_STATUSES:
            raise NotFound("listing not found")
        if listing["sector_key"] == JOBS:
            raise ValidationFailed("apply to the job to talk to the company", code="apply_instead")
        if not (listing["contact_options"] or {}).get("chat", True):
            raise Forbidden("the seller does not take messages for this listing", code="chat_disabled")
        if buyer_acc in {listing["account_id"], listing["managed_by_account_id"]}:
            raise ValidationFailed("this is your own listing", code="own_listing")
        sides = [listing["account_id"]] + ([listing["managed_by_account_id"]] if listing["managed_by_account_id"] else [])
        if await db.fetch_val(conn, "SELECT 1 FROM identity.blocks WHERE (blocker_account_id = ANY(:s) AND blocked_account_id = :b) "
                                    "OR (blocker_account_id = :b AND blocked_account_id = ANY(:s))", {"s": sides, "b": buyer_acc}):
            raise Forbidden("you cannot message this seller", code="blocked")
        key = deal_key(listing_id, buyer_acc)
        prev = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deals WHERE deal_key = :k", {"k": key})
        me = await _person(conn, uid)
        assert me is not None
        context, members, answerer = await _deal_parts(conn, settings, listing, {**me, "business": None},
                                                       prev["answered_by"] if prev else None)
    if any(m["external_id"] == qpip.person_ref(uid) and m["side"] != "buyer" for m in members):
        raise ValidationFailed("this is your own listing", code="own_listing")
    message = None
    if body and body.strip():
        message = {"from": qpip.person_ref(uid), "body": body.strip()[:4000]}
        if client_message_id:
            message["client_id"] = client_message_id[:64]
    out = await qpip.hub_deal(settings, key, context=context, members=members, message=message,
                              scopes=_deal_scopes(listing, buyer_acc))
    async with db.transaction(ctx) as conn:
        await db.execute(
            conn,
            "INSERT INTO integrations.qpip_deals (deal_key, listing_id, buyer_account_id, answered_by, conversation_id) "
            "VALUES (:k, :l, :b, :a, :c) ON CONFLICT (deal_key) DO UPDATE SET answered_by = EXCLUDED.answered_by, "
            "conversation_id = EXCLUDED.conversation_id",
            {"k": key, "l": listing_id, "b": buyer_acc, "a": answerer, "c": out["conversation_id"]})
        if out.get("created"):
            await db.execute(conn, "UPDATE listing.stats SET conversations = conversations + 1, updated_at = now() "
                                   "WHERE listing_id = :l", {"l": listing_id})
    return {"provider": "qpip", "space": HUB_SPACE, "conversation_id": out["conversation_id"],
            "created": bool(out.get("created")), "locked": bool(out.get("locked"))}


async def start_listing_chat(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, body: str | None,
                             client_message_id: str | None) -> dict[str, Any]:
    """The "Message the seller" button: the hub when it is the chosen messenger, else VENDII's own messenger."""
    from vendii.modules.messaging import service as messenger

    async with db.read_only() as conn:
        job = await db.fetch_val(conn, "SELECT sector_key = 'jobs' FROM listing.listings WHERE id = :l", {"l": listing_id})
        use_hub = (not job and await provider(conn) == "qpip" and await _row(conn) is not None and settings.qpip_enabled)
    if use_hub:
        return await open_listing_chat(settings, ctx, listing_id, body, client_message_id)
    if not body or not body.strip() or not client_message_id:
        raise ValidationFailed("write a message first", code="empty_message")
    out = await messenger.start_listing_conversation(
        ctx, messenger.StartIn(listing_id=listing_id, body=body, client_message_id=client_message_id))
    return {"provider": "vendii", "conversation_id": out["conversation_id"], "message": out["message"]}


async def reassign(settings: Settings, ctx: RequestContext, key: str, user_id: uuid.UUID) -> dict[str, Any]:
    """A business moves a buyer's chat to another of its people (or VENDII staff do it for them)."""
    uid = ctx.actor.require_user()
    async with db.read_only() as conn:
        deal = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deals WHERE deal_key = :k", {"k": key})
        if deal is None:
            raise NotFound("chat not found")
        listing = await db.fetch_one(
            conn, "SELECT id, account_id, managed_by_account_id, created_by_user_id, agent_user_id, status, title, public_code, "
                  "price_amount, price_currency FROM listing.listings WHERE id = :l", {"l": deal["listing_id"]})
        assert listing is not None
        # The business that answers: the one managing the listing, else its owner.
        biz_id = listing["managed_by_account_id"] or listing["account_id"]
        biz = await db.fetch_one(conn, "SELECT id, kind, organization_id FROM identity.accounts WHERE id = :a", {"a": biz_id})
        if biz is None or biz["kind"] != "organization":
            raise ValidationFailed("only a business can hand a chat to another person", code="not_a_business")
        mine = await db.fetch_val(conn, "SELECT role FROM identity.organization_members WHERE organization_id = :o "
                                        "AND user_id = :u AND removed_at IS NULL", {"o": biz["organization_id"], "u": uid})
        if mine not in {"owner", "admin", "manager"} and not ctx.actor.has_staff("messaging.write"):
            raise Forbidden("only the business's owner, admins or managers can do this")
        if not await db.fetch_val(conn, "SELECT 1 FROM identity.organization_members WHERE organization_id = :o AND user_id = :u "
                                        "AND removed_at IS NULL AND role = ANY(:r)",
                                  {"o": biz["organization_id"], "u": user_id, "r": list(ORG_ANSWER_ROLES)}):
            raise ValidationFailed("that person is not on the business's sales team", code="not_a_member")
        buyer = await db.fetch_one(conn, "SELECT a.user_id FROM identity.accounts a WHERE a.id = :a", {"a": deal["buyer_account_id"]})
        buyer_person = await _person(conn, buyer["user_id"]) if buyer and buyer["user_id"] else None
        if buyer_person is None:
            raise NotFound("chat not found")
        context, members, _ = await _deal_parts(conn, settings, listing, {**buyer_person, "business": None}, user_id)
    out = await qpip.hub_deal(settings, key, context=context, members=members,
                              scopes=_deal_scopes(listing, deal["buyer_account_id"]))
    async with db.transaction(ctx) as conn:
        await db.execute(conn, "UPDATE integrations.qpip_deals SET answered_by = :u WHERE deal_key = :k", {"u": user_id, "k": key})
        await audit(conn, ctx, action="messaging.chat_reassigned", target_type="listing", target_id=listing["id"],
                    after={"deal_key": key, "user_id": str(user_id)})
    return {"conversation_id": out["conversation_id"], "answered_by": user_id}


async def business_chats(ctx: RequestContext, account_id: uuid.UUID) -> list[dict[str, Any]]:
    """A business's buyer chats in the hub, with who answers each, for its owner, admins and managers."""
    uid = ctx.actor.require_user()
    async with db.read_only() as conn:
        org = await db.fetch_val(conn, "SELECT a.organization_id FROM identity.accounts a JOIN identity.organization_members m "
                                       "ON m.organization_id = a.organization_id AND m.user_id = :u AND m.removed_at IS NULL "
                                       "AND m.role IN ('owner','admin','manager') WHERE a.id = :a AND a.kind = 'organization'",
                                 {"a": account_id, "u": uid})
        if org is None:
            raise Forbidden("only the business's owner, admins or managers can see this")
        return await db.fetch_all(
            conn, "SELECT d.deal_key, d.listing_id, l.title, l.public_code, d.closed_reason, d.closed_at, d.created_at, "
                  "d.answered_by, aa.display_name AS answered_by_name, ba.display_name AS buyer_name "
                  "FROM integrations.qpip_deals d JOIN listing.listings l ON l.id = d.listing_id "
                  "JOIN identity.accounts ba ON ba.id = d.buyer_account_id "
                  "LEFT JOIN identity.accounts aa ON aa.user_id = d.answered_by AND aa.kind = 'individual' "
                  "WHERE l.account_id = :a OR l.managed_by_account_id = :a ORDER BY d.created_at DESC LIMIT 200",
            {"a": account_id})


# --- keeping chats in step with listings (worker) -----------------------------------------------------------

async def tick(conn: AsyncConnection) -> int:
    """Close the hub chats of listings that ended; reopen those whose listing came back. Returns how many changed."""
    from vendii.config import get_settings

    settings = get_settings()
    if not settings.qpip_enabled or await _row(conn) is None:
        return 0
    ended = await db.fetch_all(
        conn, f"SELECT DISTINCT l.id, l.status, (l.deleted_at IS NOT NULL) AS deleted FROM integrations.qpip_deals d "
              f"JOIN listing.listings l ON l.id = d.listing_id WHERE d.closed_at IS NULL AND {CLOSED_SQL} LIMIT :n",
        {"n": BATCH})
    back = await db.fetch_all(
        conn, f"SELECT DISTINCT l.id FROM integrations.qpip_deals d JOIN listing.listings l ON l.id = d.listing_id "
              f"WHERE d.closed_at IS NOT NULL AND NOT {CLOSED_SQL} AND l.status IN ('active','reserved','under_offer') LIMIT :n",
        {"n": BATCH})
    changed = 0
    for r in ended:
        reason = "removed" if r["deleted"] else CLOSE_REASON.get(r["status"], "ended")
        try:
            await qpip.hub_context(settings, str(r["id"]), close=True, reason=reason)
        except Exception as exc:  # try again on the next round
            log.info(f"hub_close_failed listing_id={r['id']} reason={getattr(exc, 'code', type(exc).__name__)}")
            continue
        await db.execute(conn, "UPDATE integrations.qpip_deals SET closed_at = now(), closed_reason = :r "
                               "WHERE listing_id = :l AND closed_at IS NULL", {"r": reason, "l": r["id"]})
        changed += 1
    for r in back:
        try:
            await qpip.hub_context(settings, str(r["id"]), close=False)
        except Exception as exc:
            log.info(f"hub_reopen_failed listing_id={r['id']} reason={getattr(exc, 'code', type(exc).__name__)}")
            continue
        await db.execute(conn, "UPDATE integrations.qpip_deals SET closed_at = NULL, closed_reason = NULL "
                               "WHERE listing_id = :l AND closed_at IS NOT NULL", {"l": r["id"]})
        changed += 1
    return changed


# --- inbound webhook (the hub's notifications) --------------------------------------------------------------

async def handle_webhook(conn: AsyncConnection, settings: Settings, hub: dict[str, Any], event: dict[str, Any]) -> str:
    """A person got a message in the hub while not looking: VENDII's bell, and an email when they are offline."""
    from vendii.modules.notify.service import email_account, notify

    if event.get("type") == "deal.message":
        from vendii.modules.integrations import deal_agent

        return await deal_agent.on_webhook(conn, event.get("data") or {})
    if event.get("type") != "notification":
        return "ignored"
    data = event.get("data") or {}
    uid = qpip.user_from_ref((data.get("recipient") or {}).get("external_id"))
    if uid is None:
        return "not_a_vendii_person"
    person = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE user_id = :u AND kind = 'individual' "
                                      "AND status = 'active'", {"u": uid})
    if person is None:
        return "not_a_member"
    conv = data.get("conversation") or {}
    # A listing chat belongs to an account: the buyer's (a person or the company they wrote for) and the seller's.
    # The bell is per account, so it rings on the one this person reads that chat as.
    target = person
    if isinstance(conv.get("id"), str):
        deal = await db.fetch_one(
            conn, "SELECT d.buyer_account_id, l.account_id, l.managed_by_account_id FROM integrations.qpip_deals d "
                  "JOIN listing.listings l ON l.id = d.listing_id WHERE d.conversation_id = :c", {"c": conv["id"]})
        if deal is not None:
            sides = [a for a in (deal["account_id"], deal["managed_by_account_id"], deal["buyer_account_id"]) if a]
            target = await db.fetch_val(
                conn, "SELECT a.id FROM identity.accounts a WHERE a.id = ANY(:s) AND a.status = 'active' AND (a.user_id = :u "
                      "OR EXISTS (SELECT 1 FROM identity.organization_members m WHERE m.organization_id = a.organization_id "
                      "AND m.user_id = :u AND m.removed_at IS NULL)) ORDER BY array_position(CAST(:s AS uuid[]), a.id) LIMIT 1",
                {"s": sides, "u": uid}) or person
    ctx_title = ((data.get("context") or {}) if isinstance(data.get("context"), dict) else {}).get("title")
    sender = str((data.get("sender") or {}).get("name") or "")[:80]
    link = "/messages" + (f"?c={conv['id']}" if isinstance(conv.get("id"), str) and conv["id"].isascii() else "")
    # Every new message rings; only a burst within half a minute shares one notification.
    nid = await notify(conn, account_id=target, kind="new_message", title_key="notify.new_message", link=link,
                       dedupe_window_s=30)
    if nid and not data.get("online"):
        try:
            await email_account(conn, settings, person, "new_message",
                                {"title": str(ctx_title or conv.get("title") or "VENDII")[:120], "sender": sender}, link_path=link)
        except Exception as exc:  # the bell already has it
            log.info(f"hub_message_email_skipped reason={type(exc).__name__}")
    return "notified" if nid else "deduped"


async def hub_for_tenant(conn: AsyncConnection, tenant_id: str) -> dict[str, Any] | None:
    return await db.fetch_one(conn, "SELECT * FROM integrations.qpip_hub WHERE tenant_id = :t", {"t": tenant_id})


def webhook_secret(settings: Settings, hub: dict[str, Any]) -> str | None:
    return _open(settings, hub["webhook_secret_enc"], "qpip-webhook:hub") if hub["webhook_secret_enc"] is not None else None


# --- owner dashboard reads ----------------------------------------------------------------------------------

async def overview(settings: Settings) -> dict[str, Any]:
    async with db.read_only() as conn:
        if await _row(conn) is None:
            raise NotFound("the messaging hub is not connected", code="hub_not_connected")
        staff = await _staff_people(conn)
    data = await qpip.hub_overview(settings)
    data["vendii_staff"] = [{"user_id": s["user_id"], "name": s["display_name"] or s["email"], "role": s["role"]} for s in staff]
    return data


async def reported(settings: Settings) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        if await _row(conn) is None:
            raise NotFound("the messaging hub is not connected", code="hub_not_connected")
    return await qpip.hub_reported(settings)


async def save_settings(ctx: RequestContext, *, provider_value: str | None, dock_value: bool | None,
                        skin_value: str | None = None) -> None:
    async with db.transaction(ctx) as conn:
        if skin_value is not None:
            if skin_value not in SKINS:
                raise ValidationFailed("the bar's look must be one of " + ", ".join(SKINS), code="bad_skin")
            await db.execute(conn, "INSERT INTO admin.settings (key, value, description, updated_by, updated_at) "
                                   "VALUES ('messaging.dock_skin', CAST(:v AS jsonb), 'Default look of the messages bar', :u, now()) "
                                   "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, "
                                   "updated_at = now()", {"v": db.jsonb(skin_value), "u": ctx.actor.user_id})
        if provider_value is not None:
            if provider_value not in {"vendii", "qpip"}:
                raise ValidationFailed("provider must be vendii or qpip", code="bad_provider")
            if provider_value == "qpip" and await _row(conn) is None:
                raise ValidationFailed("connect the messaging hub first", code="hub_not_connected")
            await db.execute(conn, "UPDATE admin.settings SET value = CAST(:v AS jsonb), updated_by = :u, updated_at = now() "
                                   "WHERE key = 'messaging.provider'", {"v": db.jsonb(provider_value), "u": ctx.actor.user_id})
        if dock_value is not None:
            if dock_value and await _row(conn) is None:
                raise ValidationFailed("connect the messaging hub first", code="hub_not_connected")
            await db.execute(conn, "UPDATE admin.settings SET value = CAST(:v AS jsonb), updated_by = :u, updated_at = now() "
                                   "WHERE key = 'messaging.dock'", {"v": db.jsonb(dock_value), "u": ctx.actor.user_id})
        await audit(conn, ctx, action="messaging.settings_saved", target_type="setting", target_id=None,
                    after={"provider": provider_value, "dock": dock_value, "dock_skin": skin_value})
