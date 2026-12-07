"""Applying to a job: screening answers checked and scored, one application per person, the employer's list."""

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
from vendii.core.errors import Conflict, Forbidden, ValidationFailed  # noqa: E402
from vendii.modules.jobs import service as jobs  # noqa: E402
from vendii.modules.messaging import presence  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

EMP, ANA, BEN = (uuid.UUID(f"00000000-0000-7000-8000-0000000a100{i}") for i in (1, 2, 3))
E_ACC, A_ACC, B_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000a101{i}") for i in (1, 2, 3))
JOB = uuid.UUID("00000000-0000-7000-8000-0000000a1021")
QUESTIONS = [
    {"id": "licence", "text": "Do you have a driving licence?", "kind": "yes_no", "options": [], "required": True, "preferred": "yes"},
    {"id": "shift", "text": "Which shift?", "kind": "choice", "options": ["Morning", "Evening"], "required": True, "preferred": None},
    {"id": "english", "text": "Do you speak English?", "kind": "yes_no", "options": [], "required": False, "preferred": "yes"},
]


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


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
      INSERT INTO identity.users (id, email) VALUES ('{EMP}', 'emp@j.test'), ('{ANA}', 'ana@j.test'), ('{BEN}', 'ben@j.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{E_ACC}', 'individual', '{EMP}', 'Hotel Arta', 'AL'), ('{A_ACC}', 'individual', '{ANA}', 'Ana', 'AL'),
        ('{B_ACC}', 'individual', '{BEN}', 'Ben', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9994, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'jobs.hospitality_tourism';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_period, location_id, status, published_at, attributes, screening)
      SELECT '{JOB}', '{E_ACC}', '{EMP}', 'owner', 'jobs', c.id, 'job', 9994, 'AL', 'Receptionist, full-time',
        'Front desk', 'en', 60000, 'EUR', 'month', l.id, 'active', now(), '{{}}', CAST(:q AS jsonb)
        FROM catalog.categories c, geo.locations l WHERE c.path = 'jobs.hospitality_tourism' AND l.country_code = 'AL' LIMIT 1;
    """.replace(":q", "'" + json.dumps(QUESTIONS).replace("'", "''") + "'"))
    yield sess
    sess.rollback()
    sess.close()


def apply_as(user, acc, answers, profile=None):
    return run(jobs.apply(ctx(user, acc), JOB, jobs.ApplyIn(
        profile=profile or {"full_name": "Ana Hoxha", "headline": "Receptionist", "years_experience": 3, "skills": ["Opera PMS"]},
        answers=[jobs.Answer(id=k, answer=v) for k, v in answers.items()], note="Available from Monday.")))


def test_apply_scores_the_answers_and_opens_the_conversation(s) -> None:
    out = apply_as(ANA, A_ACC, {"licence": "yes", "shift": "Morning", "english": "no"})
    row = s.run(f"SELECT matches || '|' || mismatches || '|' || status FROM listing.job_applications WHERE id = '{out['application_id']}'")
    assert row == "1|1|applied"
    body = s.run(f"SELECT body FROM messaging.messages WHERE conversation_id = '{out['conversation_id']}' ORDER BY created_at LIMIT 1")
    assert "Ana Hoxha" in body and "Which shift? — Morning" in body and "Available from Monday." in body
    with pytest.raises(Conflict):
        apply_as(ANA, A_ACC, {"licence": "yes", "shift": "Morning"})


def test_required_answers_and_options_are_enforced(s) -> None:
    with pytest.raises(ValidationFailed) as err:
        apply_as(BEN, B_ACC, {"licence": "yes"})
    assert err.value.code == "screening_unanswered"
    with pytest.raises(ValidationFailed) as err:
        apply_as(BEN, B_ACC, {"licence": "maybe", "shift": "Morning"})
    assert err.value.code == "screening_bad_answer"


def test_employer_sees_best_fit_first_and_applicants_never_see_preferences(s) -> None:
    apply_as(ANA, A_ACC, {"licence": "no", "shift": "Evening"})
    apply_as(BEN, B_ACC, {"licence": "yes", "shift": "Morning", "english": "yes"}, profile={"full_name": "Ben Kola"})
    listed = run(jobs.applications(ctx(EMP, E_ACC), JOB))
    assert [i["profile"]["full_name"] for i in listed["items"]] == ["Ben Kola", "Ana Hoxha"]
    assert listed["job"]["screening"][0]["preferred"] == "yes"
    with pytest.raises(Forbidden):
        run(jobs.applications(ctx(ANA, A_ACC), JOB))
    app_id = listed["items"][0]["id"]
    assert run(jobs.set_status(ctx(EMP, E_ACC), app_id, jobs.StatusIn(status="shortlisted")))["status"] == "shortlisted"
    with pytest.raises(Forbidden):
        run(jobs.set_status(ctx(EMP, E_ACC), app_id, jobs.StatusIn(status="withdrawn")))
