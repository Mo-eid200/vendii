"""Hiring for companies: ranked applicants with must-have answers, the fit the team sees, the visa answer,
the team's private note, stages, and the hiring page that counts applicants per job."""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden  # noqa: E402
from vendii.modules.jobs import service as jobs  # noqa: E402
from vendii.modules.listing.service import public_screening  # noqa: E402
from vendii.modules.messaging import presence  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

EMP, ANA, BEN, CAT = (uuid.UUID(f"00000000-0000-7000-8000-0000000a200{i}") for i in (1, 2, 3, 4))
E_ACC, A_ACC, B_ACC, C_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000a201{i}") for i in (1, 2, 3, 4))
JOB, JOB2 = (uuid.UUID(f"00000000-0000-7000-8000-0000000a202{i}") for i in (1, 2))
QUESTIONS = [
    {"id": "licence", "text": "Do you have a driving licence?", "kind": "yes_no", "options": [], "required": True,
     "preferred": "yes", "must": True},
    {"id": "nights", "text": "Can you work nights?", "kind": "yes_no", "options": [], "required": True, "preferred": "yes"},
]
CARD = {"id": str(JOB), "code": "H1", "title": "Backend developer", "category_name": "IT",
        "attributes": {"experience_years": 3, "job_languages": ["en", "it"], "work_authorization": "visa_sponsorship"},
        "seller": {"id": str(E_ACC), "name": "Arta Tech", "kind": "individual", "handle": None},
        "location": {"path": "al.tirana.tirana", "name": "Tirana"}, "price": {"amount": None, "currency": "EUR"},
        "published_at": "2026-12-18T10:00:00Z"}


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


def _q(v) -> str:
    return "'" + json.dumps(v).replace("'", "''") + "'"


@pytest.fixture
def s(monkeypatch):
    async def nothing(*a, **k):
        return None

    async def offline(*a, **k):
        return (False, False)

    monkeypatch.setattr(vredis, "rate_limit", nothing)
    monkeypatch.setattr(notify_service, "push_realtime", nothing)
    monkeypatch.setattr(presence, "live_state", offline)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{EMP}', 'emp@h.test'), ('{ANA}', 'ana@h.test'), ('{BEN}', 'ben@h.test'),
        ('{CAT}', 'cat@h.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{E_ACC}', 'individual', '{EMP}', 'Arta Tech', 'AL'), ('{A_ACC}', 'individual', '{ANA}', 'Ana', 'AL'),
        ('{B_ACC}', 'individual', '{BEN}', 'Ben', 'AL'), ('{C_ACC}', 'individual', '{CAT}', 'Cat', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9992, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'jobs.hospitality_tourism';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, location_id, status,
        published_at, attributes, screening, public_code)
      SELECT x.id, '{E_ACC}', '{EMP}', 'owner', 'jobs', c.id, 'job', 9992, 'AL', x.title, 'Python and PostgreSQL', 'en',
        l.id, x.st, now(), CAST({_q(CARD["attributes"])} AS jsonb), CAST({_q(QUESTIONS)} AS jsonb), x.code
        FROM catalog.categories c, geo.locations l,
             (VALUES ('{JOB}'::uuid, 'Backend developer', 'active', 'H1'), ('{JOB2}'::uuid, 'Old opening', 'expired', 'H2'))
               AS x(id, title, st, code)
       WHERE c.path = 'jobs.hospitality_tourism' AND l.path = 'al.tirana.tirana';
      INSERT INTO search.listing_documents (listing_id, country_code, sector_key, category_path, transaction_type,
        location_path, status, tsv, search_text, locales, published_at, card)
      VALUES ('{JOB}', 'AL', 'jobs', 'jobs.hospitality_tourism', 'job', 'al.tirana.tirana', 'active',
        to_tsvector('simple', 'Backend developer'), 'Backend developer', ARRAY['en'], now(), CAST({_q(CARD)} AS jsonb));
    """)
    yield sess
    sess.rollback()
    sess.close()


def apply_as(user, acc, answers, profile, needs_visa=None):
    return run(jobs.apply(ctx(user, acc), JOB, jobs.ApplyIn(
        profile=profile, answers=[jobs.Answer(id=k, answer=v) for k, v in answers.items()], needs_visa=needs_visa)))


STRONG = {"full_name": "Ana Hoxha", "headline": "Backend developer", "years_experience": 5,
          "skills": ["Python", "PostgreSQL"], "languages": [{"language": "English", "level": "fluent"}]}
WEAK = {"full_name": "Cat Leka", "headline": "Waiter", "years_experience": 1, "skills": ["Serving"]}


def test_ranked_by_fit_and_screening_with_musts_last(s) -> None:
    apply_as(ANA, A_ACC, {"licence": "no", "nights": "yes"}, STRONG)            # best profile, misses the must
    apply_as(BEN, B_ACC, {"licence": "yes", "nights": "yes"}, {**STRONG, "full_name": "Ben Kola"}, needs_visa=True)
    apply_as(CAT, C_ACC, {"licence": "yes", "nights": "no"}, WEAK, needs_visa=False)
    out = run(jobs.applications(ctx(EMP, E_ACC), JOB))
    names = [i["profile"]["full_name"] for i in out["items"]]
    assert names == ["Ben Kola", "Cat Leka", "Ana Hoxha"]
    ben, cat, ana = out["items"]
    assert ana["must_missed"] == ["licence"] and ana["rank"] <= 20
    assert ben["rank"] > cat["rank"] and ben["must_missed"] == []
    assert ben["needs_visa"] is True and cat["needs_visa"] is False and ana["needs_visa"] is None
    # The team sees the fit from what the person sent: skills found, role, experience, missing languages.
    assert ben["fit"]["skills"] == ["Python", "PostgreSQL"] and ben["fit"]["role"] is True
    assert ben["fit"]["experience"] == "meets" and ben["fit"]["languages_missing"] == ["it"]
    assert "visa" not in ben["fit"] and "place" not in ben["fit"]
    assert out["job"]["work_authorization"] == ["visa_sponsorship"]
    newest = run(jobs.applications(ctx(EMP, E_ACC), JOB, "newest"))
    assert [i["profile"]["full_name"] for i in newest["items"]] == ["Cat Leka", "Ben Kola", "Ana Hoxha"]


def test_rejected_sink_and_withdrawn_cannot_be_moved(s) -> None:
    b = apply_as(BEN, B_ACC, {"licence": "yes", "nights": "yes"}, STRONG)
    c = apply_as(CAT, C_ACC, {"licence": "yes", "nights": "no"}, WEAK)
    run(jobs.set_status(ctx(EMP, E_ACC), b["application_id"], jobs.StatusIn(status="rejected")))
    out = run(jobs.applications(ctx(EMP, E_ACC), JOB))
    assert [i["id"] for i in out["items"]] == [c["application_id"], b["application_id"]]
    assert out["items"][1]["status_changed_at"] is not None and out["items"][0]["status_changed_at"] is None
    run(jobs.set_status(ctx(CAT, C_ACC), c["application_id"], jobs.StatusIn(status="withdrawn")))
    with pytest.raises(Conflict) as err:
        run(jobs.set_status(ctx(EMP, E_ACC), c["application_id"], jobs.StatusIn(status="interview")))
    assert err.value.code == "application_withdrawn"


def test_team_note_is_private_to_the_hiring_team(s) -> None:
    b = apply_as(BEN, B_ACC, {"licence": "yes", "nights": "yes"}, STRONG)
    out = run(jobs.set_team_note(ctx(EMP, E_ACC), b["application_id"], jobs.TeamNoteIn(note="  Call on Monday  ")))
    assert out["team_note"] == "Call on Monday"
    listed = run(jobs.applications(ctx(EMP, E_ACC), JOB))
    assert listed["items"][0]["team_note"] == "Call on Monday"
    with pytest.raises(Forbidden):
        run(jobs.set_team_note(ctx(BEN, B_ACC), b["application_id"], jobs.TeamNoteIn(note="mine")))
    from vendii.modules.jobs import career
    mine = run(career.my_applications(ctx(BEN, B_ACC), offset=0, limit=10))
    assert "team_note" not in mine[0]
    # Applicants never see which answer is preferred or whether it is a must.
    shown = public_screening(QUESTIONS, owner=False)
    assert all("preferred" not in q and "must" not in q for q in shown)


def test_hiring_page_counts_applicants_per_job(s) -> None:
    b = apply_as(BEN, B_ACC, {"licence": "yes", "nights": "yes"}, STRONG, needs_visa=True)
    apply_as(CAT, C_ACC, {"licence": "yes", "nights": "no"}, WEAK)
    run(jobs.set_status(ctx(EMP, E_ACC), b["application_id"], jobs.StatusIn(status="interview")))
    out = run(jobs.hiring(ctx(EMP, E_ACC), open_only=False))
    assert [j["id"] for j in out["jobs"]] == [JOB, JOB2]
    first = out["jobs"][0]
    assert (first["total"], first["new"], first["interview"], first["this_week"], first["need_visa"]) == (2, 1, 1, 2, 1)
    assert first["strong"] >= 1
    assert out["totals"]["open_jobs"] == 1 and out["totals"]["total"] == 2
    assert [j["id"] for j in run(jobs.hiring(ctx(EMP, E_ACC), open_only=True))["jobs"]] == [JOB]
    assert run(jobs.hiring(ctx(ANA, A_ACC), open_only=False))["jobs"] == []
