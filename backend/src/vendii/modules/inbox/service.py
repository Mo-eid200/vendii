"""Team inbox: VENDII's own addresses (support@, info@, marketing@, admin@…) read and answered in the dashboard.

- Mail arrives through Resend's receiving webhook (``email.received``, Svix-signed). The webhook carries
  metadata only, so the full message is fetched from Resend's API, filed under its mailbox (mail for an
  unknown address goes to the catch-all) and threaded by In-Reply-To / References, falling back to
  "Re: same subject from the same person within 60 days".
- The people listed on the mailbox are emailed a short notice with a link; the message stays here.
- Replies and new messages go out through Resend from the mailbox's own address, threaded with
  In-Reply-To / References, signed with the mailbox's signature.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html as html_lib
import re
import time
import uuid
from email.utils import getaddresses, parseaddr
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, NotFound, ValidationFailed
from vendii.core.logging import log

API = "https://api.resend.com"
TOLERANCE_S = 5 * 60
SNIPPET = 180
STATUSES = ("open", "pending", "closed", "spam")


class WebhookRejected(Exception):
    pass


# --- Resend ---------------------------------------------------------------------------------------------------

class Resend:
    """The few Resend calls the inbox needs. Tests swap it with ``use_client``."""

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def _client(self) -> httpx.AsyncClient:
        if not self.api_key:
            raise ValidationFailed("email is not configured on the server", code="email_not_configured")
        return httpx.AsyncClient(base_url=API, timeout=20, headers={"Authorization": f"Bearer {self.api_key}"})

    async def received(self, email_id: str) -> dict[str, Any]:
        async with self._client() as c:
            r = await c.get(f"/emails/receiving/{email_id}")
            r.raise_for_status()
            data: dict[str, Any] = r.json()
            return data

    async def attachment(self, email_id: str, attachment_id: str) -> dict[str, Any]:
        async with self._client() as c:
            r = await c.get(f"/emails/receiving/{email_id}/attachments/{attachment_id}")
            r.raise_for_status()
            data: dict[str, Any] = r.json()
            return data

    async def send(self, payload: dict[str, Any]) -> str:
        async with self._client() as c:
            r = await c.post("/emails", json=payload)
        if r.status_code >= 400:
            log.error("inbox_send_failed", status=r.status_code, body=r.text[:300])
            raise Conflict("the mail service refused the message", code="send_failed", details={"reason": r.text[:300]})
        return str(r.json().get("id", ""))


_override: Any = None


def use_client(c: Any) -> None:
    global _override
    _override = c


def client(settings: Settings) -> Any:
    return _override or Resend(settings.resend_api_key.get_secret_value())


# --- webhook signature (Svix, what Resend uses) ---------------------------------------------------------------

def verify(body: bytes, headers: dict[str, str], secret: str, now: float | None = None) -> None:
    """HMAC-SHA256 over "<svix-id>.<svix-timestamp>.<body>" with the base64 key after "whsec_"."""
    if not secret:
        raise WebhookRejected("RESEND_WEBHOOK_SECRET is not set")
    h = {k.lower(): v for k, v in headers.items()}
    msg_id, ts, sig = h.get("svix-id"), h.get("svix-timestamp"), h.get("svix-signature")
    if not (msg_id and ts and sig):
        raise WebhookRejected("missing signature")
    try:
        if abs((now or time.time()) - int(ts)) > TOLERANCE_S:
            raise WebhookRejected("timestamp out of range")
        key = base64.b64decode(secret.split("_", 1)[1] if secret.startswith("whsec_") else secret)
    except (ValueError, TypeError) as e:
        raise WebhookRejected("bad signature") from e
    expected = base64.b64encode(hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    for part in sig.split():
        version, _, value = part.partition(",")
        if version == "v1" and hmac.compare_digest(value, expected):
            return
    raise WebhookRejected("bad signature")


# --- parsing --------------------------------------------------------------------------------------------------

def _addr(value: Any) -> tuple[str, str | None]:
    if isinstance(value, dict):
        return str(value.get("email") or value.get("address") or "").strip().lower(), value.get("name") or None
    name, email = parseaddr(str(value or ""))
    return email.strip().lower(), (name or None)


def _addrs(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [e.lower() for _, e in getaddresses([value]) if e]
    return [a for a in (_addr(v)[0] for v in value) if a]


def _header(headers: Any, name: str) -> str | None:
    if isinstance(headers, dict):
        for k, v in headers.items():
            if k.lower() == name.lower():
                return v if isinstance(v, str) else (v[0] if v else None)
    if isinstance(headers, list):
        for item in headers:
            if isinstance(item, dict) and str(item.get("name", "")).lower() == name.lower():
                return str(item.get("value"))
    return None


def _ids(value: str | None) -> list[str]:
    return re.findall(r"<[^<>\s]+>", value or "")


def snippet(text: str | None, html: str | None) -> str:
    body = text or re.sub(r"<[^>]+>", " ", html or "")
    return html_lib.unescape(re.sub(r"\s+", " ", body)).strip()[:SNIPPET]


def subject_key(subject: str) -> str:
    return re.sub(r"^\s*((re|fwd?|aw|wg)\s*:\s*)+", "", subject or "", flags=re.I).strip().lower()


def text_to_html(text: str) -> str:
    paras = [p for p in re.split(r"\n{2,}", text.strip()) if p.strip()]
    return "".join(f'<p style="margin:0 0 14px">{html_lib.escape(p).replace(chr(10), "<br>")}</p>' for p in paras)


async def _route(conn: AsyncConnection, recipients: list[str]) -> dict[str, Any] | None:
    """The mailbox a message is for; Resend's own receiving address (<local>@<id>.resend.app) counts too."""
    for a in recipients:
        box = await db.fetch_one(conn, "SELECT * FROM admin.mailboxes WHERE address = :a AND is_active", {"a": a})
        if box:
            return box
    for a in recipients:
        local, _, domain = a.partition("@")
        if domain.endswith(".resend.app"):
            box = await db.fetch_one(conn, "SELECT * FROM admin.mailboxes WHERE split_part(address, '@', 1) = :l AND is_active",
                                     {"l": local})
            if box:
                return box
    return await db.fetch_one(conn, "SELECT * FROM admin.mailboxes WHERE is_catch_all AND is_active")


# --- receiving ------------------------------------------------------------------------------------------------

async def ingest(settings: Settings, event: dict[str, Any]) -> uuid.UUID | None:
    """File one received message. Idempotent on Resend's id."""
    if event.get("type") != "email.received":
        return None
    meta = event.get("data") or {}
    email_id = meta.get("email_id") or meta.get("id")
    if not email_id:
        return None
    async with db.read_only() as conn:
        if await db.fetch_val(conn, "SELECT 1 FROM admin.inbox_messages WHERE resend_id = :r", {"r": email_id}):
            return None
    try:
        full = await client(settings).received(email_id)
    except Exception as e:  # keep what the webhook gave
        log.info(f"inbox_fetch_failed id={email_id} reason={e}")
        full = {}
    m = {**meta, **{k: v for k, v in full.items() if v not in (None, "", [])}}
    headers = m.get("headers")
    to, cc = _addrs(m.get("to")), _addrs(m.get("cc"))
    header_to, header_cc = _addrs(_header(headers, "To")), _addrs(_header(headers, "Cc"))
    original = _addrs(_header(headers, "X-Original-To")) + _addrs(m.get("received_for"))

    async with db.engine().begin() as conn:
        box = await _route(conn, [*header_to, *header_cc, *original, *to, *cc, *_addrs(m.get("bcc"))])
        if box is None:
            log.info(f"inbox_no_mailbox id={email_id} to={to}")
            return None
        if header_to:
            to, cc = header_to, header_cc or cc
        sender, sender_name = _addr(m.get("from"))
        reply_to = _addrs(m.get("reply_to")) or _addrs(_header(headers, "Reply-To"))
        ours = sender.endswith("@vendii.net")
        counterpart = reply_to[0] if reply_to and (ours or not sender) else sender
        counterpart_name = sender_name if counterpart == sender else None
        subject = (m.get("subject") or "").strip()[:500]
        message_id = m.get("message_id") or _header(headers, "Message-ID")
        refs = _ids(_header(headers, "References")) + _ids(_header(headers, "In-Reply-To"))

        thread_id = None
        if refs:
            thread_id = await db.fetch_val(
                conn, "SELECT t.id FROM admin.inbox_threads t JOIN admin.inbox_messages x ON x.thread_id = t.id "
                      "WHERE t.mailbox = :b AND x.message_id = ANY(:refs) ORDER BY t.created_at DESC LIMIT 1",
                {"b": box["address"], "refs": refs})
        if thread_id is None and subject and subject_key(subject) != subject.strip().lower():
            for t in await db.fetch_all(
                    conn, "SELECT id, subject FROM admin.inbox_threads WHERE mailbox = :b AND counterpart_email = :c "
                          "AND last_message_at > now() - interval '60 days' ORDER BY last_message_at DESC LIMIT 20",
                    {"b": box["address"], "c": counterpart}):
                if subject_key(t["subject"]) == subject_key(subject):
                    thread_id = t["id"]
                    break
        if thread_id is None:
            thread_id = await db.fetch_val(
                conn, "INSERT INTO admin.inbox_threads (mailbox, subject, counterpart_email, counterpart_name) "
                      "VALUES (:b, :s, :c, :n) RETURNING id",
                {"b": box["address"], "s": subject or "(no subject)", "c": counterpart or "unknown", "n": counterpart_name})
        atts = [{"id": a.get("id"), "filename": a.get("filename"), "content_type": a.get("content_type"),
                 "size": a.get("size"), "inline": a.get("content_disposition") == "inline"}
                for a in (m.get("attachments") or []) if isinstance(a, dict)]
        await db.execute(
            conn, "INSERT INTO admin.inbox_messages (thread_id, direction, resend_id, message_id, refs, from_email, from_name, "
                  "to_emails, cc_emails, subject, body_text, body_html, attachments) VALUES (:t, 'in', :r, :mid, :refs, :f, :fn, "
                  ":to, :cc, :s, :tx, :h, CAST(:a AS jsonb)) ON CONFLICT (resend_id) DO NOTHING",
            {"t": thread_id, "r": email_id, "mid": message_id, "refs": refs, "f": sender or counterpart, "fn": sender_name,
             "to": to, "cc": cc, "s": subject, "tx": m.get("text"), "h": m.get("html"), "a": db.jsonb(atts)})
        await db.execute(
            conn, "UPDATE admin.inbox_threads SET message_count = message_count + 1, snippet = :sn, last_message_at = now(), "
                  "unread = true, status = CASE WHEN status IN ('closed','pending') THEN 'open' ELSE status END WHERE id = :t",
            {"sn": snippet(m.get("text"), m.get("html")), "t": thread_id})
        await _tell_team(conn, settings, box, thread_id, counterpart, subject)
    return uuid.UUID(str(thread_id))


async def _tell_team(conn: AsyncConnection, settings: Settings, box: dict[str, Any], thread_id: Any,
                     counterpart: str, subject: str) -> None:
    """A short notice to the people who answer this mailbox; the message itself stays in the dashboard."""
    from vendii.modules.notify.channels import send_email
    from vendii.modules.notify.templates import render_staff

    link = f"{settings.public_web_url.rstrip('/')}/en/admin/inbox?thread={thread_id}"
    for to in box["notify_emails"] or []:
        if not to or to.lower() == box["address"]:
            continue
        subj = f"[{box['address'].split('@')[0]}] {subject or '(no subject)'}"[:200]
        mail = render_staff(f"New message in {box['address']}", ["Read and answer it in the team inbox."],
                            cta_label="Open it in the dashboard", cta_url=link,
                            facts=[("From", counterpart), ("Subject", subject or "(no subject)")])
        try:
            await send_email(settings, to=to, subject=subj, html=mail.html, text=mail.text, tags={"kind": "inbox_notice"})
        except Exception as e:  # the message is filed either way
            log.info(f"inbox_notice_failed reason={e}")


# --- answering ------------------------------------------------------------------------------------------------

def _compose(box: dict[str, Any], body: str) -> tuple[str, str]:
    sig = (box.get("signature") or f"{box['name']}\nvendii.net").strip()
    text = f"{body.strip()}\n\n--\n{sig}"
    html = ('<div style="font:15px/1.6 -apple-system,BlinkMacSystemFont,\'Segoe UI\',Arial,sans-serif;color:#1f2328">'
            f"{text_to_html(body)}<p style=\"margin:18px 0 0;color:#6a737d;font-size:13px\">"
            f"{html_lib.escape(sig).replace(chr(10), '<br>')}</p></div>")
    return text, html


async def reply(settings: Settings, ctx: RequestContext, thread_id: uuid.UUID, body: str, close: bool = False,
                cc: list[str] | None = None) -> dict[str, Any]:
    body = (body or "").strip()
    if not body:
        raise ValidationFailed("write the reply first", code="empty_reply")
    async with db.read_only() as conn:
        t = await db.fetch_one(conn, "SELECT * FROM admin.inbox_threads WHERE id = :id", {"id": thread_id})
        if t is None:
            raise NotFound("conversation not found")
        if "@" not in t["counterpart_email"]:
            raise Conflict("this conversation has no address to reply to", code="no_recipient")
        box = await db.fetch_one(conn, "SELECT * FROM admin.mailboxes WHERE address = :a", {"a": t["mailbox"]})
        msgs = await db.fetch_all(conn, "SELECT direction, message_id, refs, body_text, body_html, from_name, from_email, "
                                        "created_at FROM admin.inbox_messages WHERE thread_id = :t ORDER BY created_at, id",
                                  {"t": thread_id})
    assert box is not None
    last_in = next((x for x in reversed(msgs) if x["direction"] == "in" and x["message_id"]), None)
    chain: list[str] = []
    for x in msgs:
        for r in list(x["refs"] or []) + ([x["message_id"]] if x["message_id"] else []):
            if r not in chain:
                chain.append(r)
    subject = t["subject"] if re.match(r"^\s*re\s*:", t["subject"] or "", re.I) else f"Re: {t['subject']}"
    text, html = _compose(box, body)
    if last_in is not None:
        quoted = last_in["body_text"] or re.sub(r"<[^>]+>", " ", last_in["body_html"] or "")
        html += ('<blockquote style="margin:18px 0 0;padding:0 0 0 12px;border-left:2px solid #ccc;color:#666">'
                 f"<p style=\"margin:0 0 8px\">{html_lib.escape(last_in['from_name'] or last_in['from_email'])} wrote:</p>"
                 f"{text_to_html(quoted[:20000])}</blockquote>")
    cc = [c.strip().lower() for c in (cc or []) if c and "@" in c][:10]
    payload: dict[str, Any] = {"from": f"{box['name']} <{box['address']}>", "to": [t["counterpart_email"]],
                               "subject": subject[:300], "text": text, "html": html, "reply_to": box["address"]}
    if cc:
        payload["cc"] = cc
    hdrs = {}
    if last_in is not None:
        hdrs["In-Reply-To"] = last_in["message_id"]
    if chain:
        hdrs["References"] = " ".join(chain[-20:])
    if hdrs:
        payload["headers"] = hdrs
    resend_id = await client(settings).send(payload)
    async with db.transaction(ctx) as conn:
        await _record_out(conn, ctx, thread_id, box, [t["counterpart_email"]], cc, subject, text, html, resend_id, chain[-20:])
        await db.execute(conn, "UPDATE admin.inbox_threads SET status = :s, unread = false, "
                               "assignee_user_id = coalesce(assignee_user_id, :u) WHERE id = :id",
                         {"s": "closed" if close else "pending", "u": ctx.actor.user_id, "id": thread_id})
    return await thread(ctx, thread_id)


async def compose(settings: Settings, ctx: RequestContext, mailbox: str, to: str, subject: str, body: str) -> dict[str, Any]:
    to = to.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", to):
        raise ValidationFailed("enter a valid email address", code="bad_address")
    if not subject.strip() or not body.strip():
        raise ValidationFailed("write a subject and a message", code="empty_message")
    async with db.read_only() as conn:
        box = await db.fetch_one(conn, "SELECT * FROM admin.mailboxes WHERE address = :a AND is_active", {"a": mailbox})
    if box is None:
        raise NotFound("mailbox not found")
    text, html = _compose(box, body)
    resend_id = await client(settings).send({"from": f"{box['name']} <{box['address']}>", "to": [to], "subject": subject[:300],
                                             "text": text, "html": html, "reply_to": box["address"]})
    async with db.transaction(ctx) as conn:
        thread_id = await db.fetch_val(
            conn, "INSERT INTO admin.inbox_threads (mailbox, subject, counterpart_email, status, unread, assignee_user_id) "
                  "VALUES (:b, :s, :c, 'pending', false, :u) RETURNING id",
            {"b": box["address"], "s": subject.strip()[:500], "c": to, "u": ctx.actor.user_id})
        await _record_out(conn, ctx, thread_id, box, [to], [], subject.strip(), text, html, resend_id, [])
    return await thread(ctx, uuid.UUID(str(thread_id)))


async def _record_out(conn: AsyncConnection, ctx: RequestContext, thread_id: Any, box: dict[str, Any], to: list[str],
                      cc: list[str], subject: str, text: str, html: str, resend_id: str, refs: list[str]) -> None:
    await db.execute(
        conn, "INSERT INTO admin.inbox_messages (thread_id, direction, resend_id, refs, from_email, from_name, to_emails, "
              "cc_emails, subject, body_text, body_html, author_user_id) VALUES (:t, 'out', :r, :refs, :f, :fn, :to, :cc, :s, "
              ":tx, :h, :u)",
        {"t": thread_id, "r": resend_id or None, "refs": refs, "f": box["address"], "fn": box["name"], "to": to, "cc": cc,
         "s": subject, "tx": text, "h": html, "u": ctx.actor.user_id})
    await db.execute(conn, "UPDATE admin.inbox_threads SET message_count = message_count + 1, last_message_at = now(), "
                           "snippet = :sn WHERE id = :t", {"sn": snippet(text, None), "t": thread_id})


# --- reading --------------------------------------------------------------------------------------------------

async def mailboxes() -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn, "SELECT m.address, m.name, m.description, m.is_catch_all, "
                  "(SELECT count(*) FROM admin.inbox_threads t WHERE t.mailbox = m.address AND t.unread AND t.status <> 'spam') AS unread, "
                  "(SELECT count(*) FROM admin.inbox_threads t WHERE t.mailbox = m.address AND t.status = 'open') AS open "
                  "FROM admin.mailboxes m WHERE m.is_active ORDER BY m.sort, m.address")
    return [dict(r) for r in rows]


ASSIGNEE_SQL = ("(SELECT coalesce(nullif(a.display_name, ''), u.email::text) FROM identity.users u "
                "LEFT JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' WHERE u.id = {col})")


async def threads(mailbox: str | None, status: str | None, q: str | None, *, assignee: str | None = None,
                  me: uuid.UUID | None = None) -> list[dict[str, Any]]:
    """The conversation list. assignee: "me" (needs me), "none" (nobody has it yet) or None (everyone)."""
    if assignee not in (None, "me", "none"):
        raise ValidationFailed("unknown assignee filter", code="bad_filter")
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn, "SELECT id, mailbox, subject, counterpart_email, counterpart_name, status, unread, message_count, snippet, "
                  f"last_message_at, assignee_user_id, {ASSIGNEE_SQL.format(col='t.assignee_user_id')} AS assignee_name, "
                  "(SELECT count(*) FROM admin.inbox_notes n WHERE n.thread_id = t.id) AS note_count "
                  "FROM admin.inbox_threads t "
                  "WHERE (CAST(:b AS text) IS NULL OR mailbox = :b) "
                  "AND (CAST(:s AS text) IS NULL AND status <> 'spam' OR status = CAST(:s AS text)) "
                  "AND (CAST(:who AS text) IS NULL OR (CAST(:who AS text) = 'me' AND assignee_user_id = CAST(:me AS uuid)) "
                  "     OR (CAST(:who AS text) = 'none' AND assignee_user_id IS NULL)) "
                  "AND (CAST(:q AS text) IS NULL OR subject ILIKE '%' || :q || '%' OR counterpart_email ILIKE '%' || :q || '%' "
                  "     OR coalesce(counterpart_name, '') ILIKE '%' || :q || '%' OR coalesce(snippet, '') ILIKE '%' || :q || '%') "
                  "ORDER BY last_message_at DESC LIMIT 200",
            {"b": mailbox, "s": status, "q": (q or "").strip() or None, "who": assignee, "me": me})
    return [dict(r) for r in rows]


async def counts(me: uuid.UUID | None) -> dict[str, int]:
    """The numbers beside the filters: what is mine, what nobody has picked up, and each status (spam apart)."""
    async with db.read_only() as conn:
        row = await db.fetch_one(
            conn, "SELECT count(*) FILTER (WHERE status <> 'spam' AND status <> 'closed' AND assignee_user_id = CAST(:me AS uuid)) AS mine, "
                  "count(*) FILTER (WHERE status IN ('open', 'pending') AND assignee_user_id IS NULL) AS unassigned, "
                  "count(*) FILTER (WHERE status <> 'spam' AND unread) AS unread, "
                  "count(*) FILTER (WHERE status = 'open') AS open, count(*) FILTER (WHERE status = 'pending') AS pending, "
                  "count(*) FILTER (WHERE status = 'closed') AS closed, count(*) FILTER (WHERE status = 'spam') AS spam "
                  "FROM admin.inbox_threads", {"me": me})
    assert row is not None
    return {k: int(v or 0) for k, v in dict(row).items()}


async def people() -> list[dict[str, Any]]:
    """Staff who can read the inbox: who a conversation can be handed to."""
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn, "SELECT DISTINCT u.id AS user_id, u.email::text AS email, "
                  "coalesce(nullif(a.display_name, ''), u.email::text) AS name FROM admin.staff_members m "
                  "JOIN admin.staff_roles r ON r.key = m.role_key JOIN identity.users u ON u.id = m.user_id "
                  "LEFT JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' "
                  "WHERE r.key = 'owner' OR 'inbox.read' = ANY(r.permissions) ORDER BY name")
    return [dict(r) for r in rows]


async def thread(ctx: RequestContext, thread_id: uuid.UUID, mark_read: bool = False) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        t = await db.fetch_one(conn, f"SELECT t.*, {ASSIGNEE_SQL.format(col='t.assignee_user_id')} AS assignee_name "
                                     "FROM admin.inbox_threads t WHERE id = :id", {"id": thread_id})
        if t is None:
            raise NotFound("conversation not found")
        if mark_read and t["unread"]:
            await db.execute(conn, "UPDATE admin.inbox_threads SET unread = false WHERE id = :id", {"id": thread_id})
        msgs = await db.fetch_all(
            conn, "SELECT m.id, m.direction, m.from_email, m.from_name, m.to_emails, m.cc_emails, m.subject, m.body_text, "
                  "m.body_html, m.attachments, m.created_at, u.email::text AS author FROM admin.inbox_messages m "
                  "LEFT JOIN identity.users u ON u.id = m.author_user_id WHERE m.thread_id = :t ORDER BY m.created_at, m.id",
            {"t": thread_id})
        notes = await _notes(conn, thread_id)
    return {**dict(t), "unread": False if mark_read else t["unread"], "messages": [dict(m) for m in msgs], "notes": notes}


async def _notes(conn: AsyncConnection, thread_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = await db.fetch_all(
        conn, f"SELECT n.id, n.body, n.created_at, n.author_user_id, {ASSIGNEE_SQL.format(col='n.author_user_id')} AS author "
              "FROM admin.inbox_notes n WHERE n.thread_id = :t ORDER BY n.created_at, n.id", {"t": thread_id})
    return [dict(r) for r in rows]


UNSET: Any = object()


async def update(ctx: RequestContext, thread_id: uuid.UUID, status: str | None, unread: bool | None,
                 mailbox: str | None, assignee: Any = UNSET) -> dict[str, Any]:
    """Change a conversation. assignee: "me", None (nobody), a staff member's user id, or UNSET to leave it."""
    if status is not None and status not in STATUSES:
        raise ValidationFailed("unknown status", code="bad_status")
    async with db.transaction(ctx) as conn:
        if mailbox and not await db.fetch_val(conn, "SELECT 1 FROM admin.mailboxes WHERE address = :a", {"a": mailbox}):
            raise NotFound("mailbox not found")
        who: Any = None
        if assignee is not UNSET and assignee is not None:
            who = ctx.actor.user_id if assignee == "me" else assignee
            try:
                who = uuid.UUID(str(who))
            except ValueError as e:
                raise ValidationFailed("pick someone from the team", code="bad_assignee") from e
            if not any(p["user_id"] == who for p in await people()):
                raise ValidationFailed("that person can't read the inbox", code="bad_assignee")
        done = await db.fetch_val(
            conn, "UPDATE admin.inbox_threads SET status = coalesce(:s, status), unread = coalesce(:u, unread), "
                  "mailbox = coalesce(:b, mailbox), "
                  "assignee_user_id = CASE WHEN :set_a THEN CAST(:a AS uuid) ELSE assignee_user_id END "
                  "WHERE id = :id RETURNING 1",
            {"s": status, "u": unread, "b": mailbox, "id": thread_id, "set_a": assignee is not UNSET, "a": who})
        if not done:
            raise NotFound("conversation not found")
    return await thread(ctx, thread_id)


# --- notes (inside VENDII only) and saved replies -------------------------------------------------------------

async def add_note(ctx: RequestContext, thread_id: uuid.UUID, body: str) -> list[dict[str, Any]]:
    body = (body or "").strip()
    if not body:
        raise ValidationFailed("write the note first", code="empty_note")
    async with db.transaction(ctx) as conn:
        if not await db.fetch_val(conn, "SELECT 1 FROM admin.inbox_threads WHERE id = :id", {"id": thread_id}):
            raise NotFound("conversation not found")
        await db.execute(conn, "INSERT INTO admin.inbox_notes (thread_id, author_user_id, body) VALUES (:t, :u, :b)",
                         {"t": thread_id, "u": ctx.actor.user_id, "b": body[:5000]})
        return await _notes(conn, thread_id)


async def delete_note(ctx: RequestContext, note_id: uuid.UUID) -> dict[str, bool]:
    """Only the person who wrote a note removes it."""
    async with db.transaction(ctx) as conn:
        done = await db.fetch_val(conn, "DELETE FROM admin.inbox_notes WHERE id = :id AND author_user_id = :u RETURNING 1",
                                  {"id": note_id, "u": ctx.actor.user_id})
    if not done:
        raise NotFound("note not found")
    return {"deleted": True}


async def saved_replies(mailbox: str | None = None) -> list[dict[str, Any]]:
    """Replies saved for every mailbox, plus the ones saved for this mailbox."""
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn, "SELECT id, title, body, mailbox, created_at, updated_at FROM admin.inbox_saved_replies "
                  "WHERE CAST(:b AS text) IS NULL OR mailbox IS NULL OR mailbox = :b ORDER BY lower(title)", {"b": mailbox})
    return [dict(r) for r in rows]


async def save_reply(ctx: RequestContext, title: str, body: str, mailbox: str | None,
                     reply_id: uuid.UUID | None = None) -> dict[str, Any]:
    title, body = (title or "").strip(), (body or "").strip()
    if not title or not body:
        raise ValidationFailed("give the reply a name and a text", code="empty_reply")
    async with db.transaction(ctx) as conn:
        if mailbox and not await db.fetch_val(conn, "SELECT 1 FROM admin.mailboxes WHERE address = :a", {"a": mailbox}):
            raise NotFound("mailbox not found")
        p = {"t": title[:120], "b": body[:20000], "m": mailbox or None, "u": ctx.actor.user_id, "id": reply_id}
        if reply_id is None:
            row = await db.fetch_one(conn, "INSERT INTO admin.inbox_saved_replies (title, body, mailbox, created_by) "
                                           "VALUES (:t, :b, :m, :u) RETURNING id, title, body, mailbox, created_at, updated_at", p)
        else:
            row = await db.fetch_one(conn, "UPDATE admin.inbox_saved_replies SET title = :t, body = :b, mailbox = :m "
                                           "WHERE id = :id RETURNING id, title, body, mailbox, created_at, updated_at", p)
    if row is None:
        raise NotFound("saved reply not found")
    return dict(row)


async def delete_reply(ctx: RequestContext, reply_id: uuid.UUID) -> dict[str, bool]:
    async with db.transaction(ctx) as conn:
        done = await db.fetch_val(conn, "DELETE FROM admin.inbox_saved_replies WHERE id = :id RETURNING 1", {"id": reply_id})
    if not done:
        raise NotFound("saved reply not found")
    return {"deleted": True}


async def attachment_url(settings: Settings, message_id: uuid.UUID, attachment_id: str) -> str:
    async with db.read_only() as conn:
        rid = await db.fetch_val(conn, "SELECT resend_id FROM admin.inbox_messages WHERE id = :id AND direction = 'in'",
                                 {"id": message_id})
    if not rid:
        raise NotFound("attachment not found")
    a = await client(settings).attachment(rid, attachment_id)
    url = a.get("download_url") or a.get("url")
    if not url:
        raise NotFound("attachment not found")
    return str(url)
