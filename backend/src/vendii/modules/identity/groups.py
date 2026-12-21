"""A business's internal groups: a department, a branch, a project team.

Owners and admins make them from the Communications center and pick who is in each from the company's team. VENDII
keeps the list (the source of truth) and sends it to the business's Q-pip workspace, where each group is a chat that
nobody can rename or change the people of from inside the chat. Someone who leaves the company leaves its groups.
Until the workspace is on, groups are kept here and sent the moment it is turned on.
"""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from pydantic import BaseModel, Field

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, DomainError, NotFound, ValidationFailed
from vendii.core.outbox import audit
from vendii.modules.identity.business import _org_of

log = structlog.get_logger()

MAX_MEMBERS = 500


class GroupMemberIn(BaseModel):
    user_id: uuid.UUID
    admin: bool = False


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    members: list[GroupMemberIn] = Field(min_length=1, max_length=MAX_MEMBERS)


def group_key(group_id: uuid.UUID | str) -> str:
    return f"group:{group_id}"


async def _rows(conn: Any, organization_id: uuid.UUID, group_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    rows = await db.fetch_all(
        conn,
        "SELECT g.id, g.name, g.description, g.created_at, g.updated_at, g.synced_at, g.sync_error, "
        "coalesce(json_agg(json_build_object('user_id', gm.user_id, 'admin', gm.is_admin, 'name', pa.display_name) "
        "ORDER BY gm.is_admin DESC, pa.display_name) FILTER (WHERE gm.user_id IS NOT NULL), '[]') AS members "
        "FROM identity.organization_groups g "
        "LEFT JOIN identity.organization_group_members gm ON gm.group_id = g.id "
        "LEFT JOIN identity.accounts pa ON pa.user_id = gm.user_id AND pa.kind = 'individual' "
        "WHERE g.organization_id = :o AND g.archived_at IS NULL" + (" AND g.id = :g" if group_id else "") +
        " GROUP BY g.id ORDER BY lower(g.name)",
        {"o": organization_id, "g": group_id})
    return [dict(r) for r in rows]


async def list_groups(settings: Settings, ctx: RequestContext) -> dict[str, Any]:
    async with db.read_only() as conn:
        org = await _org_of(conn, ctx, manage=True)
        items = await _rows(conn, org["id"])
        ws = await db.fetch_val(conn, "SELECT status FROM integrations.qpip_workspaces WHERE account_id = :a",
                                {"a": org["account_id"]})
    # "off": groups wait here and go to the team chat when the workspace is turned on.
    return {"items": items, "workspace": ws or "off"}


async def _check_members(conn: Any, organization_id: uuid.UUID, members: list[GroupMemberIn]) -> dict[uuid.UUID, bool]:
    wanted: dict[uuid.UUID, bool] = {}
    for m in members:
        wanted[m.user_id] = wanted.get(m.user_id, False) or m.admin
    on_team = {r["user_id"] for r in await db.fetch_all(
        conn, "SELECT user_id FROM identity.organization_members WHERE organization_id = :o AND removed_at IS NULL "
              "AND user_id = ANY(:u)", {"o": organization_id, "u": list(wanted)})}
    if set(wanted) - on_team:
        raise ValidationFailed("everyone in a group must be on the company's team", code="not_a_member")
    return wanted


async def save_group(settings: Settings, ctx: RequestContext, body: GroupIn,
                     group_id: uuid.UUID | None = None) -> dict[str, Any]:
    name = body.name.strip()
    if not name:
        raise ValidationFailed("give the group a name", code="name_required")
    description = (body.description or "").strip() or None
    async with db.transaction(ctx) as conn:
        org = await _org_of(conn, ctx, manage=True)
        wanted = await _check_members(conn, org["id"], body.members)
        clash = await db.fetch_val(
            conn, "SELECT id FROM identity.organization_groups WHERE organization_id = :o AND archived_at IS NULL "
                  "AND lower(btrim(name)) = lower(:n)", {"o": org["id"], "n": name})
        if clash is not None and str(clash) != str(group_id):
            raise Conflict("the company already has a group with this name", code="group_name_taken")
        if group_id is None:
            group_id = await db.fetch_val(
                conn, "INSERT INTO identity.organization_groups (organization_id, name, description, created_by) "
                      "VALUES (:o, :n, :d, :u) RETURNING id", {"o": org["id"], "n": name, "d": description,
                                                                 "u": ctx.actor.user_id})
            action = "organization.group_created"
        else:
            done = await db.fetch_val(
                conn, "UPDATE identity.organization_groups SET name = :n, description = :d, updated_at = now() "
                      "WHERE id = :g AND organization_id = :o AND archived_at IS NULL RETURNING id",
                {"n": name, "d": description, "g": group_id, "o": org["id"]})
            if done is None:
                raise NotFound("group not found")
            action = "organization.group_changed"
        await db.execute(conn, "DELETE FROM identity.organization_group_members WHERE group_id = :g AND NOT "
                               "(user_id = ANY(:u))", {"g": group_id, "u": list(wanted)})
        for uid, admin in wanted.items():
            await db.execute(conn, "INSERT INTO identity.organization_group_members (group_id, user_id, is_admin) "
                                   "VALUES (:g, :u, :a) ON CONFLICT (group_id, user_id) DO UPDATE SET is_admin = EXCLUDED.is_admin",
                             {"g": group_id, "u": uid, "a": admin})
        await audit(conn, ctx, action=action, target_type="organization", target_id=org["id"],
                    after={"group_id": str(group_id), "name": name, "members": len(wanted)})
    assert group_id is not None
    await sync_group(settings, org["account_id"], group_id)
    async with db.read_only() as conn:
        return (await _rows(conn, org["id"], group_id))[0]


async def archive_group(settings: Settings, ctx: RequestContext, group_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        org = await _org_of(conn, ctx, manage=True)
        done = await db.fetch_val(conn, "UPDATE identity.organization_groups SET archived_at = now(), updated_at = now() "
                                        "WHERE id = :g AND organization_id = :o AND archived_at IS NULL RETURNING id",
                                  {"g": group_id, "o": org["id"]})
        if done is None:
            raise NotFound("group not found")
        await audit(conn, ctx, action="organization.group_archived", target_type="organization", target_id=org["id"],
                    after={"group_id": str(group_id)})
    await sync_group(settings, org["account_id"], group_id)
    return await list_groups(settings, ctx)


async def sync_group(settings: Settings, account_id: uuid.UUID | str, group_id: uuid.UUID | str) -> str:
    """Sends one group to the business's workspace. Never raises: the outcome is kept on the group."""
    from vendii.modules.integrations import qpip
    from vendii.modules.integrations.workspace import ROLE_MAP

    async with db.read_only() as conn:
        ws = await db.fetch_val(conn, "SELECT status FROM integrations.qpip_workspaces WHERE account_id = :a",
                                {"a": account_id})
        g = await db.fetch_one(conn, "SELECT * FROM identity.organization_groups WHERE id = :g", {"g": group_id})
        people = await db.fetch_all(
            conn,
            "SELECT gm.user_id, gm.is_admin, m.role, u.locale, coalesce(pa.display_name, 'VENDII user') AS name "
            "FROM identity.organization_group_members gm JOIN identity.organization_groups g ON g.id = gm.group_id "
            "JOIN identity.organization_members m ON m.organization_id = g.organization_id AND m.user_id = gm.user_id "
            "AND m.removed_at IS NULL JOIN identity.users u ON u.id = gm.user_id AND u.status = 'active' "
            "LEFT JOIN identity.accounts pa ON pa.user_id = gm.user_id AND pa.kind = 'individual' WHERE gm.group_id = :g",
            {"g": group_id})
    if g is None or ws != "active" or not settings.qpip_enabled:
        return "waiting"
    try:
        if g["archived_at"] is not None or not people:
            try:
                await qpip.close_group(settings, account_id, group_key(group_id))
            except DomainError as exc:
                if (exc.details or {}).get("status") != 404:
                    raise
        else:
            await qpip.upsert_group(settings, account_id, group_key(group_id), title=g["name"], description=g["description"],
                                    members=[{"external_id": qpip.person_ref(p["user_id"]), "name": p["name"],
                                              "lang": p["locale"] or "en", "admin": p["is_admin"],
                                              "person_role": ROLE_MAP.get(p["role"], "employee")} for p in people])
        error = None
    except DomainError as exc:
        error = f"{exc.code}: {exc}"[:300]
        log.info("org_group_sync_failed", group=str(group_id), code=exc.code)
    async with db.engine().begin() as conn:
        await db.execute(conn, "UPDATE identity.organization_groups SET synced_at = CASE WHEN :e IS NULL THEN now() "
                               "ELSE synced_at END, sync_error = :e WHERE id = :g", {"e": error, "g": group_id})
    return "failed" if error else "synced"


async def sync_account(settings: Settings, account_id: uuid.UUID | str) -> int:
    """After the team changed or the workspace was turned on: drop people who left, then send every group again."""
    async with db.engine().begin() as conn:
        org = await db.fetch_val(conn, "SELECT organization_id FROM identity.accounts WHERE id = :a", {"a": account_id})
        if org is None:
            return 0
        await db.execute(
            conn, "DELETE FROM identity.organization_group_members gm USING identity.organization_groups g "
                  "WHERE g.id = gm.group_id AND g.organization_id = :o AND NOT EXISTS (SELECT 1 FROM "
                  "identity.organization_members m WHERE m.organization_id = :o AND m.user_id = gm.user_id "
                  "AND m.removed_at IS NULL)", {"o": org})
        ids = [r["id"] for r in await db.fetch_all(
            conn, "SELECT id FROM identity.organization_groups WHERE organization_id = :o AND archived_at IS NULL", {"o": org})]
    for gid in ids:
        await sync_group(settings, account_id, gid)
    return len(ids)
