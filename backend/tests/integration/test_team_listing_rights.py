"""Inside a business account, who may change which listing.

Buyers see only the business. Inside it, owners, admins and managers change every listing; an agent changes only
the listings they handle (the colleague a manager assigned, else whoever posted it) and sees the rest read-only.
Checked on the shared gate every listing tool goes through and on the tools that check ownership themselves:
status (pause, sold, delete), promotion, the AI negotiator, offers, deals and mediation cases."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core import db  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Forbidden, NotFound  # noqa: E402
from vendii.modules.deal import service as deal_service  # noqa: E402
from vendii.modules.listing import mediation  # noqa: E402
from vendii.modules.listing import schemas as ls  # noqa: E402
from vendii.modules.listing import service as listing  # noqa: E402
from vendii.modules.negotiation import agents as neg_agents  # noqa: E402
from vendii.modules.negotiation import service as neg_service  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402
from vendii.modules.promotions import service as promotions  # noqa: E402


def _id(n: int) -> uuid.UUID:
    return uuid.UUID(f"00000000-0000-7000-8000-0000001a{n:04d}")


OWNER, ADMIN, MANAGER, ANA, BEN, MEMBER, SOLO = (_id(i) for i in range(1, 8))
ANA_ACC, BEN_ACC, SOLO_ACC = _id(11), _id(12), _id(13)
ORG, BIZ = _id(21), _id(22)
# Ana posted L_ANA; Ben posted L_BEN; the manager posted L_GIVEN and gave it to Ana; Ana posted L_MOVED and a
# manager moved it to Ben; nobody is assigned to L_NOBODY, which the manager posted.
L_ANA, L_BEN, L_GIVEN, L_MOVED, L_NOBODY, L_SOLO = (_id(31 + i) for i in range(6))


def ctx(user: uuid.UUID, account: uuid.UUID, *, kind: str = "user") -> RequestContext:
    return RequestContext(actor=Actor(kind=kind, user_id=user, account_id=account, locale="en"),  # type: ignore[arg-type]
                          trace_id="t", country="AL")


def at_biz(user: uuid.UUID) -> RequestContext:
    return ctx(user, BIZ)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    monkeypatch.setattr(notify_service, "push_realtime", quiet)
    monkeypatch.setattr(listing, "show_in_search", quiet)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    people = [(OWNER, "owner"), (ADMIN, "admin"), (MANAGER, "manager"), (ANA, "agent"), (BEN, "agent"),
              (MEMBER, "member")]
    users = ", ".join(f"('{u}', 'u{i}@biz.test', now())" for i, (u, _) in enumerate(people)) + f", ('{SOLO}', 'solo@x.test', now())"
    members = ", ".join(f"('{ORG}', '{u}', '{r}')" for u, r in people)

    def row(lid: uuid.UUID, acc: uuid.UUID, by: uuid.UUID, agent: uuid.UUID | None) -> str:
        return (f"SELECT '{lid}'::uuid, '{acc}'::uuid, '{by}'::uuid, {f"'{agent}'::uuid" if agent else 'NULL::uuid'}, "
                f"'agency', 'real_estate', c.id, 'sale', 9999, 'AL', 'Flat', 'Nice flat', 'en', 12000000, 'EUR', "
                f"12000000, l.id, 'active', now(), now() + interval '30 days', '{{}}'::jsonb "
                "FROM catalog.categories c, geo.locations l "
                "WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku'")

    listings = " UNION ALL ".join([
        row(L_ANA, BIZ, ANA, None), row(L_BEN, BIZ, BEN, None), row(L_GIVEN, BIZ, MANAGER, ANA),
        row(L_MOVED, BIZ, ANA, BEN), row(L_NOBODY, BIZ, MANAGER, None), row(L_SOLO, SOLO_ACC, SOLO, None)])
    sess.run(f"""
      INSERT INTO identity.users (id, email, email_verified_at) VALUES {users};
      INSERT INTO identity.organizations (id, kind, legal_name, country_code) VALUES ('{ORG}', 'real_estate_agency', 'Prona shpk', 'AL');
      INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code) VALUES ('{BIZ}', 'organization', '{ORG}', 'Prona', 'AL');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{ANA_ACC}', 'individual', '{ANA}', 'Ana Agent', 'AL'), ('{BEN_ACC}', 'individual', '{BEN}', 'Ben Agent', 'AL'),
        ('{SOLO_ACC}', 'individual', '{SOLO}', 'Solo Seller', 'AL');
      INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES {members};
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments'
        ON CONFLICT DO NOTHING;
      INSERT INTO listing.listings (id, account_id, created_by_user_id, agent_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, location_id, status, published_at, expires_at, attributes) {listings};
      INSERT INTO listing.stats (listing_id) SELECT id FROM listing.listings WHERE account_id IN ('{BIZ}', '{SOLO_ACC}');""")

    async def load(conn, listing_id, lock=False):  # the real loader needs PostGIS, which the vanilla DB lacks
        r = await db.fetch_one(conn, "SELECT id, account_id, managed_by_account_id, status, title, public_code "
                                     "FROM listing.listings WHERE id = :id AND deleted_at IS NULL", {"id": listing_id})
        if r is None:
            raise NotFound("listing not found")
        return r

    monkeypatch.setattr(listing, "_load", load)
    yield sess
    sess.rollback()
    sess.close()


def may(c: RequestContext, lid: uuid.UUID) -> bool:
    async def go():
        async with db.read_only() as conn:
            return await listing.may_handle(conn, c, lid)
    return run(go())


def role(c: RequestContext, lid: uuid.UUID, *, team: bool = True) -> str:
    async def go():
        async with db.read_only() as conn:
            row = await db.fetch_one(conn, "SELECT id, account_id, managed_by_account_id FROM listing.listings "
                                           "WHERE id = :l", {"l": lid})
            return await listing._role(conn, c, dict(row), "edit_listing", team=team)
    return run(go())


BIZ_LISTINGS = (L_ANA, L_BEN, L_GIVEN, L_MOVED, L_NOBODY)


def test_managers_change_every_listing_of_the_business(s) -> None:
    for boss in (OWNER, ADMIN, MANAGER):
        for lid in BIZ_LISTINGS:
            assert may(at_biz(boss), lid)
            assert role(at_biz(boss), lid) == "owner"


def test_an_agent_changes_only_the_listings_they_handle(s) -> None:
    # Ana posted L_ANA and was given L_GIVEN. L_MOVED was hers until a manager gave it to Ben.
    assert {lid for lid in BIZ_LISTINGS if may(at_biz(ANA), lid)} == {L_ANA, L_GIVEN}
    assert {lid for lid in BIZ_LISTINGS if may(at_biz(BEN), lid)} == {L_BEN, L_MOVED}
    with pytest.raises(Forbidden) as err:
        role(at_biz(ANA), L_BEN)
    assert err.value.code == "listing_not_yours"
    for lid in (L_MOVED, L_NOBODY):  # a listing nobody was given stays with the managers
        with pytest.raises(Forbidden):
            role(at_biz(ANA), lid)


def test_colleagues_still_read_every_listing_as_the_business(s) -> None:
    # Reading (the listing page as its owner sees it, its stats) is the business's; only changes are split.
    assert role(at_biz(ANA), L_BEN, team=False) == "owner"
    assert not may(at_biz(MEMBER), L_ANA)


def test_personal_accounts_staff_and_automation_are_unchanged(s) -> None:
    assert may(ctx(SOLO, SOLO_ACC), L_SOLO)
    assert role(ctx(SOLO, SOLO_ACC), L_SOLO) == "owner"
    with pytest.raises(Forbidden):  # another account still cannot touch it at all
        role(ctx(ANA, ANA_ACC), L_SOLO)
    assert may(ctx(ANA, BIZ, kind="agent"), L_BEN)  # the AI assistant answering for the business
    staff = RequestContext(actor=Actor(kind="staff", user_id=ANA, account_id=BIZ,
                                       staff_permissions=frozenset({"listings.write"})), trace_id="t", country="AL")
    assert role(staff, L_BEN) == "staff"


def test_status_changes_pause_sold_and_delete(s) -> None:
    with pytest.raises(Forbidden):
        run(listing.apply_status(at_biz(ANA), L_BEN, ls.StatusChange(status="paused")))
    with pytest.raises(Forbidden):
        run(listing.apply_status(at_biz(ANA), L_BEN, ls.StatusChange(status="archived")))
    assert s.run(f"SELECT status FROM listing.listings WHERE id = '{L_BEN}'") == "active"

    run(listing.apply_status(at_biz(ANA), L_ANA, ls.StatusChange(status="paused")))
    run(listing.apply_status(at_biz(ANA), L_GIVEN, ls.StatusChange(status="sold")))
    run(listing.apply_status(at_biz(MANAGER), L_BEN, ls.StatusChange(status="archived")))
    assert s.run(f"SELECT string_agg(status, ',' ORDER BY id) FROM listing.listings WHERE id IN "
                 f"('{L_ANA}', '{L_BEN}', '{L_GIVEN}')") == "paused,archived,sold"


def test_my_listings_shows_everything_and_says_what_each_person_may_change(s) -> None:
    rows = {r["id"]: r for r in run(listing.my_listings(at_biz(ANA), None, 50, None))}
    assert set(rows) == set(BIZ_LISTINGS)
    assert {lid for lid, r in rows.items() if r["can_manage"]} == {L_ANA, L_GIVEN}
    assert rows[L_MOVED]["handler_user_id"] == BEN and rows[L_MOVED]["handler_name"] == "Ben Agent"

    mine = run(listing.my_listings(at_biz(ANA), None, 50, None, mine_only=True))
    assert {r["id"] for r in mine} == {L_ANA, L_GIVEN}

    boss = run(listing.my_listings(at_biz(MANAGER), None, 50, None))
    assert all(r["can_manage"] for r in boss)
    assert all(r["can_manage"] for r in run(listing.my_listings(ctx(SOLO, SOLO_ACC), None, 50, None)))


def test_promotion_pick_and_the_ai_negotiator_follow_the_same_rule(s) -> None:
    with pytest.raises(Forbidden):
        run(promotions.save_pick(at_biz(ANA), L_BEN, {"tier": "top"}))
    assert run(promotions.save_pick(at_biz(ANA), L_ANA, {"tier": "top"}))["pick"] == {"tier": "top"}
    assert run(promotions.save_pick(at_biz(OWNER), L_BEN, None))["pick"] is None

    async def own(c: RequestContext, lid: uuid.UUID):
        async with db.read_only() as conn:
            return await neg_agents._own_listing(conn, c, lid)

    with pytest.raises(Forbidden):
        run(own(at_biz(ANA), L_BEN))
    assert run(own(at_biz(ANA), L_GIVEN))["id"] == L_GIVEN
    assert run(own(at_biz(ADMIN), L_BEN))["id"] == L_BEN


def test_offers_and_deals_on_the_seller_side(s) -> None:
    async def neg(c: RequestContext, lid: uuid.UUID, side: str):
        async with db.read_only() as conn:
            await neg_service._seller_handler(conn, c, {"listing_id": lid}, side)

    async def deal(c: RequestContext, lid: uuid.UUID, side: str):
        async with db.read_only() as conn:
            await deal_service._seller_handler(conn, c, {"listing_id": lid}, side)

    for check in (neg, deal):
        with pytest.raises(Forbidden):
            run(check(at_biz(ANA), L_BEN, "seller"))
        run(check(at_biz(BEN), L_BEN, "seller"))
        run(check(at_biz(MANAGER), L_BEN, "seller"))
        run(check(ctx(SOLO, SOLO_ACC), L_BEN, "buyer"))  # the buyer's side is not the business's to split


def test_mediation_cases_go_to_the_colleague_who_handles_the_home(s) -> None:
    case = {"client_account_id": SOLO_ACC, "owner_account_id": BIZ, "broker_account_id": None, "listing_id": L_BEN}

    async def side(c: RequestContext):
        async with db.read_only() as conn:
            return await mediation._side_of(conn, c, case)

    assert run(side(at_biz(BEN))) == "listing"
    assert run(side(at_biz(MANAGER))) == "listing"
    assert run(side(ctx(SOLO, SOLO_ACC))) == "client"
    with pytest.raises(NotFound):
        run(side(at_biz(ANA)))
