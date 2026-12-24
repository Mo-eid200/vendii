"""Viewings end to end: hours, slots, a request, confirm, a new time, cancel, decline, reminders, privacy;
and the showcase (video tour, 3D tour, floor plans) on a property listing."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, time, timedelta

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, NotAvailable, NotFound, ValidationFailed  # noqa: E402
from vendii.modules.listing import showcase  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402
from vendii.modules.scheduling import service  # noqa: E402

SETTINGS = Settings()
BUYER, SELLER, OTHER = (uuid.UUID(f"00000000-0000-7000-8000-0000000f000{i}") for i in (1, 2, 3))
BUYER_ACC, SELLER_ACC, OTHER_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000f001{i}") for i in (1, 2, 3))
LID = uuid.UUID("00000000-0000-7000-8000-0000000f0021")
CAR = uuid.UUID("00000000-0000-7000-8000-0000000f0022")
PLAN = uuid.UUID("00000000-0000-7000-8000-0000000f0031")


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t",
                          country="AL")


BUYER_CTX, SELLER_CTX, OTHER_CTX = ctx(BUYER, BUYER_ACC), ctx(SELLER, SELLER_ACC), ctx(OTHER, OTHER_ACC)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    mails: list[tuple[str, str]] = []

    async def mail(conn, settings, account_id, template, params, link_path=None):
        mails.append((str(account_id), template))
        return True

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    monkeypatch.setattr(notify_service, "push_realtime", quiet)
    monkeypatch.setattr(notify_service, "email_account", mail)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.mails = mails  # type: ignore[attr-defined]
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{BUYER}', 'b@v.test'), ('{SELLER}', 's@v.test'), ('{OTHER}', 'o@v.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code, handle) VALUES
        ('{BUYER_ACC}', 'individual', '{BUYER}', 'Arta Hoxha', 'AL', 'arta_v'),
        ('{SELLER_ACC}', 'individual', '{SELLER}', 'Besnik Leka', 'AL', 'besnik_v'),
        ('{OTHER_ACC}', 'individual', '{OTHER}', 'Other Buyer', 'AL', NULL);
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path IN ('real_estate.residential.apartments')
        ON CONFLICT DO NOTHING;
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, location_id, status, published_at, attributes, address)
      SELECT '{LID}', '{SELLER_ACC}', '{SELLER}', 'owner', 'real_estate', c.id, 'sale', 9999, 'AL', 'Flat in Blloku',
        'Nice flat', 'en', 12000000, 'EUR', 12000000, l.id, 'active', now(), '{{}}',
        '{{"street": "Rruga Pjeter Bogdani 12", "building": "B2"}}'
      FROM catalog.categories c, geo.locations l
      WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes, sha256, status)
      VALUES ('{PLAN}', '{SELLER_ACC}', '{SELLER}', 'image', 'listing', 'private/listing/{PLAN}/x/original', 'image/png', 10,
              repeat('a', 64), 'ready');
      INSERT INTO media.variants (asset_id, variant, storage_key, width, height, bytes)
      VALUES ('{PLAN}', 'full_1600', 'public/listing/{PLAN}/full_1600.webp', 1600, 1000, 10);""")
    yield sess
    sess.rollback()
    sess.close()


def _every_day() -> list[tuple[int, time, time]]:
    return [(d, time(8), time(20)) for d in range(7)]


def _free(slots: dict) -> list[datetime]:
    return [x["start"] for d in slots["days"] for x in d["slots"] if x["free"]]


def _notes(s, account: uuid.UUID) -> list[str]:
    return [r["kind"] for r in s.query(f"SELECT kind FROM notify.notifications WHERE account_id = '{account}' "
                                       f"ORDER BY created_at, kind", None)]


def test_request_confirm_reschedule_cancel(s) -> None:
    hours = run(service.put_hours(SELLER_CTX, LID, _every_day()))
    assert hours["custom"] and len(hours["hours"]) == 7 and hours["timezone"] == "Europe/Tirane"
    with pytest.raises(Exception):  # only the seller (or their broker) sets the hours
        run(service.put_hours(BUYER_CTX, LID, _every_day()))

    sl = run(service.slots(BUYER_CTX, LID))
    assert sl["available"] and not sl["is_host"] and sl["kinds"] == ["viewing", "virtual_viewing"] and sl["mine"] is None
    free = _free(sl)
    first, second, third = free[0], free[1], free[3]

    v = run(service.request(BUYER_CTX, LID, start=first, kind="viewing", note="Can I bring my partner?"))
    assert v["status"] == "proposed" and v["side"] == "guest" and v["awaiting"] == "them"
    assert v["address"] is None  # the street only after it is confirmed
    assert _notes(s, SELLER_ACC) == ["viewing_requested"]
    assert (str(SELLER_ACC), "viewing_requested") in s.mails
    with pytest.raises(Conflict) as dup:
        run(service.request(BUYER_CTX, LID, start=second, kind="viewing", note=None))
    assert dup.value.code == "viewing_exists"
    assert run(service.slots(BUYER_CTX, LID))["mine"]["id"] == v["id"]

    host_list = run(service.mine(SELLER_CTX, role="host", scope="upcoming"))
    assert [x["id"] for x in host_list] == [v["id"]]
    assert host_list[0]["can_confirm"] and host_list[0]["awaiting"] == "you" and host_list[0]["other"]["name"] == "Arta Hoxha"
    with pytest.raises(Conflict):  # the buyer asked; it is the seller's turn
        run(service.confirm(BUYER_CTX, v["id"]))

    c = run(service.confirm(SELLER_CTX, v["id"]))
    assert c["status"] == "confirmed" and c["awaiting"] is None
    assert run(service.get(BUYER_CTX, v["id"]))["address"] == "Rruga Pjeter Bogdani 12, B2"
    assert _notes(s, BUYER_ACC) == ["viewing_confirmed"]

    # someone else cannot take the confirmed slot, and does not see the first buyer's viewing
    with pytest.raises(Conflict) as taken:
        run(service.request(OTHER_CTX, LID, start=first, kind="viewing", note=None))
    assert taken.value.code == "slot_taken"
    assert not [x for x in _free(run(service.slots(OTHER_CTX, LID))) if x == first]
    with pytest.raises(NotFound):
        run(service.get(OTHER_CTX, v["id"]))

    o = run(service.request(OTHER_CTX, LID, start=second, kind="virtual_viewing", note=None))
    with pytest.raises(Conflict) as clash:  # the seller cannot move it onto the confirmed one
        run(service.propose(SELLER_CTX, o["id"], first))
    assert clash.value.code == "slot_taken"

    # the buyer moves their confirmed viewing: it waits for the seller again
    r = run(service.propose(BUYER_CTX, v["id"], third))
    assert r["status"] == "rescheduled" and r["awaiting"] == "them" and r["starts_at"] == third
    assert run(service.confirm(SELLER_CTX, v["id"]))["status"] == "confirmed"
    assert "BEGIN:VCALENDAR" in run(service.calendar(BUYER_CTX, SETTINGS, v["id"]))

    # the seller declines the other request; the buyer cancels theirs
    d = run(service.cancel(SELLER_CTX, o["id"], "Already promised to someone"))
    assert d["status"] == "cancelled"
    assert "viewing_declined" in _notes(s, OTHER_ACC)
    x = run(service.cancel(BUYER_CTX, v["id"], None))
    assert x["status"] == "cancelled" and x["cancelled_by_me"] and not x["can_cancel"]
    assert "viewing_cancelled" in _notes(s, SELLER_ACC)
    assert [i["id"] for i in run(service.mine(BUYER_CTX, role="guest", scope="past"))] == [v["id"]]
    with pytest.raises(Conflict):
        run(service.cancel(BUYER_CTX, v["id"], None))


def test_what_cannot_be_asked(s) -> None:
    free = _free(run(service.slots(BUYER_CTX, LID)))
    with pytest.raises(ValidationFailed) as own:
        run(service.request(SELLER_CTX, LID, start=free[0], kind="viewing", note=None))
    assert own.value.code == "own_listing"
    with pytest.raises(ValidationFailed) as off:
        run(service.request(BUYER_CTX, LID, start=free[0] + timedelta(minutes=7), kind="viewing", note=None))
    assert off.value.code == "slot_not_offered"
    with pytest.raises(ValidationFailed):  # past the 14-day horizon
        run(service.request(BUYER_CTX, LID, start=datetime.now(UTC).replace(hour=9, minute=0, second=0, microsecond=0)
                            + timedelta(days=30), kind="viewing", note=None))

    run(showcase.update(SETTINGS, SELLER_CTX, LID, video_url=None, tour_url=None, viewings_enabled=False,
                        virtual_viewings=False, floor_plans=[]))
    assert run(service.slots(BUYER_CTX, LID))["available"] is False
    with pytest.raises(NotAvailable) as paused:
        run(service.request(BUYER_CTX, LID, start=free[0], kind="viewing", note=None))
    assert paused.value.code == "viewings_paused"
    s.run(f"UPDATE listing.listings SET status = 'sold' WHERE id = '{LID}'")
    run(showcase.update(SETTINGS, SELLER_CTX, LID, video_url=None, tour_url=None, viewings_enabled=True,
                        virtual_viewings=True, floor_plans=[]))
    with pytest.raises(NotAvailable):
        run(service.request(BUYER_CTX, LID, start=free[0], kind="viewing", note=None))


def test_outcome_reminders_and_lapsed_requests(s) -> None:
    soon, gone = uuid.uuid4(), uuid.uuid4()
    s.run(f"""
      INSERT INTO scheduling.appointments (id, kind, listing_id, organizer_account_id, host_account_id, time_range,
                                           timezone, status)
      VALUES ('{soon}', 'viewing', '{LID}', '{BUYER_ACC}', '{SELLER_ACC}',
              tstzrange(now() + interval '3 hours', now() + interval '210 minutes'), 'Europe/Tirane', 'confirmed'),
             ('{gone}', 'viewing', '{LID}', '{OTHER_ACC}', '{SELLER_ACC}',
              tstzrange(now() - interval '2 hours', now() - interval '90 minutes'), 'Europe/Tirane', 'proposed');
      INSERT INTO scheduling.appointment_participants (appointment_id, account_id, response) VALUES
        ('{soon}', '{BUYER_ACC}', 'accepted'), ('{soon}', '{SELLER_ACC}', 'accepted'),
        ('{gone}', '{OTHER_ACC}', 'accepted'), ('{gone}', '{SELLER_ACC}', 'pending');""")
    with pytest.raises(Conflict) as early:
        run(service.outcome(SELLER_CTX, soon, True))
    assert early.value.code == "not_yet"

    assert run(_tick()) == 2
    assert _notes(s, BUYER_ACC).count("viewing_reminder") == 1
    assert _notes(s, SELLER_ACC).count("viewing_reminder") == 1
    assert run(_tick()) == 0  # once only
    gone_row = s.query(f"SELECT status, cancel_reason FROM scheduling.appointments WHERE id = '{gone}'", None)[0]
    assert gone_row == {"status": "cancelled", "cancel_reason": "expired"}

    s.run(f"UPDATE scheduling.appointments SET time_range = tstzrange(now() - interval '1 hour', now() - interval "
          f"'30 minutes') WHERE id = '{soon}'")
    with pytest.raises(Exception):
        run(service.outcome(BUYER_CTX, soon, True))  # only the seller records it
    done = run(service.outcome(SELLER_CTX, soon, False))
    assert done["status"] == "no_show"


async def _tick() -> int:
    from vendii.core import db

    async with db.transaction() as conn:
        return await service.tick(conn)


def test_showcase_links_and_floor_plans(s) -> None:
    got = run(showcase.update(SETTINGS, SELLER_CTX, LID, video_url="youtu.be/dQw4w9WgXcQ",
                              tour_url="https://my.matterport.com/show/?m=SxQL3iGyoDo", viewings_enabled=True,
                              virtual_viewings=False, floor_plans=[(PLAN, "Ground floor")]))
    assert got["video"]["provider"] == "youtube" and got["video"]["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert got["tour"]["embed"].startswith("https://my.matterport.com/show/?m=SxQL3iGyoDo")
    assert got["floor_plans"][0]["label"] == "Ground floor" and got["floor_plans"][0]["urls"]["full_1600"].endswith(
        "full_1600.webp")
    assert got["viewings"] == {"enabled": True, "virtual": False}
    assert run(service.slots(BUYER_CTX, LID))["kinds"] == ["viewing"]

    with pytest.raises(ValidationFailed) as bad:
        run(showcase.update(SETTINGS, SELLER_CTX, LID, video_url="https://evil.example/v.mp4", tour_url=None,
                            viewings_enabled=True, virtual_viewings=True, floor_plans=[]))
    assert bad.value.code == "unsupported_link"
    with pytest.raises(Exception):  # only the seller changes it
        run(showcase.update(SETTINGS, BUYER_CTX, LID, video_url=None, tour_url=None, viewings_enabled=True,
                            virtual_viewings=True, floor_plans=[]))


def test_a_car_takes_test_drives_and_a_360_tour_but_no_floor_plans(s) -> None:
    s.run(f"""
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'vehicles.cars' ON CONFLICT DO NOTHING;
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, location_id, status, published_at, attributes)
      SELECT '{CAR}', '{SELLER_ACC}', '{SELLER}', 'owner', 'vehicles', c.id, 'sale', 9999, 'AL', 'Golf 7 2018',
        'Clean car', 'en', 900000, 'EUR', 900000, l.id, 'active', now(), '{{"make": "volkswagen"}}'
      FROM catalog.categories c, geo.locations l
      WHERE c.path = 'vehicles.cars' AND l.path = 'al.tirana.tirana.blloku';""")
    slots = run(service.slots(BUYER_CTX, CAR))
    assert slots["available"] is True
    free = _free(slots)
    out = run(service.request(BUYER_CTX, CAR, start=free[0], kind="viewing", note="Can I take it for a test drive?"))
    assert out["status"] == "proposed"

    tour = run(showcase.update(SETTINGS, SELLER_CTX, CAR, video_url=None, tour_url="https://kuula.co/share/7abcD",
                               viewings_enabled=True, virtual_viewings=False, floor_plans=[]))
    assert tour["tour"] is not None
    with pytest.raises(ValidationFailed) as plans:
        run(showcase.update(SETTINGS, SELLER_CTX, CAR, video_url=None, tour_url=None, viewings_enabled=True,
                            virtual_viewings=False, floor_plans=[(PLAN, "Ground")]))
    assert plans.value.code == "plans_real_estate_only"
