"""New projects end to end: a developer's manager builds a project, links units (their own property listings only),
can't publish it until buyers have what they need, posts construction updates that move the progress, and the public
page shows the units, the "from" price and the developer. Staff can hide a project, which the developer can't undo."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, NotFound, QuotaExceeded, ValidationFailed  # noqa: E402
from vendii.modules.admin import hooks  # noqa: E402
from vendii.modules.listing import projects as pj  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

BOSS, AGENT, OTHER, STAFF = (uuid.UUID(f"00000000-0000-7000-8000-0000000e000{i}") for i in range(1, 5))
DEV_ACC, OTHER_ACC, SHOP_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000e001{i}") for i in range(1, 4))
DEV_ORG, SHOP_ORG = uuid.UUID("00000000-0000-7000-8000-0000000e0021"), uuid.UUID("00000000-0000-7000-8000-0000000e0022")
PHOTOS = [uuid.UUID(f"00000000-0000-7000-8000-0000000e003{i}") for i in range(1, 6)]
OTHER_PHOTO = uuid.UUID("00000000-0000-7000-8000-0000000e0041")


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t",
                          country="AL")


BOSS_CTX, AGENT_CTX, OTHER_CTX = ctx(BOSS, DEV_ACC), ctx(AGENT, DEV_ACC), ctx(OTHER, OTHER_ACC)
STAFF_CTX = RequestContext(actor=Actor(kind="user", user_id=STAFF, staff_permissions=frozenset({"*"}), locale="en"),
                           trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    monkeypatch.setattr(notify_service, "push_realtime", quiet)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    photos = ", ".join(f"('{p}', '{DEV_ACC}', '{BOSS}', 'image', 'listing', 'k/{p}', 'image/jpeg', 10, 'ready', md5('{p}'))"
                       for p in PHOTOS)
    sess.run(f"""
      INSERT INTO identity.users (id, email, email_verified_at) VALUES
        ('{BOSS}', 'boss@dev.test', now()), ('{AGENT}', 'agent@dev.test', now()), ('{OTHER}', 'o@o.test', now()),
        ('{STAFF}', 'staff@vendii.test', now());
      INSERT INTO identity.organizations (id, kind, legal_name, country_code, verified_at) VALUES
        ('{DEV_ORG}', 'developer', 'Ndertimi Shqiptar shpk', 'AL', now()), ('{SHOP_ORG}', 'store', 'Dyqani shpk', 'AL', NULL);
      INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code, handle) VALUES
        ('{DEV_ACC}', 'organization', '{DEV_ORG}', 'Ndertimi', 'AL', 'ndertimi'),
        ('{SHOP_ACC}', 'organization', '{SHOP_ORG}', 'Dyqani', 'AL', 'dyqani');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{OTHER_ACC}', 'individual', '{OTHER}', 'Someone Else', 'AL');
      INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES
        ('{DEV_ORG}', '{BOSS}', 'owner'), ('{DEV_ORG}', '{AGENT}', 'agent'), ('{SHOP_ORG}', '{BOSS}', 'owner');
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes, status, sha256)
        VALUES {photos},
        ('{OTHER_PHOTO}', '{OTHER_ACC}', '{OTHER}', 'image', 'listing', 'k/other', 'image/jpeg', 10, 'ready', 'x');
      INSERT INTO media.variants (asset_id, variant, storage_key)
        SELECT id, v, storage_key || '/' || v FROM media.assets, unnest(ARRAY['thumb_320','card_640','full_1600']) v
         WHERE id = ANY(ARRAY[{", ".join(f"'{p}'" for p in PHOTOS)}]::uuid[]);
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9997, '{{}}', '{{}}' FROM catalog.categories WHERE path IN ('real_estate.residential.apartments', 'vehicles.cars')
        ON CONFLICT DO NOTHING;""")
    yield sess
    sess.rollback()
    sess.close()


def _unit(s, account: uuid.UUID, user: uuid.UUID, *, price: int | None, bedrooms: int, status: str = "active",
          sector: str = "real_estate") -> uuid.UUID:
    lid = uuid.uuid4()
    s.run(f"""
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount, price_currency,
        status, published_at, attributes, location_id)
      SELECT '{lid}', '{account}', '{user}', 'developer', '{sector}', c.id, 'sale', 9997, 'AL', 'Apartament {lid.hex[:4]}',
        'Apartament i ri', 'sq', {price if price else 'NULL'}, {"'EUR'" if price else 'NULL'}, '{status}',
        {'now()' if status != 'draft' else 'NULL'}, '{{"bedrooms": {bedrooms}, "area_m2": 85}}',
        (SELECT id FROM geo.locations WHERE path = CAST('al.tirana.tirana.blloku' AS ltree))
      FROM catalog.categories c WHERE c.path = '{"real_estate.residential.apartments" if sector == "real_estate"
                                                 else "vehicles.cars"}'""")
    return lid


def _blloku(s) -> uuid.UUID:
    return s.query("SELECT id FROM geo.locations WHERE path = CAST('al.tirana.tirana.blloku' AS ltree)", None)[0]["id"]


def _ready_project(s, name: str = "Rezidenca Liqeni") -> dict:
    return run(pj.create_project(BOSS_CTX, pj.ProjectIn(
        name=name, summary="Apartamente 1+1 deri 3+1 prane Liqenit Artificial, me parkim nentoke.",
        location_id=_blloku(s), stage="under_construction", handover_on=date(2028, 6, 30), photo_ids=PHOTOS[:3],
        amenities=["pool", "underground_parking"], lat=41.3165, lng=19.8186,
        payment_plan=[{"label": "Ne nenshkrim", "percent": 30}, {"label": "Ne dorezim", "percent": 70}])))


def test_only_developers_and_agencies_managers_make_projects(s) -> None:
    with pytest.raises(Forbidden) as e:
        run(pj.create_project(ctx(BOSS, SHOP_ACC), pj.ProjectIn(name="Dyqani i ri")))
    assert e.value.code == "projects_not_for_kind"
    with pytest.raises(Forbidden):
        run(pj.create_project(AGENT_CTX, pj.ProjectIn(name="Kulla")))
    with pytest.raises(NotFound):
        run(pj.create_project(OTHER_CTX, pj.ProjectIn(name="Kulla")))


def test_create_gives_a_unique_readable_address(s) -> None:
    a = run(pj.create_project(BOSS_CTX, pj.ProjectIn(name="Kulla e Re")))
    b = run(pj.create_project(BOSS_CTX, pj.ProjectIn(name="Kulla  e re!")))
    c = run(pj.create_project(BOSS_CTX, pj.ProjectIn(name="برج")))
    assert (a["slug"], b["slug"], c["slug"]) == ("kulla-e-re", "kulla-e-re-2", "project")
    assert a["status"] == "draft" and a["country_code"] == "AL"
    assert set(a["missing"]) == {"location", "photos", "description", "handover_on"}


def test_photos_must_be_the_accounts_own(s) -> None:
    p = run(pj.create_project(BOSS_CTX, pj.ProjectIn(name="Kulla")))
    with pytest.raises(ValidationFailed) as e:
        run(pj.update_project(BOSS_CTX, p["id"], pj.ProjectPatch(photo_ids=[OTHER_PHOTO])))
    assert e.value.code == "bad_media"


def test_publish_needs_what_buyers_ask_first(s) -> None:
    p = run(pj.create_project(BOSS_CTX, pj.ProjectIn(name="Kulla", photo_ids=PHOTOS[:2])))
    with pytest.raises(ValidationFailed) as e:
        run(pj.publish(BOSS_CTX, p["id"]))
    assert e.value.code == "project_incomplete" and "photos" in e.value.details["missing"]
    p = _ready_project(s)
    out = run(pj.publish(BOSS_CTX, p["id"]))
    assert out["status"] == "published" and out["published_at"] is not None
    with pytest.raises(ValidationFailed):  # a public project can't lose its photos
        run(pj.update_project(BOSS_CTX, p["id"], pj.ProjectPatch(photo_ids=PHOTOS[:1])))
    assert run(pj.unpublish(BOSS_CTX, p["id"]))["status"] == "draft"


def test_units_are_own_property_listings_and_one_project_each(s) -> None:
    p = _ready_project(s)
    q = _ready_project(s, "Kulla Dy")
    u1 = _unit(s, DEV_ACC, BOSS, price=9_500_000, bedrooms=1)
    u2 = _unit(s, DEV_ACC, BOSS, price=14_000_000, bedrooms=3)
    theirs = _unit(s, OTHER_ACC, OTHER, price=1, bedrooms=1)
    car = _unit(s, DEV_ACC, BOSS, price=1, bedrooms=0, sector="vehicles")
    for bad in (theirs, car):
        with pytest.raises(ValidationFailed) as e:
            run(pj.set_units(BOSS_CTX, p["id"], pj.UnitsIn(listing_ids=[u1, bad])))
        assert e.value.code == "bad_units"
    out = run(pj.set_units(BOSS_CTX, p["id"], pj.UnitsIn(listing_ids=[u1, u2])))
    assert {u["id"] for u in out["units"]} == {u1, u2}
    with pytest.raises(Conflict):
        run(pj.set_units(BOSS_CTX, q["id"], pj.UnitsIn(listing_ids=[u1])))
    out = run(pj.set_units(BOSS_CTX, p["id"], pj.UnitsIn(listing_ids=[u2])))  # u1 is let go
    assert [u["id"] for u in out["units"]] == [u2]
    assert s.query(f"SELECT project_id FROM listing.listings WHERE id = '{u1}'", None)[0]["project_id"] is None
    run(pj.set_units(BOSS_CTX, p["id"], pj.UnitsIn(listing_ids=[])))
    assert s.query(f"SELECT count(*) AS n FROM listing.listings WHERE project_id = '{p['id']}'", None)[0]["n"] == 0


def test_updates_move_progress_only_when_newest(s) -> None:
    p = _ready_project(s)
    run(pj.add_update(BOSS_CTX, p["id"], pj.UpdateIn(happened_on=date(2026, 10, 1), title="Themelet perfunduan",
                                                     progress=20)))
    out = run(pj.add_update(BOSS_CTX, p["id"], pj.UpdateIn(happened_on=date(2026, 12, 1), title="Kati i 5",
                                                           progress=45, photo_ids=[PHOTOS[3]])))
    assert out["progress"] == 45
    out = run(pj.add_update(BOSS_CTX, p["id"], pj.UpdateIn(happened_on=date(2026, 9, 1), title="Leja u mor",
                                                           progress=5)))
    assert out["progress"] == 45  # an older update added late changes nothing
    assert [u["title"] for u in out["updates"]] == ["Kati i 5", "Themelet perfunduan", "Leja u mor"]
    with pytest.raises(ValidationFailed):
        run(pj.add_update(BOSS_CTX, p["id"], pj.UpdateIn(happened_on=date(2026, 9, 2), title="Foto",
                                                         photo_ids=[OTHER_PHOTO])))
    gone = run(pj.delete_update(BOSS_CTX, p["id"], out["updates"][2]["id"]))
    assert len(gone["updates"]) == 2
    with pytest.raises(NotFound):
        run(pj.delete_update(BOSS_CTX, p["id"], out["updates"][2]["id"]))


def test_public_page_and_list(s) -> None:
    p = _ready_project(s)
    u1 = _unit(s, DEV_ACC, BOSS, price=9_500_000, bedrooms=1)
    u2 = _unit(s, DEV_ACC, BOSS, price=14_000_000, bedrooms=3)
    hidden_unit = _unit(s, DEV_ACC, BOSS, price=1_000_000, bedrooms=2, status="draft")
    run(pj.set_units(BOSS_CTX, p["id"], pj.UnitsIn(listing_ids=[u1, u2, hidden_unit])))
    with pytest.raises(NotFound):  # a draft project has no public page
        run(pj.public_project(OTHER_CTX, p["slug"]))
    assert run(pj.project_of_listing(s.query(f"SELECT public_code FROM listing.listings WHERE id = '{u1}'",
                                             None)[0]["public_code"])) is None
    run(pj.publish(BOSS_CTX, p["id"]))
    page = run(pj.public_project(OTHER_CTX, p["slug"]))
    assert page["price_from"] == {"amount": 9_500_000, "currency": "EUR"}  # the draft unit's lower price isn't shown
    assert page["bedrooms"] == [1, 3] and page["units_available"] == 2 and len(page["units"]) == 2
    assert page["developer"]["handle"] == "ndertimi" and page["developer"]["verified"] is True
    assert page["location"]["path"] == "al.tirana.tirana.blloku" and len(page["photos"]) == 3
    assert [s_["percent"] for s_ in page["payment_plan"]] == [30, 70] and page["amenities"] == ["pool", "underground_parking"]
    assert page["point"] == {"lat": 41.3165, "lng": 19.8186}
    code = s.query(f"SELECT public_code FROM listing.listings WHERE id = '{u1}'", None)[0]["public_code"]
    assert run(pj.project_of_listing(code))["slug"] == p["slug"]
    listed = run(pj.public_projects(OTHER_CTX, country="al", location="al.tirana", stage=None, handover_by=2028,
                                    developer="ndertimi", limit=10, offset=0))
    assert listed["total"] == 1 and listed["items"][0]["slug"] == p["slug"]
    assert run(pj.public_projects(OTHER_CTX, country=None, location=None, stage=None, handover_by=2027,
                                  developer=None, limit=10, offset=0))["total"] == 0
    with pytest.raises(ValidationFailed):
        run(pj.public_projects(OTHER_CTX, country=None, location="al'; drop", stage=None, handover_by=None,
                               developer=None, limit=10, offset=0))


def test_staff_hide_blocks_republish_and_restore_brings_it_back(s) -> None:
    p = _ready_project(s)
    run(pj.publish(BOSS_CTX, p["id"]))
    row = s.query(f"SELECT * FROM listing.projects WHERE id = '{p['id']}'", None)[0]
    assert run(hooks.ACTIONS[("projects", "hide")](None, STAFF_CTX, row, "Fotot nuk jane te projektit")) == "hidden"
    with pytest.raises(NotFound):
        run(pj.public_project(OTHER_CTX, p["slug"]))
    with pytest.raises(Forbidden) as e:
        run(pj.publish(BOSS_CTX, p["id"]))
    assert e.value.code == "project_hidden"
    with pytest.raises(Forbidden):
        run(pj.delete_project(BOSS_CTX, p["id"]))
    note = s.query(f"SELECT kind FROM notify.notifications WHERE account_id = '{DEV_ACC}' ORDER BY created_at DESC LIMIT 1",
                   None)
    assert note and note[0]["kind"] == "project_hidden"
    row = s.query(f"SELECT * FROM listing.projects WHERE id = '{p['id']}'", None)[0]
    assert run(hooks.ACTIONS[("projects", "restore")](None, STAFF_CTX, row, None)) == "published"


def test_limit_and_delete_keeps_units(s) -> None:
    s.run("INSERT INTO admin.settings (key, value, description) VALUES ('projects.max_per_account', '1', 't') "
          "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value")
    p = _ready_project(s)
    with pytest.raises(QuotaExceeded):
        run(pj.create_project(BOSS_CTX, pj.ProjectIn(name="Kulla Tjeter")))
    u = _unit(s, DEV_ACC, BOSS, price=9_000_000, bedrooms=2)
    run(pj.set_units(BOSS_CTX, p["id"], pj.UnitsIn(listing_ids=[u])))
    run(pj.delete_project(BOSS_CTX, p["id"]))
    assert s.query(f"SELECT project_id, deleted_at FROM listing.listings WHERE id = '{u}'", None)[0] == \
        {"project_id": None, "deleted_at": None}
    with pytest.raises(NotFound):
        run(pj.get_my_project(BOSS_CTX, p["id"]))
