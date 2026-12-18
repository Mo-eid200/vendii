"""Applicants hear when a company moves them on: once the moves settle, about the stage they ended on, never
about an undo, a step back or their own withdrawal, and never about what happened before this existed."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core import redis as vredis  # noqa: E402
from vendii.modules.jobs import news  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

EMP, ANA, BEN, CAT, DAN = (uuid.UUID(f"00000000-0000-7000-8000-0000000a300{i}") for i in (1, 2, 3, 4, 5))
E_ACC, A_ACC, B_ACC, C_ACC, D_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000a301{i}") for i in (1, 2, 3, 4, 5))
JOB = uuid.UUID("00000000-0000-7000-8000-0000000a3021")
APP = {acc: uuid.UUID(f"00000000-0000-7000-8000-0000000a303{i}") for i, acc in enumerate((A_ACC, B_ACC, C_ACC, D_ACC), 1)}
USER = {A_ACC: ANA, B_ACC: BEN, C_ACC: CAT, D_ACC: DAN}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def nothing(*a, **k):
        return None

    mails: list[tuple[str, str, str]] = []

    async def mail(conn, settings, account_id, template, params, link_path=None):
        mails.append((str(account_id), template, params.get("variant", "")))
        return True

    monkeypatch.setattr(vredis, "rate_limit", nothing)
    monkeypatch.setattr(notify_service, "push_realtime", nothing)
    monkeypatch.setattr(notify_service, "email_account", mail)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.mails = mails  # type: ignore[attr-defined]
    sess.begin()
    apps = ",\n".join(f"('{APP[a]}', '{JOB}', '{a}', '{USER[a]}')" for a in APP)
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{EMP}', 'emp@n.test'), ('{ANA}', 'ana@n.test'),
        ('{BEN}', 'ben@n.test'), ('{CAT}', 'cat@n.test'), ('{DAN}', 'dan@n.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{E_ACC}', 'individual', '{EMP}', 'Arta Hotel', 'AL'), ('{A_ACC}', 'individual', '{ANA}', 'Ana', 'AL'),
        ('{B_ACC}', 'individual', '{BEN}', 'Ben', 'AL'), ('{C_ACC}', 'individual', '{CAT}', 'Cat', 'AL'),
        ('{D_ACC}', 'individual', '{DAN}', 'Dan', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9993, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'jobs.hospitality_tourism';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, location_id, status,
        published_at, attributes, public_code)
      SELECT '{JOB}', '{E_ACC}', '{EMP}', 'owner', 'jobs', c.id, 'job', 9993, 'AL', 'Head chef', 'Kitchen', 'en',
        l.id, 'active', now(), '{{}}', 'N1'
        FROM catalog.categories c, geo.locations l
       WHERE c.path = 'jobs.hospitality_tourism' AND l.path = 'al.tirana.tirana';
      INSERT INTO listing.job_applications (id, listing_id, applicant_account_id, applicant_user_id) VALUES {apps};
    """)
    yield sess
    sess.rollback()


def _move(s, acc: uuid.UUID, status: str, *, minutes_ago: int, told: str | None = None) -> None:
    extra = f", notified_status = '{told}'" if told else ""
    s.run(f"UPDATE listing.job_applications SET status = '{status}', "
          f"status_changed_at = now() - make_interval(mins => {minutes_ago}){extra} WHERE id = '{APP[acc]}'")


def _notes(s) -> list[tuple[str, str]]:
    return [(str(r["account_id"]), r["title_key"]) for r in s.query(
        "SELECT account_id, title_key FROM notify.notifications WHERE kind LIKE 'job_%' ORDER BY title_key", {})]


def _told(s, acc: uuid.UUID) -> str:
    return s.query("SELECT notified_status FROM listing.job_applications WHERE id = :id", {"id": APP[acc]})[0]["notified_status"]


def test_new_applications_start_as_already_told(s) -> None:
    assert all(_told(s, a) == "applied" for a in APP)
    assert run(news.tick(s)) == 0 and _notes(s) == []


def test_a_settled_move_is_told_once_in_app_and_by_email(s) -> None:
    _move(s, A_ACC, "interview", minutes_ago=10)
    assert run(news.tick(s)) == 1
    assert _notes(s) == [(str(A_ACC), "notify.job_interview")]
    params = s.query("SELECT params, link FROM notify.notifications WHERE account_id = :a", {"a": A_ACC})[0]
    assert params["params"] == {"title": "Head chef", "company": "Arta Hotel"}
    assert params["link"] == "/account/applications"
    assert s.mails == [(str(A_ACC), "job_update", "interview")]
    assert _told(s, A_ACC) == "interview"
    assert run(news.tick(s)) == 0  # told once


def test_moves_wait_until_they_settle(s) -> None:
    _move(s, A_ACC, "shortlisted", minutes_ago=1)
    assert run(news.tick(s)) == 0 and _told(s, A_ACC) == "applied"
    _move(s, A_ACC, "offer", minutes_ago=6)
    assert run(news.tick(s)) == 1 and _notes(s) == [(str(A_ACC), "notify.job_offer")]


def test_steps_back_undo_and_withdrawal_are_not_news(s) -> None:
    _move(s, A_ACC, "shortlisted", minutes_ago=10, told="interview")  # moved back a stage
    _move(s, B_ACC, "applied", minutes_ago=10, told="shortlisted")  # moved back to the start
    _move(s, C_ACC, "withdrawn", minutes_ago=10)  # their own choice
    s.run(f"UPDATE listing.job_applications SET status_changed_at = now() - interval '10 minutes' WHERE id = '{APP[D_ACC]}'")
    assert run(news.tick(s)) == 0 and _notes(s) == [] and s.mails == []
    assert (_told(s, A_ACC), _told(s, B_ACC), _told(s, C_ACC)) == ("shortlisted", "applied", "withdrawn")


def test_a_rejection_is_told_and_reopening_after_it_is_news_again(s) -> None:
    _move(s, A_ACC, "rejected", minutes_ago=10, told="interview")
    _move(s, B_ACC, "shortlisted", minutes_ago=10, told="rejected")
    assert run(news.tick(s)) == 2
    assert sorted(_notes(s)) == sorted([(str(A_ACC), "notify.job_rejected"), (str(B_ACC), "notify.job_shortlisted")])


def test_a_deleted_job_tells_nobody(s) -> None:
    s.run(f"UPDATE listing.listings SET deleted_at = now() WHERE id = '{JOB}'")
    _move(s, A_ACC, "hired", minutes_ago=10)
    assert run(news.tick(s)) == 0 and _notes(s) == [] and _told(s, A_ACC) == "hired"


def test_a_failed_email_keeps_the_notification(s, monkeypatch) -> None:
    async def broken(*a, **k):
        raise RuntimeError("mail server down")

    monkeypatch.setattr(notify_service, "email_account", broken)
    _move(s, A_ACC, "hired", minutes_ago=10)
    assert run(news.tick(s)) == 1 and _notes(s) == [(str(A_ACC), "notify.job_hired")]
