"""Business rules that run around generic admin writes, and row actions (approve, suspend, …).

before(...) may change `data`, return system-managed column values, or raise.
after(...) runs in the same transaction, after the row is written.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, InvalidTransition, NotFound, ValidationFailed
from vendii.core.outbox import emit

Row = dict[str, Any]
Before = Callable[[AsyncConnection, RequestContext, str, Row, Row | None], Awaitable[Row]]
After = Callable[[AsyncConnection, RequestContext, str, Row | None, Row | None], Awaitable[None]]

BEFORE: dict[str, Before] = {}
AFTER: dict[str, After] = {}


def before(key: str) -> Callable[[Before], Before]:
    def deco(fn: Before) -> Before:
        BEFORE[key] = fn
        return fn
    return deco


def after(key: str) -> Callable[[After], After]:
    def deco(fn: After) -> After:
        AFTER[key] = fn
        return fn
    return deco


# --- tree paths (categories, locations) -----------------------------------------------------------------

async def _tree_path(conn: AsyncConnection, table: str, parent_id: Any, slug: str, root_prefix: str | None,
                     self_id: Any = None) -> tuple[str, int]:
    if not slug.replace("_", "").isalnum() or not slug.islower():
        raise ValidationFailed("slug: lowercase letters, digits and _ only",
                               details={"fields": [{"field": "slug", "code": "bad_format", "message": "a-z, 0-9, _"}]})
    if parent_id is None:
        path = f"{root_prefix}.{slug}" if root_prefix else slug
    else:
        parent = await db.fetch_one(conn, f"SELECT path::text AS path FROM {table} WHERE id = :id", {"id": parent_id})
        if parent is None:
            raise ValidationFailed("parent not found", code="bad_parent")
        if self_id is not None:
            own = await db.fetch_val(conn, f"SELECT path::text FROM {table} WHERE id = :id", {"id": self_id})
            if own and (parent["path"] == own or parent["path"].startswith(own + ".")):
                raise ValidationFailed("a section cannot be moved under itself", code="cycle")
        path = f"{parent['path']}.{slug}"
    return path, path.count(".") + 1


async def _cascade_paths(conn: AsyncConnection, table: str, old: str, new: str, with_depth: bool) -> None:
    if old == new:
        return
    depth = ", depth = nlevel(CAST(:new AS ltree) || subpath(path, nlevel(CAST(:old AS ltree))))" if with_depth else ""
    await db.execute(conn, f"UPDATE {table} SET path = CAST(:new AS ltree) || subpath(path, nlevel(CAST(:old AS ltree))){depth} "
                           f"WHERE path <@ CAST(:old AS ltree) AND path <> CAST(:old AS ltree)", {"old": old, "new": new})


@before("categories")
async def _cat_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    if op == "delete":
        return {}
    merged = {**(prev or {}), **data}
    if op == "update" and not ({"slug", "parent_id"} & data.keys()):
        return {}
    parent_sector = None
    if merged.get("parent_id"):
        parent_sector = await db.fetch_val(conn, "SELECT sector_key FROM catalog.categories WHERE id = :id",
                                           {"id": merged["parent_id"]})
        if parent_sector and parent_sector != merged["sector_key"]:
            raise ValidationFailed("parent belongs to another sector", code="bad_parent")
    if merged.get("parent_id") is None and merged["slug"] != merged["sector_key"]:
        # The tree root of a sector is the sector itself; everything else hangs under a parent.
        raise ValidationFailed("a top-level category must use the sector key as its slug — or choose a parent",
                               code="bad_parent")
    path, depth = await _tree_path(conn, "catalog.categories", merged.get("parent_id"), merged["slug"], None,
                                   prev["id"] if prev else None)
    if depth > 4:
        raise ValidationFailed("categories can be at most 4 levels deep", code="too_deep")
    return {"path": path, "depth": depth}


@after("categories")
async def _cat_after(conn: AsyncConnection, ctx: RequestContext, op: str, prev: Row | None, row: Row | None) -> None:
    if op == "update" and prev and row and prev["path"] != row["path"]:
        await _cascade_paths(conn, "catalog.categories", prev["path"], row["path"], with_depth=True)
    if op == "create" and row and row.get("parent_id"):
        # A category that gets children stops being a leaf (listings live only in leaves).
        await db.execute(conn, "UPDATE catalog.categories SET is_leaf = false WHERE id = :id AND is_leaf "
                               "AND NOT EXISTS (SELECT 1 FROM listing.listings WHERE category_id = :id)",
                         {"id": row["parent_id"]})


@before("locations")
async def _loc_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    if op == "delete" or (op == "update" and not ({"slug", "parent_id"} & data.keys())):
        return {}
    merged = {**(prev or {}), **data}
    path, _ = await _tree_path(conn, "geo.locations", merged.get("parent_id"), merged["slug"],
                               merged["country_code"].lower(), prev["id"] if prev else None)
    return {"path": path}


@after("locations")
async def _loc_after(conn: AsyncConnection, ctx: RequestContext, op: str, prev: Row | None, row: Row | None) -> None:
    if op == "update" and prev and row and prev["path"] != row["path"]:
        await _cascade_paths(conn, "geo.locations", prev["path"], row["path"], with_depth=False)


# --- catalog content validation ---------------------------------------------------------------------------

VALIDATION_KEYS = {"min", "max", "pattern", "maxLength", "minLength", "enum", "maxItems", "multipleOf"}


@before("attribute_definitions")
async def _attr_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    for key in ("validation",):
        v = data.get(key)
        if v is not None and (not isinstance(v, dict) or set(v) - VALIDATION_KEYS):
            raise ValidationFailed(f"validation may only use: {', '.join(sorted(VALIDATION_KEYS))}", code="bad_validation")
    merged = {**(prev or {}), **data}
    if merged.get("data_type") == "measure" and not (merged.get("unit_kind") and merged.get("canonical_unit")):
        raise ValidationFailed("a measure needs a unit kind and a canonical unit", code="unit_required")
    return {}


@before("category_attributes")
async def _ca_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    v = data.get("validation_override")
    if v is not None and (not isinstance(v, dict) or set(v) - (VALIDATION_KEYS | {"default"})):
        raise ValidationFailed("unsupported keys in validation override", code="bad_validation")
    return {}


@before("workflow_definitions")
async def _wf_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    from vendii.modules.deal.workflow import Workflow, WorkflowDefinitionError

    if "definition" in data:
        merged = {**(prev or {}), **data}
        try:
            Workflow.from_definition(merged["key"], merged["version"], data["definition"])
        except (WorkflowDefinitionError, KeyError, TypeError) as exc:
            raise ValidationFailed(f"workflow is not valid: {exc}", code="bad_workflow") from exc
    if op == "update" and data.get("is_active") and prev:
        await db.execute(conn, "UPDATE catalog.workflow_definitions SET is_active = false WHERE key = :k AND id <> :id",
                         {"k": prev["key"], "id": prev["id"]})
    if op == "delete" and prev and await db.fetch_val(
            conn, "SELECT 1 FROM deal.deals WHERE workflow_key = :k AND workflow_version = :v LIMIT 1",
            {"k": prev["key"], "v": prev["version"]}):
        raise Conflict("deals use this workflow version; deactivate it instead", code="in_use")
    return {}


# --- people ---------------------------------------------------------------------------------------

async def _revoke_sessions(conn: AsyncConnection, user_id: Any) -> int:
    """Ends every session at once: refresh tokens, live access tokens, and open sockets."""
    from vendii.config import get_settings
    from vendii.core.revocation import revoke_user

    n = await db.execute(conn, "UPDATE identity.refresh_tokens SET revoked_at = now() WHERE user_id = :u "
                               "AND revoked_at IS NULL", {"u": user_id})
    accounts = [str(r["id"]) for r in await db.fetch_all(conn, "SELECT id FROM identity.accounts WHERE user_id = :u",
                                                         {"u": user_id})]
    await revoke_user(user_id, accounts, get_settings().access_token_ttl_s)
    return n


@after("users")
async def _users_after(conn: AsyncConnection, ctx: RequestContext, op: str, prev: Row | None, row: Row | None) -> None:
    if op == "delete" and prev:  # soft delete from the dashboard: same lock-out as a suspension
        row = {**prev, "status": "deleted"}
        prev = {**prev, "status": "active"}
    if op == "create" and row:
        await _create_account_for(conn, ctx, row)
    if row and row.get("status") in {"suspended", "deleted"} and (not prev or prev.get("status") != row["status"]):
        await _revoke_sessions(conn, row["id"])
        await db.execute(conn, "UPDATE identity.accounts SET status = 'suspended' WHERE user_id = :u", {"u": row["id"]})
        await emit(conn, ctx, event_type="identity.user_suspended", aggregate_type="user", aggregate_id=row["id"])


async def _create_account_for(conn: AsyncConnection, ctx: RequestContext, row: Row) -> None:
    """A user added from the dashboard gets their personal account at once; they sign in with a code sent to
    their email or phone, or with Google / Apple / Microsoft (no password is ever set by staff)."""
    name = (str(row.get("email") or "").split("@")[0] or str(row.get("phone_e164") or "") or "VENDII user")[:80]
    await db.execute(conn, "INSERT INTO identity.accounts (kind, user_id, display_name, country_code) "
                           "VALUES ('individual', :u, :n, :c) ON CONFLICT DO NOTHING",
                     {"u": row["id"], "n": name, "c": row.get("country_code") or "AL"})
    await emit(conn, ctx, event_type="identity.user_created_by_staff", aggregate_type="user", aggregate_id=row["id"],
               payload={"by": str(ctx.actor.user_id)})


async def _guard_staff_target(conn: AsyncConnection, ctx: RequestContext, user_id: Any) -> None:
    """Only an owner changes how another staff member signs in (email, phone, status, authenticator, sessions).
    Otherwise an administrator could point the owner's email at their own inbox, reset the owner's authenticator
    and sign in as the owner."""
    if str(user_id) == str(ctx.actor.user_id) or ctx.actor.has_staff("*"):
        return
    if await db.fetch_val(conn, "SELECT 1 FROM admin.staff_members WHERE user_id = :u LIMIT 1", {"u": user_id}):
        raise Forbidden("only an owner can change another team member's account", code="owner_only")


@before("users")
async def _users_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    if prev is not None:
        await _guard_staff_target(conn, ctx, prev["id"])
    if op == "create":
        if not data.get("email") and not data.get("phone_e164"):
            raise ValidationFailed("give an email or a phone number", code="contact_required")
        return {"status": data.get("status") or "active"}
    if prev and prev["id"] == ctx.actor.user_id and (op == "delete" or data.get("status") in {"suspended", "deleted"}):
        raise Forbidden("you cannot suspend or delete your own account", code="self_lockout")
    return {}


@after("organizations")
async def _org_after(conn: AsyncConnection, ctx: RequestContext, op: str, prev: Row | None, row: Row | None) -> None:
    if op == "create" and row:
        await db.execute(conn, "INSERT INTO identity.accounts (kind, organization_id, display_name, country_code) "
                               "VALUES ('organization', :o, coalesce(:t, :l), :c)",
                         {"o": row["id"], "t": row.get("trade_name"), "l": row["legal_name"], "c": row["country_code"]})


@after("accounts")
async def _accounts_after(conn: AsyncConnection, ctx: RequestContext, op: str, prev: Row | None, row: Row | None) -> None:
    """A suspended or reactivated account: its team workspace follows (worker → Q-pip)."""
    if row and prev and row.get("status") != prev.get("status"):
        await emit(conn, ctx, event_type="account.status_changed", aggregate_type="account", aggregate_id=row["id"],
                   payload={"status": row.get("status")})


@after("organization_members")
async def _members_after(conn: AsyncConnection, ctx: RequestContext, op: str, prev: Row | None, row: Row | None) -> None:
    """Someone removed from a business is signed out of its team workspace at once; restored, let back in."""
    before_in = bool(prev) and not (prev or {}).get("removed_at")
    now_in = bool(row) and op != "delete" and not (row or {}).get("removed_at")
    if before_in == now_in:
        return
    ref_row = row or prev
    assert ref_row is not None
    acc = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE organization_id = :o",
                             {"o": ref_row["organization_id"]})
    if acc:
        await emit(conn, ctx, event_type="organization.member_restored" if now_in else "organization.member_removed",
                   aggregate_type="account", aggregate_id=acc, payload={"user_id": str(ref_row["user_id"])})


@before("verifications")
async def _ver_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    if data.get("status") in {"verified", "rejected"}:
        return {"reviewed_by": ctx.actor.user_id, "decided_at": "now"}
    return {}


async def _owners_left(conn: AsyncConnection, excluding: tuple[Any, str] | None) -> int:
    return int(await db.fetch_val(
        conn, "SELECT count(*) FROM admin.staff_members m JOIN admin.staff_roles r ON r.key = m.role_key "
              "WHERE '*' = ANY(r.permissions) AND NOT (m.user_id = CAST(:u AS uuid) AND m.role_key = :r)",
        {"u": str(excluding[0]) if excluding else "00000000-0000-0000-0000-000000000000",
         "r": excluding[1] if excluding else ""}))


@before("staff_members")
async def _staff_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    # A country-limited staff member cannot hand out staff access or widen anyone's scope (their own included),
    # and only an owner edits their own membership: that is how a limit would be lifted from the inside.
    if ctx.actor.staff_countries is not None:
        raise Forbidden("only staff without a country limit can manage the team", code="out_of_scope")
    if prev is not None and str(prev["user_id"]) == str(ctx.actor.user_id) and op != "delete" \
            and not ctx.actor.has_staff("*"):
        raise Forbidden("ask another admin to change your own access", code="own_access")
    if op == "delete" and prev and await _owners_left(conn, (prev["user_id"], prev["role_key"])) == 0:
        raise Conflict("this is the last owner — add another owner first", code="last_owner")
    if op == "create":
        role = await db.fetch_one(conn, "SELECT permissions FROM admin.staff_roles WHERE key = :k", {"k": data["role_key"]})
        if role and "*" in role["permissions"] and not ctx.actor.has_staff("*"):
            raise Forbidden("only an owner can make someone an owner", code="owner_only")
        return {"granted_by": ctx.actor.user_id}
    return {}


@before("staff_roles")
async def _roles_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    if ctx.actor.staff_countries is not None:
        raise Forbidden("only staff without a country limit can manage the team", code="out_of_scope")
    if prev is not None and not ctx.actor.has_staff("*") and await db.fetch_val(
            conn, "SELECT 1 FROM admin.staff_members WHERE user_id = :u AND role_key = :r",
            {"u": ctx.actor.user_id, "r": prev["key"]}):
        raise Forbidden("ask an owner to change a role you hold", code="own_access")
    if prev and prev["key"] == "owner" and (op == "delete" or ("permissions" in data and "*" not in data["permissions"])):
        raise Conflict("the owner role always keeps full access", code="owner_role_protected")
    if "*" in (data.get("permissions") or []) and not ctx.actor.has_staff("*"):
        raise Forbidden("only an owner can grant full access", code="owner_only")
    return {}


# --- website / settings ------------------------------------------------------------------------------

@before("settings")
async def _settings_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    return {"updated_by": ctx.actor.user_id, "updated_at": "now"} if op != "delete" else {}


@before("feature_flags")
async def _flags_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    rules = data.get("rules")
    if rules is not None and (not isinstance(rules, dict) or set(rules) - {"countries", "account_ids", "percent"}):
        raise ValidationFailed("rules may use countries, account_ids, percent", code="bad_rules")
    return {"updated_at": "now"} if op != "delete" else {}


@before("homepage_sections")
async def _home_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    cfg = data.get("config")
    if cfg is not None and not isinstance(cfg, dict):
        raise ValidationFailed("config must be an object", code="bad_config")
    return {"updated_at": "now"} if op != "delete" else {}


@before("ui_strings")
async def _strings_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    return {"updated_by": ctx.actor.user_id} if op != "delete" else {}


@before("mediation_fees")
async def _mediation_fee_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row,
                                prev: Row | None) -> Row:
    """A fee rule is a fixed amount or a percentage: keep only the fields of its type, and ask for the one it needs."""
    if op == "delete":
        return {}
    row = {**(prev or {}), **data}
    kind = row.get("fee_kind") or "fixed"
    if kind == "fixed":
        if row.get("fee_amount") is None:
            raise ValidationFailed("enter the fixed fee", details={"fields": [
                {"field": "fee_amount", "code": "required", "message": "required for a fixed fee"}]})
        for name in ("fee_percent", "min_fee", "max_fee"):
            if row.get(name) is not None:
                data[name] = None
        return {}
    percent = row.get("fee_percent")
    if percent is None or percent <= 0:
        raise ValidationFailed("enter the percentage", details={"fields": [
            {"field": "fee_percent", "code": "required", "message": "required for a percentage fee"}]})
    low, high = row.get("min_fee"), row.get("max_fee")
    if low is not None and high is not None and high < low:
        raise ValidationFailed("the highest fee is below the lowest", details={"fields": [
            {"field": "max_fee", "code": "too_small", "message": "at least the lowest fee"}]})
    if high is not None and high <= 0:
        raise ValidationFailed("leave the highest fee empty for no cap", details={"fields": [
            {"field": "max_fee", "code": "too_small", "message": "above zero, or empty for no cap"}]})
    if row.get("fee_amount") is not None:
        data["fee_amount"] = None
    return {}


@before("moderation_cases")
async def _case_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    return {"resolved_at": "now"} if data.get("status") == "resolved" else {}


@before("disputes")
async def _dispute_before(conn: AsyncConnection, ctx: RequestContext, op: str, data: Row, prev: Row | None) -> Row:
    return {"resolved_at": "now"} if data.get("status") in {"resolved", "rejected"} else {}


@after("listings")
async def _listing_after(conn: AsyncConnection, ctx: RequestContext, op: str, prev: Row | None, row: Row | None) -> None:
    target = row or prev
    if target:
        await emit(conn, ctx, event_type="listing.updated" if op != "delete" else "listing.archived",
                   aggregate_type="listing", aggregate_id=target["id"], payload={"by": "staff"})


# --- row actions ------------------------------------------------------------------------------------

ActionFn = Callable[[AsyncConnection, RequestContext, Row, str | None], Awaitable[str]]
ACTIONS: dict[tuple[str, str], ActionFn] = {}


def action(resource: str, key: str) -> Callable[[ActionFn], ActionFn]:
    def deco(fn: ActionFn) -> ActionFn:
        ACTIONS[(resource, key)] = fn
        return fn
    return deco


async def _listing_status(conn: AsyncConnection, ctx: RequestContext, row: Row, allowed_from: set[str], to: str,
                          reason: str | None, event: str, notify_key: str | None) -> str:
    if row["status"] not in allowed_from:
        raise InvalidTransition(f"a {row['status']} listing cannot be {event}", details={"status": row["status"]})
    if to == "active" and row.get("location_id") is None:
        raise InvalidTransition("the listing has no location yet", code="incomplete")
    await db.execute(
        conn, "UPDATE listing.listings SET status = :s, status_reason = :r, "
              "published_at = CASE WHEN :s = 'active' THEN coalesce(published_at, now()) ELSE published_at END, "
              "expires_at = CASE WHEN :s = 'active' AND (expires_at IS NULL OR expires_at < now()) "
              "  THEN now() + make_interval(days => :days) ELSE expires_at END, "
              "expiry_reminded_at = CASE WHEN :s = 'active' THEN NULL ELSE expiry_reminded_at END WHERE id = :id",
        {"s": to, "r": reason, "id": row["id"], "days": await _lifetime(conn, row["id"])})
    await emit(conn, ctx, event_type=f"listing.{'published' if to == 'active' else to}", aggregate_type="listing",
               aggregate_id=row["id"], payload={"by": "staff", "reason": reason})
    from vendii.modules.listing.service import show_in_search

    await show_in_search(conn, row["id"])
    if notify_key:
        from vendii.modules.notify.service import notify

        # A promotion picked while the listing waited is still saved: the approval opens it, ready to buy.
        link = f"/l/{row['public_code']}" if to == "active" else f"/account/listings?open={row['id']}"
        if to == "active" and notify_key == "listing_approved" and await db.fetch_val(
                conn, "SELECT promotion_pick IS NOT NULL FROM listing.listings WHERE id = :id", {"id": row["id"]}):
            notify_key, link = "listing_approved_promo", f"/account/listings/{row['id']}/promote"
        await notify(conn, account_id=row["account_id"], kind=notify_key, title_key=f"notify.{notify_key}",
                     params={"title": row["title"], "reason": reason},
                     # A listing that is no longer public opens where its owner can fix it, not on a missing page.
                     link=link)
    return to


@action("listings", "approve")
async def _approve(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    return await _listing_status(conn, ctx, row, {"pending_review"}, "active", None, "approved", "listing_approved")


@action("listings", "reject")
async def _reject(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    return await _listing_status(conn, ctx, row, {"pending_review", "draft"}, "rejected", reason, "rejected", "listing_rejected")


@action("listings", "takedown")
async def _takedown(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    return await _listing_status(conn, ctx, row, {"active", "paused", "reserved", "under_offer", "expired"}, "rejected",
                                 reason, "taken down", "listing_taken_down")


@action("listings", "restore")
async def _restore(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    target = "active" if row.get("published_at") else "pending_review"
    await db.execute(conn, "UPDATE listing.listings SET deleted_at = NULL WHERE id = :id", {"id": row["id"]})
    return await _listing_status(conn, ctx, row, {"rejected", "archived"}, target, reason, "restored", None)


@action("listings", "reindex")
async def _reindex(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    from vendii.modules.search.indexer import reindex

    return "indexed" if await reindex(conn, row["id"]) else "not_public"


@action("projects", "hide")
async def _project_hide(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    if row["status"] == "hidden":
        raise InvalidTransition("this project is already hidden")
    await db.execute(conn, "UPDATE listing.projects SET status = 'hidden', hidden_reason = :r WHERE id = :id",
                     {"r": (reason or "")[:300] or None, "id": row["id"]})
    from vendii.modules.listing.projects import reindex_units
    from vendii.modules.notify.service import notify

    await reindex_units(conn, row["id"])
    await notify(conn, account_id=row["account_id"], kind="project_hidden", title_key="notify.project_hidden",
                 params={"name": row["name"], "reason": reason}, link=f"/account/business/projects?open={row['id']}")
    return "hidden"


@action("projects", "restore")
async def _project_restore(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    if row["status"] != "hidden":
        raise InvalidTransition("only a hidden project can be restored")
    to = "published" if row.get("published_at") else "draft"
    await db.execute(conn, "UPDATE listing.projects SET status = :s, hidden_reason = NULL WHERE id = :id",
                     {"s": to, "id": row["id"]})
    from vendii.modules.listing.projects import reindex_units

    await reindex_units(conn, row["id"])
    return to


@action("users", "suspend")
async def _suspend(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await _guard_staff_target(conn, ctx, row["id"])
    if row["id"] == ctx.actor.user_id:
        raise Forbidden("you cannot suspend yourself", code="self_lockout")
    await db.execute(conn, "UPDATE identity.users SET status = 'suspended' WHERE id = :id", {"id": row["id"]})
    await _users_after(conn, ctx, "update", row, {**row, "status": "suspended"})
    return "suspended"


@action("users", "restore")
async def _unsuspend(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await _guard_staff_target(conn, ctx, row["id"])
    await db.execute(conn, "UPDATE identity.users SET status = 'active', deleted_at = NULL WHERE id = :id", {"id": row["id"]})
    await db.execute(conn, "UPDATE identity.accounts SET status = 'active' WHERE user_id = :u AND status = 'suspended'",
                     {"u": row["id"]})
    return "active"


@action("users", "revoke_sessions")
async def _revoke(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await _guard_staff_target(conn, ctx, row["id"])
    return f"revoked {await _revoke_sessions(conn, row['id'])} sessions"


@action("users", "reset_mfa")
async def _reset_mfa(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await _guard_staff_target(conn, ctx, row["id"])
    if row["id"] == ctx.actor.user_id:
        raise Forbidden("ask another owner to reset your authenticator", code="self_lockout")
    await db.execute(conn, "DELETE FROM identity.mfa_factors WHERE user_id = :u", {"u": row["id"]})
    await db.execute(conn, "UPDATE identity.users SET mfa_enabled = false WHERE id = :u", {"u": row["id"]})
    await _revoke_sessions(conn, row["id"])
    return "authenticator removed; they set a new one at next sign-in"


@action("categories", "publish")
async def _publish(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    from vendii.modules.catalog.service import publish

    return f"v{await publish(conn, ctx, row['id'])}"


@action("outbox_events", "retry")
async def _retry(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE core.outbox_events SET published_at = NULL, attempts = 0, last_error = NULL "
                           "WHERE id = :id", {"id": row["id"]})
    return "queued"


@action("reports", "dismiss")
async def _dismiss_report(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE trust.reports SET status = 'dismissed' WHERE id = :id", {"id": row["id"]})
    return "dismissed"


@action("reports", "open_case")
async def _open_case(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    if row.get("case_id"):
        return "case already open"
    case_id = await db.fetch_val(
        conn, "INSERT INTO trust.moderation_cases (queue, subject_type, subject_id, priority, assigned_to) "
              "VALUES ('reports', :t, :s, 2, :u) RETURNING id",
        {"t": row["subject_type"], "s": row["subject_id"], "u": ctx.actor.user_id})
    await db.execute(conn, "UPDATE trust.reports SET case_id = :c, status = 'in_review' WHERE subject_type = :t "
                           "AND subject_id = :s AND status = 'open'",
                     {"c": case_id, "t": row["subject_type"], "s": row["subject_id"]})
    return "case opened"


@action("verifications", "approve")
async def _ver_ok(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE identity.verifications SET status = 'verified', reviewed_by = :u, decided_at = now(), "
                           "notes = coalesce(:r, notes) WHERE id = :id", {"u": ctx.actor.user_id, "r": reason, "id": row["id"]})
    if row["kind"] == "broker_license":
        await db.execute(conn, "UPDATE identity.broker_profiles SET license_status = 'verified_manual' "
                               "WHERE account_id = :a", {"a": row["account_id"]})
    await db.execute(conn, "INSERT INTO trust.signals (subject_type, subject_id, signal_key, polarity, source) "
                           "VALUES ('account', :a, :k, 'positive', 'staff')",
                     {"a": row["account_id"], "k": f"{row['kind']}_verified"})
    return "verified"


@action("verifications", "reject")
async def _ver_no(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE identity.verifications SET status = 'rejected', reviewed_by = :u, decided_at = now(), "
                           "notes = :r WHERE id = :id", {"u": ctx.actor.user_id, "r": reason, "id": row["id"]})
    return "rejected"


@action("messages", "hide")
async def _hide_msg(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE messaging.messages SET deleted_at = now() WHERE id = :id", {"id": row["id"]})
    return "hidden"


@action("reviews", "approve")
async def _review_ok(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE reputation.reviews SET status = 'published' WHERE id = :id", {"id": row["id"]})
    return "published"


@action("reviews", "hide")
async def _review_hide(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE reputation.reviews SET status = 'hidden' WHERE id = :id", {"id": row["id"]})
    return "hidden"


@action("duplicate_candidates", "confirm")
async def _dup_yes(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE trust.duplicate_candidates SET status = 'confirmed', decided_by = :u WHERE id = :id",
                     {"u": ctx.actor.user_id, "id": row["id"]})
    return "confirmed"


@action("duplicate_candidates", "dismiss")
async def _dup_no(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE trust.duplicate_candidates SET status = 'dismissed', decided_by = :u WHERE id = :id",
                     {"u": ctx.actor.user_id, "id": row["id"]})
    return "dismissed"


@action("ad_campaigns", "approve")
async def _camp_ok(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    if row["status"] not in {"in_review", "draft"}:
        raise InvalidTransition(f"campaign is {row['status']}")
    await db.execute(conn, "UPDATE ads.campaigns SET status = 'approved', review = coalesce(review, '{}'::jsonb) || "
                           "jsonb_build_object('decided_by', CAST(:u AS text), 'decision', 'approved') WHERE id = :id",
                     {"u": str(ctx.actor.user_id), "id": row["id"]})
    return "approved"


@action("ad_campaigns", "reject")
async def _camp_no(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    await db.execute(conn, "UPDATE ads.campaigns SET status = 'rejected', review = coalesce(review, '{}'::jsonb) || "
                           "jsonb_build_object('decided_by', CAST(:u AS text), 'decision', 'rejected', 'reason', CAST(:r AS text)) "
                           "WHERE id = :id", {"u": str(ctx.actor.user_id), "r": reason, "id": row["id"]})
    return "rejected"


def ensure_found(row: Row | None) -> Row:
    if row is None:
        raise NotFound("record not found")
    return row


def is_uuid(v: Any) -> bool:
    try:
        uuid.UUID(str(v))
    except ValueError:
        return False
    return True


async def _lifetime(conn: AsyncConnection, listing_id: uuid.UUID) -> int:
    from vendii.modules.listing.lifetime import lifetime_days

    r = await db.fetch_one(conn, "SELECT account_id, sector_key FROM listing.listings WHERE id = :id", {"id": listing_id})
    return await lifetime_days(conn, r["account_id"], r["sector_key"]) if r else 30


@action("payouts", "mark_paid")
async def _payout_paid(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    from vendii.modules.payouts.service import record_in

    out = await record_in(conn, ctx, row["id"], "paid", reason or "")
    return str(out["status"])


@action("payouts", "mark_settled")
async def _payout_settled(conn: AsyncConnection, ctx: RequestContext, row: Row, reason: str | None) -> str:
    from vendii.modules.payouts.service import record_in

    out = await record_in(conn, ctx, row["id"], "settled", reason or "")
    return str(out["status"])
