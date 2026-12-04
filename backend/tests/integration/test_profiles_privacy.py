"""Profiles (photos, logos, business types, directory) and privacy (export, delete) on PostgreSQL."""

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
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed  # noqa: E402
from vendii.modules.identity import service as identity  # noqa: E402
from vendii.modules.profiles import schemas as ps  # noqa: E402
from vendii.modules.profiles import service  # noqa: E402

PERSON = uuid.UUID("00000000-0000-7000-8000-0000000b0001")
DEALER_OWNER = uuid.UUID("00000000-0000-7000-8000-0000000b0002")
DEALER_AGENT = uuid.UUID("00000000-0000-7000-8000-0000000b0003")
PERSON_ACC = uuid.UUID("00000000-0000-7000-8000-0000000c0001")
DEALER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000c0002")
ORG = uuid.UUID("00000000-0000-7000-8000-0000000d0001")
PHOTO = uuid.UUID("00000000-0000-7000-8000-0000000e0001")
LOGO = uuid.UUID("00000000-0000-7000-8000-0000000e0002")
SETTINGS = Settings.model_construct(s3_public_url="https://cdn.test")


def ctx(user: uuid.UUID, account: uuid.UUID | None) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account), trace_id="t", country="AL")


def run(coro):  # noqa: ANN001
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def no_limit(*a, **k):  # noqa: ANN002, ANN003
        return None

    monkeypatch.setattr(vredis, "rate_limit", no_limit)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email, phone_e164, phone_verified_at) VALUES
        ('{PERSON}', 'ana@t.v', '+355690000001', now()), ('{DEALER_OWNER}', 'boss@t.v', NULL, NULL),
        ('{DEALER_AGENT}', 'agent@t.v', NULL, NULL);
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code)
        VALUES ('{PERSON_ACC}', 'individual', '{PERSON}', 'Ana', 'AL');
      INSERT INTO identity.organizations (id, kind, legal_name, country_code) VALUES ('{ORG}', 'dealership', 'Auto Tirana shpk', 'AL');
      INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code)
        VALUES ('{DEALER_ACC}', 'organization', '{ORG}', 'Auto Tirana', 'AL');
      INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES
        ('{ORG}', '{DEALER_OWNER}', 'owner'), ('{ORG}', '{DEALER_AGENT}', 'agent');
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes, sha256, status)
        VALUES ('{PHOTO}', '{PERSON_ACC}', '{PERSON}', 'image', 'avatar', 'public/avatar/p/original', 'image/jpeg', 10, 'a', 'ready'),
               ('{LOGO}', '{DEALER_ACC}', '{DEALER_OWNER}', 'image', 'logo', 'public/logo/l/original', 'image/png', 10, 'b', 'ready');
      INSERT INTO media.variants (asset_id, variant, storage_key, width, height, bytes) VALUES
        ('{PHOTO}', 'square_96', 'public/avatar/p/96.webp', 96, 96, 1),
        ('{LOGO}', 'square_256', 'public/logo/l/256.webp', 256, 256, 1)""")
    yield sess
    sess.rollback()
    sess.close()


def test_business_type_follows_organization_kind(s) -> None:  # noqa: ANN001
    assert s.query(f"SELECT seller_type FROM identity.accounts WHERE id = '{DEALER_ACC}'", None)[0]["seller_type"] == "dealership"
    with pytest.raises(Exception, match="private or broker"):
        s.run(f"UPDATE identity.accounts SET seller_type = 'store' WHERE id = '{PERSON_ACC}'")


def test_person_sets_photo_and_becomes_broker(s) -> None:  # noqa: ANN001
    me = ctx(PERSON, PERSON_ACC)
    out = run(service.update_my_profile(SETTINGS, me, ps.ProfilePatch(
        handle="ana-homes", avatar_media_id=PHOTO, seller_type="broker", license_number="AL-123",
        bio="Apartments in Tirana", languages=["sq", "en"])))
    p = out["profile"]
    assert p.avatar.small == "https://cdn.test/public/avatar/p/96.webp"
    assert p.seller_type == "broker" and p.license and p.license.status == "pending"
    assert "add_photo" not in out["completeness"].missing
    public = run(service.get_profile(SETTINGS, ctx(DEALER_OWNER, None), "ana-homes"))
    assert public.name == "Ana" and public.contact["phone"] is True
    revealed = run(service.reveal_phone(ctx(DEALER_OWNER, None), "ana-homes", "phone"))
    assert revealed["value"] == "+355690000001" and revealed["link"] == "tel:+355690000001"


def test_media_must_be_yours_and_right_purpose(s) -> None:  # noqa: ANN001
    with pytest.raises(ValidationFailed):
        run(service.update_my_profile(SETTINGS, ctx(PERSON, PERSON_ACC), ps.ProfilePatch(avatar_media_id=LOGO)))
    with pytest.raises(ValidationFailed):
        run(service.update_my_profile(SETTINGS, ctx(PERSON, PERSON_ACC), ps.ProfilePatch(cover_media_id=PHOTO)))


def test_handles_are_unique_and_reserved(s) -> None:  # noqa: ANN001
    run(service.update_my_profile(SETTINGS, ctx(PERSON, PERSON_ACC), ps.ProfilePatch(handle="ana")))
    with pytest.raises(Conflict):
        run(service.update_my_profile(SETTINGS, ctx(DEALER_OWNER, DEALER_ACC), ps.ProfilePatch(handle="ana")))
    with pytest.raises(ValidationFailed):
        run(service.update_my_profile(SETTINGS, ctx(PERSON, PERSON_ACC), ps.ProfilePatch(handle="admin")))


def test_dealership_logo_hours_and_directory(s) -> None:  # noqa: ANN001
    with pytest.raises(Forbidden):  # agents cannot rebrand the business
        run(service.update_my_profile(SETTINGS, ctx(DEALER_AGENT, DEALER_ACC), ps.ProfilePatch(tagline="x")))
    with pytest.raises(ValidationFailed):
        run(service.update_my_profile(SETTINGS, ctx(DEALER_OWNER, DEALER_ACC), ps.ProfilePatch(seller_type="private")))
    out = run(service.update_my_profile(SETTINGS, ctx(DEALER_OWNER, DEALER_ACC), ps.ProfilePatch(
        handle="auto-tirana", avatar_media_id=LOGO, trade_name="Auto Tirana", tagline="Used cars with history",
        opening_hours={"mon": [["09:00", "19:00"]]}, public_address="Rruga e Durresit 10",
        social_links={"instagram": "https://instagram.com/autotirana"}, founded_year=2012)))
    p = out["profile"]
    assert p.avatar.medium == "https://cdn.test/public/logo/l/256.webp"
    assert p.organization and p.organization["founded_year"] == 2012 and p.organization["team_size"] == 2
    assert p.social_links["instagram"].startswith("https://instagram.com")
    page = run(service.directory(SETTINGS, ctx(PERSON, None), seller_type="dealership", location_id=None, q="tirana",
                                 verified_only=False, cursor=None, limit=10))
    assert [i.handle for i in page.items] == ["auto-tirana"]
    assert run(service.directory(SETTINGS, ctx(PERSON, None), seller_type="broker", location_id=None, q=None,
                                 verified_only=False, cursor=None, limit=10)).items == []
    cards = run(service.cards(None, SETTINGS, [DEALER_ACC, PERSON_ACC]))  # type: ignore[arg-type]
    assert cards[DEALER_ACC].name == "Auto Tirana" and cards[DEALER_ACC].avatar.medium and not cards[PERSON_ACC].avatar.small


def test_hidden_profiles_are_404_to_others(s) -> None:  # noqa: ANN001
    run(service.update_my_profile(SETTINGS, ctx(PERSON, PERSON_ACC), ps.ProfilePatch(handle="ana", is_public=False)))
    with pytest.raises(NotFound):
        run(service.get_profile(SETTINGS, ctx(DEALER_OWNER, None), "ana"))
    assert run(service.get_profile(SETTINGS, ctx(PERSON, PERSON_ACC), "ana")).name == "Ana"


def test_export_and_delete_my_account(s) -> None:  # noqa: ANN001
    me = ctx(PERSON, PERSON_ACC)
    data = run(identity.export_my_data(me))
    assert data["user"][0]["email"] == "ana@t.v" and data["accounts"][0]["display_name"] == "Ana"
    run(identity.delete_my_account(me))
    u = s.query(f"SELECT email, phone_e164, status FROM identity.users WHERE id = '{PERSON}'", None)[0]
    assert u["status"] == "deleted" and u["phone_e164"] is None and u["email"].endswith("@invalid.vendii")
    a = s.query(f"SELECT display_name, status, avatar_media_id FROM identity.accounts WHERE id = '{PERSON_ACC}'", None)[0]
    assert a == {"display_name": "Deleted user", "status": "closed", "avatar_media_id": None}
    with pytest.raises(NotFound):
        run(service.get_profile(SETTINGS, ctx(DEALER_OWNER, None), str(PERSON_ACC)))
