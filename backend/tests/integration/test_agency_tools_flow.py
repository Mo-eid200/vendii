"""Agency tools end to end: an agency's XML feed creates, updates, pauses and resumes its listings (photos first,
then live), a broken or shrunken file pauses nothing, the leads board shows each buyer once with stage and owner,
agents only see their own leads, and only people who chose to appear show on the agency's public page."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, NotFound, QuotaExceeded, ValidationFailed  # noqa: E402
from vendii.modules.listing import agency, feeds, importer  # noqa: E402
from vendii.modules.listing import service as listing_service  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

SETTINGS = Settings()
MANAGER, AGENT, MEMBER, BUYER, BUYER2, OUTSIDER = (uuid.UUID(f"00000000-0000-7000-8000-0000000f000{i}") for i in range(1, 7))
AG_ACC, AGENT_ACC, MEMBER_ACC, BUYER_ACC, BUYER2_ACC, OUT_ACC = (
    uuid.UUID(f"00000000-0000-7000-8000-0000000f001{i}") for i in range(1, 7))
ORG = uuid.UUID("00000000-0000-7000-8000-0000000f0021")
URL = "https://feeds.agency.example/listings.xml"


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t",
                          country="AL")


MGR_CTX, AGENT_CTX, MEMBER_CTX = ctx(MANAGER, AG_ACC), ctx(AGENT, AG_ACC), ctx(MEMBER, AG_ACC)


def run(coro):
    return asyncio.run(coro)


def xml(*items: str) -> bytes:
    return ("<?xml version='1.0'?><listings>" + "".join(items) + "</listings>").encode()


def apartment(ext: str, title: str = "Apartament 2+1 te Blloku", photos: int = 2, extra: str = "") -> str:
    pics = "".join(f"<image>https://cdn.agency.example/{ext}/{n}.jpg</image>" for n in range(photos))
    return (f"<listing id='{ext}'><category>apartment</category><transaction>sale</transaction><title>{title}</title>"
            f"<description>Drite e mire, afer parkut.</description><price currency='EUR'>185.000</price>"
            f"<location>al.tirana.tirana.blloku</location><images>{pics}</images>"
            f"<attributes><attr key='bedrooms'>2</attr><attr key='area_m2'>96</attr></attributes>{extra}</listing>")


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    monkeypatch.setattr(notify_service, "push_realtime", quiet)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.files = {}  # type: ignore[attr-defined]

    async def fake_get(url, *, max_bytes, accept, proxy=None, timeout_s=8.0):
        body = sess.files.get(url)  # type: ignore[attr-defined]
        if body is None:
            raise importer.ImportBlocked("the page answered 404", code="import_unreachable")
        return url, "application/xml", body

    monkeypatch.setattr(importer, "safe_get", fake_get)
    _fake_listing_service(monkeypatch, sess)
    sess.begin()
    schema = ('{"$schema": "https://json-schema.org/draft/2020-12/schema", "$defs": {"sale": {"type": "object", "properties": {"bedrooms": {"type": "integer"}, '
              '"area_m2": {"type": "number"}}, "required": []}}}')
    ui = ('{"by_transaction_type": {"sale": {"groups": [{"fields": [{"key": "bedrooms", "widget": "number"}, '
          '{"key": "area_m2", "widget": "measure"}]}]}}}')
    sess.run(f"""
      INSERT INTO identity.users (id, email, email_verified_at) VALUES
        ('{MANAGER}', 'boss@agency.test', now()), ('{AGENT}', 'ana@agency.test', now()),
        ('{MEMBER}', 'member@agency.test', now()), ('{BUYER}', 'buyer@b.test', now()),
        ('{BUYER2}', 'buyer2@b.test', now()), ('{OUTSIDER}', 'out@b.test', now());
      INSERT INTO identity.organizations (id, kind, legal_name, country_code) VALUES ('{ORG}', 'real_estate_agency', 'Prona Tirana shpk', 'AL');
      INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code, handle)
        VALUES ('{AG_ACC}', 'organization', '{ORG}', 'Prona Tirana', 'AL', 'prona_tirana');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{AGENT_ACC}', 'individual', '{AGENT}', 'Ana Agent', 'AL'),
        ('{MEMBER_ACC}', 'individual', '{MEMBER}', 'Mira Member', 'AL'),
        ('{BUYER_ACC}', 'individual', '{BUYER}', '=HYPERLINK("http://evil")', 'AL'),
        ('{BUYER2_ACC}', 'individual', '{BUYER2}', 'Genti Buyer', 'AL'),
        ('{OUT_ACC}', 'individual', '{OUTSIDER}', 'Out Sider', 'AL');
      INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES
        ('{ORG}', '{MANAGER}', 'owner'), ('{ORG}', '{AGENT}', 'agent'), ('{ORG}', '{MEMBER}', 'member');
      INSERT INTO admin.settings (key, value, description) VALUES
        ('profiles.require_logo_for_business', 'false', 't'), ('listing.hold_suspected_duplicates', 'false', 't')
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9998, '{schema}', '{ui}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments'
        ON CONFLICT DO NOTHING;
      UPDATE catalog.categories SET current_schema_version = 9998 WHERE path = 'real_estate.residential.apartments';""")
    from vendii.modules.catalog import service as catalog

    catalog._schema_cache.clear()
    yield sess
    sess.rollback()
    sess.close()
    catalog._schema_cache.clear()


def _fake_listing_service(monkeypatch, sess) -> None:
    """The vanilla test database has no PostGIS, so the listing service's own reads cannot run here. These stand-ins
    keep its rules that the feed depends on (owner check, a photo before going live, editable states) and record
    how the feed called it; the service itself is covered by its own tests."""
    from types import SimpleNamespace

    from vendii.core import db

    sess.calls = []  # type: ignore[attr-defined]

    async def _own(conn, ctx, lid):
        row = await db.fetch_one(conn, "SELECT id, account_id, status FROM listing.listings WHERE id = :l", {"l": lid})
        if row is None or row["account_id"] != ctx.actor.account_id:
            raise Forbidden("you cannot change this listing")
        return row

    async def create(settings, ctx, body):
        lid = uuid.uuid4()
        async with db.transaction(ctx) as conn:
            await db.execute(conn, """
                INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
                  transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
                  price_currency, price_period, location_id, attributes)
                VALUES (:id, :a, :u, :st, 'real_estate', :c, :tx, 9998, 'AL', :t, :d, :loc, :pa, :pc, :pp, :l,
                        CAST(:attrs AS jsonb))""",
                {"id": lid, "a": ctx.actor.account_id, "u": ctx.actor.user_id, "st": body.seller_type,
                 "c": body.category_id, "tx": body.transaction_type, "t": body.title, "d": body.description,
                 "loc": body.original_locale, "pa": body.price.amount, "pc": body.price.currency,
                 "pp": body.price.period, "l": body.location.location_id, "attrs": db.jsonb(body.attributes)})
        sess.calls.append(("create", lid))
        return SimpleNamespace(id=lid)

    async def update(settings, ctx, lid, patch):
        async with db.transaction(ctx) as conn:
            cur = await _own(conn, ctx, lid)
            if cur["status"] not in {"draft", "rejected", "active", "paused", "expired"}:
                raise ValidationFailed("not editable", code="not_editable")
            await db.execute(conn, "UPDATE listing.listings SET title = :t, attributes = CAST(:a AS jsonb) WHERE id = :l",
                             {"t": patch.title, "a": db.jsonb(patch.attributes), "l": lid})
        sess.calls.append(("update", lid))

    async def publish(settings, ctx, lid, *, notify_owner=True):
        async with db.transaction(ctx) as conn:
            await _own(conn, ctx, lid)
            if not await db.fetch_val(conn, "SELECT count(*) FROM listing.listing_media WHERE listing_id = :l", {"l": lid}):
                raise ValidationFailed("the listing is not ready to publish",
                                       details={"fields": [{"field": "media", "code": "required"}]})
            await db.execute(conn, "UPDATE listing.listings SET status = 'active', status_reason = NULL, "
                                   "published_at = now(), expires_at = now() + interval '30 days' WHERE id = :l", {"l": lid})
        sess.calls.append(("publish", lid, notify_owner))

    async def change_status(settings, ctx, lid, body):
        async with db.transaction(ctx) as conn:
            await _own(conn, ctx, lid)
            await db.execute(conn, "UPDATE listing.listings SET status = :s, status_reason = :r WHERE id = :l",
                             {"s": body.status, "r": body.reason, "l": lid})
        sess.calls.append(("status", lid, body.status))

    async def attach_media(settings, ctx, lid, body):
        async with db.transaction(ctx) as conn:
            await _own(conn, ctx, lid)
            await db.execute(conn, "DELETE FROM listing.listing_media WHERE listing_id = :l", {"l": lid})
            for pos, aid in enumerate(body.asset_ids):
                await db.execute(conn, "INSERT INTO listing.listing_media (listing_id, asset_id, position, is_cover) "
                                       "VALUES (:l, :a, :p, :c)", {"l": lid, "a": aid, "p": pos, "c": pos == 0})
        sess.calls.append(("media", lid, len(body.asset_ids)))

    async def renew(settings, ctx, lid):
        sess.calls.append(("renew", lid))

    async def no_search(conn, lid):
        return None

    for name, fn in (("create", create), ("update", update), ("publish", publish), ("change_status", change_status),
                     ("attach_media", attach_media), ("renew", renew), ("show_in_search", no_search)):
        monkeypatch.setattr(listing_service, name, fn)


def _feed_row(s, feed_id) -> dict:
    return s.query(f"SELECT * FROM listing.feeds WHERE id = '{feed_id}'", None)[0]


def _item(s, feed_id, ext) -> dict:
    rows = s.query(f"SELECT * FROM listing.feed_items WHERE feed_id = '{feed_id}' AND external_id = '{ext}'", None)
    return rows[0] if rows else {}


def _listing(s, lid) -> dict:
    return s.query(f"SELECT * FROM listing.listings WHERE id = '{lid}'", None)[0]


def _tick_due(s, feed_id) -> dict:
    """Run one feed the way the worker does (claim, run, attach photos)."""
    s.run(f"UPDATE listing.feeds SET next_run_at = now() - interval '1 minute', locked_until = NULL WHERE id = '{feed_id}'")
    run(feeds.tick(None))
    return s.query(f"SELECT * FROM listing.feed_runs WHERE feed_id = '{feed_id}' ORDER BY started_at DESC, id DESC LIMIT 1",
                   None)[0]


def _photos_ready(s, feed_id, ext) -> None:
    s.run(f"UPDATE media.assets SET status = 'ready', mime_type = 'image/jpeg', sha256 = md5(id::text) "
          f"WHERE id IN (SELECT unnest(pending_assets) FROM listing.feed_items WHERE feed_id = '{feed_id}' "
          f"AND external_id = '{ext}')")


def _connect(s, **kw) -> uuid.UUID:
    body = feeds.FeedIn(name="Our website", url=URL, **kw)
    return uuid.UUID(str(run(feeds.create_feed(MGR_CTX, body))["id"]))


# --- connecting a feed ------------------------------------------------------------------------------------------

def test_only_managers_connect_public_feeds(s) -> None:
    with pytest.raises(Forbidden):
        run(feeds.create_feed(AGENT_CTX, feeds.FeedIn(name="x", url=URL)))
    with pytest.raises(NotFound):   # a person, not an agency
        run(feeds.create_feed(ctx(OUTSIDER, OUT_ACC), feeds.FeedIn(name="x", url=URL)))
    with pytest.raises(ValidationFailed) as e:
        run(feeds.create_feed(MGR_CTX, feeds.FeedIn(name="x", url="http://10.0.0.5/feed.xml")))
    assert e.value.code == "import_private_address"
    with pytest.raises(ValidationFailed):
        run(feeds.create_feed(MGR_CTX, feeds.FeedIn(name="x", url="https://localhost/feed.xml")))
    feed_id = _connect(s)
    with pytest.raises(Conflict):
        _connect(s)
    for n in range(2):
        run(feeds.create_feed(MGR_CTX, feeds.FeedIn(name=f"f{n}", url=f"https://feeds.agency.example/{n}.csv")))
    with pytest.raises(QuotaExceeded):
        run(feeds.create_feed(MGR_CTX, feeds.FeedIn(name="f4", url="https://feeds.agency.example/4.csv")))
    listed = run(feeds.list_feeds(MGR_CTX))
    assert len(listed["feeds"]) == 3 and listed["limit"] == 3
    assert _feed_row(s, feed_id)["run_requested"] is True   # read right away by the worker
    with pytest.raises(Forbidden):
        run(feeds.list_feeds(AGENT_CTX))


# --- a run ------------------------------------------------------------------------------------------------------

def test_feed_creates_listings_then_publishes_once_photos_are_in(s) -> None:
    s.files[URL] = xml(apartment("A-1", extra="<agent_email>ANA@agency.test</agent_email>"),
                       "<listing id='A-2'><category>boat</category><transaction>sale</transaction>"
                       "<title>Varka e shpejte</title><images><image>https://x.example/b.jpg</image></images></listing>",
                       apartment("A-3", photos=0),
                       "<listing><title>no id</title></listing>")
    feed_id = _connect(s)
    r = _tick_due(s, feed_id)
    assert (r["status"], r["created"], r["failed"], r["items"]) == ("partial", 1, 2, 4)
    assert {e["code"] for e in r["errors"]} >= {"no_id", "bad_category", "no_photos"}
    assert _item(s, feed_id, "A-2")["error_code"] == "bad_category"
    assert _item(s, feed_id, "A-3")["error_code"] == "no_photos"

    a1 = _item(s, feed_id, "A-1")
    lid = a1["listing_id"]
    row = _listing(s, lid)
    assert row["status"] == "draft" and row["seller_type"] == "agency" and row["account_id"] == AG_ACC
    assert row["price_amount"] == 18_500_000 and row["attributes"] == {"bedrooms": 2, "area_m2": 96.0}
    assert row["agent_user_id"] == AGENT   # matched by e-mail, case ignored
    assert len(a1["pending_assets"]) == 2 and a1["publish_wanted"] is True

    run(feeds.attach_ready_photos(SETTINGS))   # still copying: nothing happens
    assert _listing(s, lid)["status"] == "draft"
    _photos_ready(s, feed_id, "A-1")
    assert run(feeds.attach_ready_photos(SETTINGS)) == 1
    assert _listing(s, lid)["status"] == "active"
    assert s.query(f"SELECT count(*) AS n FROM listing.listing_media WHERE listing_id = '{lid}'", None)[0]["n"] == 2
    assert _item(s, feed_id, "A-1")["pending_assets"] == [] and _item(s, feed_id, "A-1")["error_code"] is None
    assert ("publish", lid, False) in s.calls   # the feed page reports bulk publishing, not the bell

    problems = run(feeds.items(MGR_CTX, feed_id, problems_only=True))
    assert {p["external_id"] for p in problems} == {"A-2", "A-3"}
    assert _feed_row(s, feed_id)["status"] == "active" and _feed_row(s, feed_id)["run_requested"] is False


def test_changes_pauses_and_comebacks_follow_the_file(s) -> None:
    s.files[URL] = xml(apartment("A-1"), apartment("A-9", title="Apartament ne Komuna e Parisit"))
    feed_id = _connect(s)
    _tick_due(s, feed_id)
    for ext in ("A-1", "A-9"):
        _photos_ready(s, feed_id, ext)
    run(feeds.attach_ready_photos(SETTINGS))
    lid = _item(s, feed_id, "A-1")["listing_id"]
    assert _listing(s, lid)["status"] == "active"

    r = _tick_due(s, feed_id)   # same file
    assert (r["unchanged"], r["updated"], r["created"]) == (2, 0, 0)

    s.files[URL] = xml(apartment("A-1", title="Apartament 2+1 i rinovuar"), apartment("A-9", title="Apartament ne Komuna e Parisit"))
    r = _tick_due(s, feed_id)
    assert r["updated"] == 1 and _listing(s, lid)["title"] == "Apartament 2+1 i rinovuar"

    s.files[URL] = xml(apartment("A-9", title="Apartament ne Komuna e Parisit"))   # A-1 sold elsewhere
    r = _tick_due(s, feed_id)
    assert r["removed"] == 1
    row = _listing(s, lid)
    assert (row["status"], row["status_reason"]) == ("paused", "feed_removed")
    assert _item(s, feed_id, "A-1")["removed_by_feed"] is True

    s.files[URL] = xml(apartment("A-1", title="Apartament 2+1 i rinovuar"), apartment("A-9", title="Apartament ne Komuna e Parisit"))
    r = _tick_due(s, feed_id)
    assert _listing(s, lid)["status"] == "active" and _item(s, feed_id, "A-1")["removed_by_feed"] is False

    # Paused by the agency itself: the feed leaves it alone even if the text changes.
    s.run(f"UPDATE listing.listings SET status = 'paused', status_reason = NULL WHERE id = '{lid}'")
    s.files[URL] = xml(apartment("A-1", title="Apartament 2+1 me ballkon"), apartment("A-9", title="Apartament ne Komuna e Parisit"))
    _tick_due(s, feed_id)
    assert _listing(s, lid)["status"] == "paused"

    # Listings the feed did not create are never touched.
    other = s.query("SELECT id FROM listing.listings WHERE account_id = '" + str(AG_ACC) + "' AND id <> '" + str(lid)
                    + "'", None)
    assert all(_item(s, feed_id, "A-9")["listing_id"] == o["id"] for o in other)


def test_a_shrunken_file_pauses_nothing(s) -> None:
    feed_id = _connect(s)
    s.files[URL] = xml(*(apartment(f"B-{n}", title=f"Apartament numer {n}") for n in range(12)))
    _tick_due(s, feed_id)
    for n in range(12):
        _photos_ready(s, feed_id, f"B-{n}")
    run(feeds.attach_ready_photos(SETTINGS))
    live = s.query(f"SELECT count(*) AS n FROM listing.listings WHERE account_id = '{AG_ACC}' AND status = 'active'", None)
    assert live[0]["n"] == 12
    s.files[URL] = xml(apartment("B-0", title="Apartament numer 0"))   # a broken export with one listing
    r = _tick_due(s, feed_id)
    assert r["removed"] == 0 and any(e["code"] == "shrink_guard" for e in r["errors"])
    live = s.query(f"SELECT count(*) AS n FROM listing.listings WHERE account_id = '{AG_ACC}' AND status = 'active'", None)
    assert live[0]["n"] == 12


def test_failing_feed_backs_off_and_tells_the_agency_once(s) -> None:
    feed_id = _connect(s)   # no file served: every read fails
    for _ in range(4):
        r = _tick_due(s, feed_id)
        assert r["status"] == "failed"
    row = _feed_row(s, feed_id)
    assert row["status"] == "failing" and row["failures"] == 4 and row["last_error"].startswith("import_unreachable")
    notes = s.query(f"SELECT kind FROM notify.notifications WHERE account_id = '{AG_ACC}' AND kind = 'feed_failing'", None)
    assert len(notes) == 1
    s.files[URL] = b"<listings><nothing/></listings>"
    r = _tick_due(s, feed_id)
    assert r["status"] == "failed" and r["error"].startswith("feed_empty")
    s.files[URL] = xml(apartment("C-1"))
    _tick_due(s, feed_id)
    assert _feed_row(s, feed_id)["status"] == "active" and _feed_row(s, feed_id)["failures"] == 0


def test_manager_leaving_stops_the_feed(s) -> None:
    s.files[URL] = xml(apartment("A-1"))
    feed_id = _connect(s)
    s.run(f"UPDATE identity.organization_members SET removed_at = now() WHERE user_id = '{MANAGER}'")
    r = _tick_due(s, feed_id)
    assert r["status"] == "failed" and "feed_owner_left" in r["error"]
    assert _feed_row(s, feed_id)["status"] == "paused"
    assert s.query(f"SELECT count(*) AS n FROM listing.feed_items WHERE feed_id = '{feed_id}'", None)[0]["n"] == 0


def test_manual_run_pause_and_delete(s) -> None:
    s.files[URL] = xml(apartment("A-1"))
    feed_id = _connect(s)
    with pytest.raises(Conflict):   # already waiting for the worker
        run(feeds.request_run(MGR_CTX, feed_id))
    _tick_due(s, feed_id)
    with pytest.raises(Conflict):
        run(feeds.request_run(MGR_CTX, feed_id))
    out = run(feeds.update_feed(MGR_CTX, feed_id, feeds.FeedPatch(paused=True, interval_hours=24)))
    assert out["status"] == "paused" and out["interval_hours"] == 24
    with pytest.raises(ValidationFailed):
        run(feeds.request_run(MGR_CTX, feed_id))
    lid = _item(s, feed_id, "A-1")["listing_id"]
    run(feeds.delete_feed(MGR_CTX, feed_id))
    assert _listing(s, lid)["deleted_at"] is None   # the listings stay


# --- leads --------------------------------------------------------------------------------------------------------

def _listing_for_leads(s, *, agent: uuid.UUID | None) -> uuid.UUID:
    lid = uuid.uuid4()
    s.run(f"""
      INSERT INTO listing.listings (id, account_id, created_by_user_id, agent_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount, price_currency,
        status, published_at, attributes, location_id)
      SELECT '{lid}', '{AG_ACC}', '{MANAGER}', {f"'{agent}'" if agent else 'NULL'}, 'agency', 'real_estate', c.id, 'sale',
        9998, 'AL', 'Vile ne Petrele {lid.hex[:4]}', 'Vile', 'sq', 30000000, 'EUR', 'active', now(), '{{}}',
        (SELECT id FROM geo.locations WHERE path = CAST('al.tirana.tirana.blloku' AS ltree))
      FROM catalog.categories c WHERE c.path = 'real_estate.residential.apartments'""")
    return lid


def _chat(s, lid: uuid.UUID, buyer_acc: uuid.UUID) -> uuid.UUID:
    cid = uuid.uuid4()
    s.run(f"""
      INSERT INTO messaging.conversations (id, kind, listing_id, created_by_account_id, last_message_at)
        VALUES ('{cid}', 'listing', '{lid}', '{buyer_acc}', now());
      INSERT INTO messaging.participants (conversation_id, account_id, role) VALUES
        ('{cid}', '{buyer_acc}', 'buyer'), ('{cid}', '{AG_ACC}', 'seller'), ('{cid}', '{AGENT_ACC}', 'agent')""")
    return cid


def test_leads_board_stages_assignment_and_privacy(s) -> None:
    mine = _listing_for_leads(s, agent=AGENT)
    other = _listing_for_leads(s, agent=None)
    c1 = _chat(s, mine, BUYER_ACC)
    c2 = _chat(s, other, BUYER2_ACC)
    vid = uuid.uuid4()
    s.run(f"""
      INSERT INTO scheduling.appointments (id, kind, listing_id, organizer_account_id, host_account_id, time_range, timezone)
        VALUES ('{vid}', 'viewing', '{other}', '{BUYER2_ACC}', '{AG_ACC}',
                tstzrange(now() + interval '1 day', now() + interval '1 day 30 minutes'), 'Europe/Tirane')""")

    board = run(agency.leads(MGR_CTX))
    keys = {(x["source"], x["source_id"]) for x in board["items"]}
    assert keys == {("conversation", c1), ("conversation", c2), ("viewing", vid)}
    by = {x["source_id"]: x for x in board["items"]}
    assert by[c1]["assignee_user_id"] == AGENT and by[c1]["stage"] == "new"
    assert by[vid]["stage"] == "viewing" and by[c2]["assignee_user_id"] is None
    assert board["counts"]["new"] == 2 and board["can_assign"] is True
    assert "email" not in board["items"][0] and "buyer@b.test" not in str(board)

    agent_board = run(agency.leads(AGENT_CTX))
    assert [x["source_id"] for x in agent_board["items"]] == [c1] and agent_board["can_assign"] is False
    with pytest.raises(Forbidden):
        run(agency.leads(MEMBER_CTX))

    with pytest.raises(Forbidden):   # not theirs
        run(agency.update_lead(AGENT_CTX, "conversation", c2, agency.LeadPatch(stage="contacted")))
    with pytest.raises(Forbidden):   # agents do not hand leads around
        run(agency.update_lead(AGENT_CTX, "conversation", c1, agency.LeadPatch(assignee_user_id=MANAGER)))
    out = run(agency.update_lead(AGENT_CTX, "conversation", c1, agency.LeadPatch(stage="contacted", note="Called, wants Sat")))
    assert out["stage"] == "contacted" and out["note"] == "Called, wants Sat"

    with pytest.raises(ValidationFailed):
        run(agency.update_lead(MGR_CTX, "conversation", c2, agency.LeadPatch(assignee_user_id=OUTSIDER)))
    with pytest.raises(ValidationFailed):   # members are not sellers
        run(agency.update_lead(MGR_CTX, "conversation", c2, agency.LeadPatch(assignee_user_id=MEMBER)))
    run(agency.update_lead(MGR_CTX, "conversation", c2, agency.LeadPatch(assignee_user_id=AGENT, stage="offer")))
    notes = s.query(f"SELECT kind FROM notify.notifications WHERE account_id = '{AGENT_ACC}'", None)
    assert [n["kind"] for n in notes] == ["lead_assigned"]
    assert {x["source_id"] for x in run(agency.leads(AGENT_CTX))["items"]} == {c1, c2}
    assert [x["source_id"] for x in run(agency.leads(MGR_CTX, stage="offer"))["items"]] == [c2]
    assert [x["source_id"] for x in run(agency.leads(MGR_CTX, assignee="none"))["items"]] == [vid]

    foreign = _chat(s, _foreign_listing(s), BUYER_ACC)
    with pytest.raises(NotFound):   # someone else's conversation
        run(agency.update_lead(MGR_CTX, "conversation", foreign, agency.LeadPatch(stage="won")))

    csv_text = run(agency.leads_csv(MGR_CTX))
    assert csv_text.splitlines()[0].startswith("source,listing_code")
    assert "'=HYPERLINK" in csv_text and "\n=HYPERLINK" not in csv_text


def _foreign_listing(s) -> uuid.UUID:
    lid = uuid.uuid4()
    s.run(f"""
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, status, attributes,
        published_at, location_id)
      SELECT '{lid}', '{OUT_ACC}', '{OUTSIDER}', 'owner', 'real_estate', c.id, 'sale', 9998, 'AL', 'Not theirs', 'x',
        'sq', 'active', '{{}}', now(), (SELECT id FROM geo.locations WHERE path = CAST('al.tirana.tirana.blloku' AS ltree))
      FROM catalog.categories c WHERE c.path = 'real_estate.residential.apartments'""")
    return lid


# --- team ---------------------------------------------------------------------------------------------------------

def test_team_page_shows_only_people_who_opted_in(s) -> None:
    s.run(f"UPDATE identity.accounts SET is_public = true WHERE id = '{AG_ACC}'")
    a = _listing_for_leads(s, agent=AGENT)
    _listing_for_leads(s, agent=None)
    assert run(agency.public_team("prona_tirana")) == []
    run(agency.set_my_team_card(AGENT_CTX, agency.TeamMe(show_on_profile=True, title="Sales agent")))
    team = run(agency.public_team("prona_tirana"))
    assert [(p["name"], p["title"], p["active_listings"]) for p in team] == [("Ana Agent", "Sales agent", 1)]
    assert "email" not in team[0]
    with pytest.raises(Forbidden):
        run(agency.set_my_team_card(MEMBER_CTX, agency.TeamMe(show_on_profile=True)))

    with pytest.raises(Forbidden):
        run(agency.hide_member(AGENT_CTX, AGENT))
    run(agency.hide_member(MGR_CTX, AGENT))
    assert run(agency.public_team("prona_tirana")) == []

    with pytest.raises(ValidationFailed):
        run(agency.set_listing_agent(MGR_CTX, a, agency.AgentIn(user_id=OUTSIDER)))
    with pytest.raises(Forbidden):
        run(agency.set_listing_agent(AGENT_CTX, a, agency.AgentIn(user_id=AGENT)))
    with pytest.raises(NotFound):
        run(agency.set_listing_agent(MGR_CTX, _foreign_listing(s), agency.AgentIn(user_id=AGENT)))
    run(agency.set_listing_agent(MGR_CTX, a, agency.AgentIn(user_id=None)))
    assert _listing(s, a)["agent_user_id"] is None
