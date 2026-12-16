"""Owner Dashboard service end-to-end on PostgreSQL: the real service, hooks and actions code,
inside a transaction that is rolled back after each test."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed  # noqa: E402
from vendii.modules.admin import service, sqlgen  # noqa: E402
from vendii.modules.admin.model import encode_key  # noqa: E402

OWNER_ID = uuid.UUID("00000000-0000-7000-8000-0000000a0001")
MOD_ID = uuid.UUID("00000000-0000-7000-8000-0000000a0002")
SELLER_ID = uuid.UUID("00000000-0000-7000-8000-0000000a0003")


def ctx(user: uuid.UUID, perms: set[str]) -> RequestContext:
    return RequestContext(actor=Actor(kind="staff", user_id=user, staff_permissions=frozenset(perms)), trace_id="test")


OWNER = ctx(OWNER_ID, {"*"})
MODERATOR = ctx(MOD_ID, {"listings.write", "trust.write", "users.read", "catalog.read"})


@pytest.fixture
def s(monkeypatch):
    monkeypatch.setattr(sqlgen, "POSTGIS", False)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{OWNER_ID}', 'owner@t.v'), ('{MOD_ID}', 'mod@t.v'),
        ('{SELLER_ID}', 'seller@t.v');
      INSERT INTO identity.accounts (kind, user_id, display_name) VALUES ('individual', '{SELLER_ID}', 'Seller');
      INSERT INTO admin.staff_members (user_id, role_key) VALUES ('{OWNER_ID}', 'owner');
      INSERT INTO identity.refresh_tokens (user_id, token_hash, family_id, expires_at)
        VALUES ('{SELLER_ID}', 'h1', gen_random_uuid(), now() + interval '1 day')""")
    yield sess
    sess.rollback()
    sess.close()


def run(coro):
    return asyncio.run(coro)


def cat_id(sess: pgsession.Session, path: str) -> str:
    return sess.query("SELECT id FROM catalog.categories WHERE path = CAST(:p AS ltree)", {"p": path})[0]["id"]


# --- catalog ----------------------------------------------------------------------------------------------

def test_new_subcategory_gets_its_path_and_the_site_schema_republishes(s):
    parent = cat_id(s, "real_estate.commercial")
    out = run(service.create_row(OWNER, "categories", {
        "sector_key": "real_estate", "parent_id": str(parent), "slug": "hotels",
        "name_i18n": {"en": "Hotels", "ar": "فنادق"}, "is_leaf": True}))
    assert out["row"]["path"] == "real_estate.commercial.hotels" and out["row"]["depth"] == 3
    # A leaf without transaction types cannot compile yet: reported, never blocks the edit.
    assert "real_estate.commercial.hotels" in out["catalog"]["errors"]
    # every other leaf published fine (first publish = v1)
    assert out["catalog"]["published"]["vehicles.cars"] == 1


def test_renaming_a_category_moves_its_whole_subtree(s):
    key = encode_key([cat_id(s, "real_estate.commercial")])
    run(service.update_row(OWNER, "categories", key, {"slug": "business"}))
    paths = [r["p"] for r in s.query("SELECT path::text AS p FROM catalog.categories WHERE path <@ 'real_estate.business' "
                                     "ORDER BY 1", None)]
    assert paths == ["real_estate.business", "real_estate.business.offices", "real_estate.business.shops",
                     "real_estate.business.warehouses"]
    assert not s.query("SELECT 1 FROM catalog.categories WHERE path <@ 'real_estate.commercial'", None)


def test_category_cannot_move_under_itself_or_float_at_top(s):
    key = encode_key([cat_id(s, "real_estate.residential")])
    child = cat_id(s, "real_estate.residential.apartments")
    with pytest.raises(ValidationFailed, match="under itself"):
        run(service.update_row(OWNER, "categories", key, {"parent_id": str(child)}))
    with pytest.raises(ValidationFailed, match="top-level"):
        run(service.create_row(OWNER, "categories", {"sector_key": "vehicles", "slug": "boats", "name_i18n": {"en": "B"}}))


def test_new_attribute_option_reaches_the_published_form(s):
    furnishing = s.query("SELECT id FROM catalog.attribute_definitions WHERE key = 'furnishing'", None)[0]["id"]
    run(service.publish_all_safe(None, OWNER)) if False else None
    out = run(service.create_row(OWNER, "attribute_options", {
        "attribute_id": str(furnishing), "value_key": "luxury_furnished",
        "label_i18n": {"en": "Luxury furnished", "ar": "مفروش فاخر"}, "sort_order": 9}))
    assert "real_estate.residential.apartments" in out["catalog"]["published"]
    ui = s.query("SELECT ui_schema FROM catalog.category_schemas cs JOIN catalog.categories c ON c.id = cs.category_id "
                 "WHERE c.path = 'real_estate.residential.apartments' ORDER BY version DESC LIMIT 1", None)[0]["ui_schema"]
    fields = [f for g in ui["by_transaction_type"]["sale"]["groups"] for f in g["fields"] if f["key"] == "furnishing"]
    assert "luxury_furnished" in [o["value"] for o in fields[0]["options"]]


def test_in_use_records_cannot_be_hard_deleted(s):
    bedrooms = s.query("SELECT id FROM catalog.attribute_definitions WHERE key = 'bedrooms'", None)[0]["id"]
    with pytest.raises(Conflict) as exc:
        run(service.delete_rows(OWNER, "attribute_definitions", [encode_key([bedrooms])]))
    assert exc.value.code == "in_use"


def test_invalid_workflow_is_rejected(s):
    with pytest.raises(ValidationFailed, match="workflow is not valid"):
        run(service.create_row(OWNER, "workflow_definitions", {
            "key": "boat_sale", "version": 1,
            "definition": {"initial": "a", "states": ["a", "b", "lost"], "terminal": ["b"],
                           "transitions": [{"from": "a", "to": "b", "event": "go", "actor": ["buyer"]}]}}))


def test_duplicate_is_a_clean_conflict(s):
    with pytest.raises(Conflict) as exc:
        run(service.create_row(OWNER, "sectors", {"key": "vehicles", "name_i18n": {"en": "Vehicles"}}))
    assert exc.value.code == "duplicate"


# --- people & permissions ------------------------------------------------------------------------------

def test_suspending_a_user_signs_them_out_and_freezes_accounts(s):
    out = run(service.run_action(OWNER, "users", encode_key([SELLER_ID]), "suspend", "spam"))
    assert out["row"]["status"] == "suspended"
    assert s.query(f"SELECT revoked_at FROM identity.refresh_tokens WHERE user_id = '{SELLER_ID}'", None)[0]["revoked_at"]
    assert s.query(f"SELECT status FROM identity.accounts WHERE user_id = '{SELLER_ID}'", None)[0]["status"] == "suspended"
    with pytest.raises(ValidationFailed):
        run(service.run_action(OWNER, "users", encode_key([SELLER_ID]), "suspend", None))  # reason required
    restored = run(service.run_action(OWNER, "users", encode_key([SELLER_ID]), "restore", None))
    assert restored["row"]["status"] == "active"



def test_an_admin_cannot_take_over_the_owner_account(s):
    """An administrator (users.write) runs users, but not the sign-in of another team member."""
    admin = ctx(MOD_ID, {"users.write"})
    for change in ({"email": "mine@evil.test"}, {"phone_e164": "+355690000009"}, {"status": "suspended"}):
        with pytest.raises(Forbidden) as exc:
            run(service.update_row(admin, "users", encode_key([OWNER_ID]), change))
        assert exc.value.code == "owner_only"
    for act in ("reset_mfa", "revoke_sessions", "suspend"):
        with pytest.raises(Forbidden):
            run(service.run_action(admin, "users", encode_key([OWNER_ID]), act, "x"))
    assert s.query(f"SELECT email FROM identity.users WHERE id = '{OWNER_ID}'", None)[0]["email"] == "owner@t.v"
    # Ordinary users stay theirs to run, and an owner can still help a team member.
    run(service.update_row(admin, "users", encode_key([SELLER_ID]), {"timezone": "Europe/Rome"}))
    s.run(f"INSERT INTO admin.staff_members (user_id, role_key) VALUES ('{MOD_ID}', 'moderator')")
    run(service.run_action(OWNER, "users", encode_key([MOD_ID]), "revoke_sessions", None))

def test_staff_cannot_lock_themselves_out(s):
    with pytest.raises(Forbidden):
        run(service.run_action(OWNER, "users", encode_key([OWNER_ID]), "suspend", "oops"))
    with pytest.raises(Conflict) as exc:
        run(service.delete_rows(OWNER, "staff_members", [encode_key([OWNER_ID, "owner"])]))
    assert exc.value.code == "last_owner"
    with pytest.raises(Conflict):
        run(service.update_row(OWNER, "staff_roles", encode_key(["owner"]), {"permissions": ["catalog.read"]}))


def test_permissions_are_enforced_per_section(s):
    with pytest.raises(Forbidden):
        run(service.create_row(MODERATOR, "sectors", {"key": "jobs", "name_i18n": {"en": "Jobs"}}))
    with pytest.raises(Forbidden):
        run(service.list_rows(MODERATOR, "payments", q=None, filters={}, sort=None, page=1, page_size=10,
                              include_deleted=False))
    m = service.meta(MODERATOR)
    keys = {r["key"] for sec in m["sections"] for r in sec["resources"]}
    assert "listings" in keys and "payments" not in keys and "staff_roles" not in keys
    cats = next(r for sec in m["sections"] for r in sec["resources"] if r["key"] == "categories")
    assert cats["can_create"] is False  # catalog.read only


def test_moderator_cannot_make_owners(s):
    admin_like = ctx(MOD_ID, {"staff.write"})
    with pytest.raises(Forbidden):
        run(service.create_row(admin_like, "staff_members", {"user_id": str(SELLER_ID), "role_key": "owner"}))


def test_country_limited_staff_cannot_manage_the_team(s):
    scoped = RequestContext(actor=Actor(kind="staff", user_id=MOD_ID, staff_permissions=frozenset({"staff.write"}),
                                        staff_countries=frozenset({"AL"})), trace_id="test")
    with pytest.raises(Forbidden) as exc:
        run(service.create_row(scoped, "staff_members", {"user_id": str(SELLER_ID), "role_key": "moderator"}))
    assert exc.value.code == "out_of_scope"


def test_staff_cannot_widen_their_own_access(s):
    s.run(f"INSERT INTO admin.staff_members (user_id, role_key, country_scope) VALUES ('{MOD_ID}', 'admin', '{{AL}}')")
    admin_like = ctx(MOD_ID, {"staff.write"})
    with pytest.raises(Forbidden) as exc:
        run(service.update_row(admin_like, "staff_members", encode_key([MOD_ID, "admin"]), {"country_scope": None}))
    assert exc.value.code == "own_access"
    with pytest.raises(Forbidden) as exc:
        run(service.update_row(admin_like, "staff_roles", encode_key(["admin"]), {"permissions": ["users.write"]}))
    assert exc.value.code == "own_access"


def test_staff_rights_come_from_the_database(s):
    from vendii.core.staff import load_staff

    assert run(load_staff(s, SELLER_ID)) is None  # a staff claim on its own grants nothing
    owner = run(load_staff(s, OWNER_ID))
    assert owner is not None and "*" in owner.permissions and owner.countries is None
    s.run(f"INSERT INTO admin.staff_members (user_id, role_key, country_scope) VALUES ('{MOD_ID}', 'moderator', '{{XK}}')")
    mod = run(load_staff(s, MOD_ID))
    assert mod is not None and mod.countries == frozenset({"XK"}) and not mod.has_factor


# --- listings moderation -----------------------------------------------------------------------------------

def _pending_listing(s: pgsession.Session) -> str:
    rows = s.query("""
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
      SELECT id, 9999, '{}', '{}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments'
      RETURNING category_id""", None)
    lid = s.query("""
      INSERT INTO listing.listings (account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, original_locale, status, location_id)
      SELECT a.id, a.user_id, 'owner', 'real_estate', CAST(:c AS uuid), 'sale', 9999, 'AL', 'Flat for review', 'sq',
             'pending_review', (SELECT id FROM geo.locations WHERE path = 'al.tirana.tirana.blloku')
        FROM identity.accounts a WHERE a.user_id = CAST(:u AS uuid) RETURNING id""",
                  {"c": str(rows[0]["category_id"]), "u": str(SELLER_ID)})[0]["id"]
    return encode_key([lid])


def test_moderation_approve_publishes_and_notifies_the_seller(s):
    key = _pending_listing(s)
    queue = run(service.moderation_queue(MODERATOR, 50))
    assert any(q["_key"] == key for q in queue)
    out = run(service.run_action(MODERATOR, "listings", key, "approve", None))
    assert out["row"]["status"] == "active" and out["row"]["published_at"] is not None
    assert s.query("SELECT 1 FROM notify.notifications WHERE kind = 'listing_approved'", None)
    assert s.query("SELECT 1 FROM core.outbox_events WHERE event_type = 'listing.published'", None)
    assert s.query("SELECT 1 FROM core.audit_log WHERE action = 'admin.listings.approve'", None)
    with pytest.raises(Exception, match="cannot be approved"):
        run(service.run_action(MODERATOR, "listings", key, "approve", None))


def test_takedown_needs_a_reason_and_soft_delete_hides_rows(s):
    key = _pending_listing(s)
    run(service.run_action(MODERATOR, "listings", key, "approve", None))
    with pytest.raises(ValidationFailed):
        run(service.run_action(MODERATOR, "listings", key, "takedown", ""))
    run(service.run_action(MODERATOR, "listings", key, "takedown", "fake photos"))
    out = run(service.delete_rows(OWNER, "listings", [key]))
    assert out["soft"] is True
    visible = run(service.list_rows(OWNER, "listings", q="Flat for review", filters={}, sort=None, page=1,
                                    page_size=10, include_deleted=False))
    assert visible["total"] == 0
    hidden = run(service.list_rows(OWNER, "listings", q="Flat for review", filters={}, sort=None, page=1,
                                   page_size=10, include_deleted=True))
    assert hidden["total"] == 1 and hidden["items"][0]["status"] == "archived"


# --- website content, audit, read paths -------------------------------------------------------------------------

def test_site_text_and_homepage_are_editable_and_audited(s):
    run(service.create_row(OWNER, "ui_strings", {"namespace": "home", "key": "title", "locale": "ar",
                                                  "value": "بيتك القادم في ألبانيا"}))
    hero = run(service.list_rows(OWNER, "homepage_sections", q="hero", filters={}, sort=None, page=1, page_size=5,
                                 include_deleted=False))["items"][0]
    run(service.update_row(OWNER, "homepage_sections", hero["_key"], {"config": {"title": {"ar": "مرحبا"}}}))
    log = s.query("SELECT action, before, after FROM core.audit_log WHERE action LIKE 'admin.homepage_sections.%'", None)
    assert log and log[0]["after"]["config"] == {"title": {"ar": "مرحبا"}}
    with pytest.raises(ValidationFailed):
        run(service.update_row(OWNER, "homepage_sections", hero["_key"], {"kind": "carousel"}))


def test_unknown_and_readonly_fields_are_refused(s):
    key = encode_key([cat_id(s, "vehicles.cars")])
    with pytest.raises(ValidationFailed) as exc:
        run(service.update_row(OWNER, "categories", key, {"path": "hack", "current_schema_version": 99}))
    assert {f["code"] for f in exc.value.details["fields"]} == {"read_only"}
    with pytest.raises(NotFound):
        run(service.get_row(OWNER, "categories", "garbage"))
    with pytest.raises(Forbidden):
        run(service.create_row(OWNER, "audit_log", {}))


def test_dashboard_tree_preview_lookup_and_csv(s):
    d = run(service.dashboard(OWNER))
    assert d["kpi"]["users"] >= 3 and len(d["daily"]) == 30
    tree = run(service.catalog_tree(OWNER))
    assert any(t["path"] == "vehicles.cars" and "sale" in t["transaction_types"] for t in tree)
    prev = run(service.catalog_preview(OWNER, cat_id(s, "vehicles.cars")))
    assert prev["ok"] and "make" in prev["json_schema"]["$defs"]["sale"]["properties"]
    found = run(service.lookup(OWNER, "locations", "bllok", None))
    assert found and found[0]["label"].startswith("al.tirana")
    s.run("INSERT INTO i18n.glossary_terms (term_key, translations, notes) "
          "VALUES ('=HYPERLINK(\"x\")', '{\"en\":\"t\"}', '@cmd')")
    csv_text = run(service.export_csv(OWNER, "glossary_terms", None, {}))
    assert "'=HYPERLINK" in csv_text and "'@cmd" in csv_text   # formula-looking cells are neutralised
    assert '{""en"": ""t""}' in csv_text                         # JSON columns export as JSON


def test_staff_can_add_a_user_who_gets_an_account_and_deleting_signs_them_out(s, monkeypatch):
    from vendii.core import revocation

    revoked: list[str] = []

    async def fake_revoke(user_id, accounts, ttl_s):
        revoked.append(str(user_id))

    monkeypatch.setattr(revocation, "revoke_user", fake_revoke)
    with pytest.raises(ValidationFailed):
        run(service.create_row(OWNER, "users", {"locale": "en"}))
    out = run(service.create_row(OWNER, "users", {"email": "new.person@vendii.test", "country_code": "AL"}))
    uid = out["row"]["id"]
    assert out["row"]["status"] == "active"
    assert s.query(f"SELECT display_name FROM identity.accounts WHERE user_id = '{uid}'", None)[0]["display_name"] == "new.person"
    run(service.delete_rows(OWNER, "users", [encode_key([uid])]))
    assert revoked == [str(uid)]
    assert s.query(f"SELECT status FROM identity.accounts WHERE user_id = '{uid}'", None)[0]["status"] == "suspended"


def test_tokens_issued_before_a_revocation_stop_working(monkeypatch):
    from vendii.core import redis as vredis
    from vendii.core.revocation import is_revoked

    class FakeRedis:
        async def get(self, key):
            return "1000" if key == f"revoked:user:{OWNER_ID}" else None

    monkeypatch.setattr(vredis, "redis", lambda: FakeRedis())
    assert run(is_revoked(OWNER_ID, expires_at=1000 + 900, ttl_s=900)) is True     # issued at 1000 → revoked
    assert run(is_revoked(OWNER_ID, expires_at=1001 + 900, ttl_s=900)) is False    # issued after → fine
    assert run(is_revoked(uuid.uuid4(), expires_at=10, ttl_s=900)) is False
