"""Jobs part 3: the private career profile, jobs that fit it, the fit on a job's page and on each application."""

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
from vendii.core.errors import NotFound, ValidationFailed  # noqa: E402
from vendii.modules.identity import service as identity  # noqa: E402
from vendii.modules.jobs import career  # noqa: E402
from vendii.modules.jobs import service as jobs  # noqa: E402
from vendii.modules.messaging import presence  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

EMP, ANA, BEN = (uuid.UUID(f"00000000-0000-7000-8000-0000000c300{i}") for i in (1, 2, 3))
E_ACC, A_ACC, B_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000c301{i}") for i in (1, 2, 3))
DEV_JOB, CHEF_JOB, CITIZENS_JOB, ANA_JOB = (uuid.UUID(f"00000000-0000-7000-8000-0000000c302{i}") for i in (1, 2, 3, 4))
CV = uuid.UUID("00000000-0000-7000-8000-0000000c3031")
PROFILE = {"full_name": "Ana Hoxha", "headline": "Backend developer", "years_experience": 4,
           "skills": ["Python", "PostgreSQL", "Docker", "Kubernetes"], "languages": [{"language": "English", "level": "fluent"}]}


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


def _job(job_id, account, user, title, description, attrs, path="al.tirana.tirana", age="1 hour", code="X"):
    card = {"id": str(job_id), "code": code, "title": title, "category_name": "IT", "attributes": attrs,
            "seller": {"id": str(account), "name": "Hotel Arta", "kind": "individual", "handle": None},
            "location": {"path": path, "name": "Tirana"}, "price": {"amount": None, "currency": "EUR"},
            "published_at": "2026-12-18T10:00:00Z"}
    q = json.dumps(card).replace("'", "''")
    return f"""
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, location_id, status,
        published_at, attributes, public_code)
      SELECT '{job_id}', '{account}', '{user}', 'owner', 'jobs', c.id, 'job', 9993, 'AL', '{title}', '{description}', 'en',
        l.id, 'active', now() - interval '{age}', '{{}}', '{code}'
        FROM catalog.categories c, geo.locations l WHERE c.path = 'jobs.hospitality_tourism' AND l.path = '{path}';
      INSERT INTO search.listing_documents (listing_id, country_code, sector_key, category_path, transaction_type,
        location_path, status, tsv, search_text, locales, published_at, card)
      VALUES ('{job_id}', 'AL', 'jobs', 'jobs.hospitality_tourism', 'job', '{path}', 'active', to_tsvector('simple', '{title}'),
        '{title}', ARRAY['en'], now() - interval '{age}', CAST('{q}' AS jsonb));
    """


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
      INSERT INTO identity.users (id, email) VALUES ('{EMP}', 'emp@c.test'), ('{ANA}', 'ana@c.test'), ('{BEN}', 'ben@c.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{E_ACC}', 'individual', '{EMP}', 'Hotel Arta', 'AL'), ('{A_ACC}', 'individual', '{ANA}', 'Ana', 'AL'),
        ('{B_ACC}', 'individual', '{BEN}', 'Ben', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9993, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'jobs.hospitality_tourism';
      INSERT INTO media.assets (id, kind, purpose, owner_account_id, uploaded_by, status, mime_type, bytes, storage_key, sha256)
        VALUES ('{CV}', 'document', 'message', '{A_ACC}', '{ANA}', 'ready', 'application/pdf', 1000, 'cv/ana', 'ana');
    """ + _job(DEV_JOB, E_ACC, EMP, "Backend developer", "Python, PostgreSQL and Docker.",
               {"experience_level": "mid", "job_languages": ["en"], "work_authorization": ["visa_sponsorship"],
                "employment_type": ["full_time"]}, code="JC0001")
        + _job(CHEF_JOB, E_ACC, EMP, "Chef", "Italian kitchen.", {"experience_level": "senior"}, code="JC0002")
        + _job(CITIZENS_JOB, E_ACC, EMP, "Python developer", "Python and Docker.",
               {"work_authorization": "citizens_only"}, path="al.durres.durres", code="JC0003")
        + _job(ANA_JOB, A_ACC, ANA, "Backend developer", "Python and Docker.", {}, code="JC0004"))
    yield sess
    sess.rollback()
    sess.close()


def _tirana(s) -> str:
    return s.run("SELECT id FROM geo.locations WHERE path = 'al.tirana'")


def save(user=ANA, acc=A_ACC, **kw):
    return run(career.save(ctx(user, acc), career.CareerIn(**{"profile": PROFILE, **kw})))


def test_no_profile_means_no_list_and_no_fit(s) -> None:
    assert run(career.get(ctx(ANA, A_ACC))) is None
    assert run(career.for_you(ctx(ANA, A_ACC), limit=20, visa_only=False)) == {
        "has_profile": False, "needs_more": False, "items": [], "considered": 0}
    assert run(career.match_for(ctx(ANA, A_ACC), DEV_JOB)) == {"has_profile": False, "needs_more": False, "match": None}


def test_a_profile_with_nothing_to_match_on_asks_for_more(s) -> None:
    run(career.save(ctx(ANA, A_ACC), career.CareerIn(profile={"full_name": "Ana"})))
    out = run(career.for_you(ctx(ANA, A_ACC), limit=20, visa_only=False))
    assert out["has_profile"] and out["needs_more"] and out["items"] == []
    assert run(career.match_for(ctx(ANA, A_ACC), DEV_JOB))["needs_more"] is True


def test_profile_is_saved_whole_and_cleaned(s) -> None:
    loc = _tirana(s)
    out = save(cv_asset_id=CV, cv_name=" ana-cv.pdf ", target_roles=["Backend developer"], location_ids=[loc, loc],
               work_modes=["hybrid"], employment_types=["full_time"], needs_visa=True)
    assert out["cv_name"] == "ana-cv.pdf" and out["needs_visa"] is True and out["work_modes"] == ["hybrid"]
    assert [str(g["id"]) for g in out["locations"]] == [loc] and out["locations"][0]["name"]
    assert out["profile"]["skills"][:2] == ["Python", "PostgreSQL"]
    again = save(target_roles=[])        # the editor sends everything, so leaving the CV out drops it
    assert again["cv_asset_id"] is None and again["cv_name"] is None and again["target_roles"] == []
    assert s.run(f"SELECT count(*) FROM identity.career_profiles WHERE user_id = '{ANA}'") == "1"


def test_someone_elses_cv_and_unknown_places_are_refused(s) -> None:
    with pytest.raises(ValidationFailed) as err:
        save(BEN, B_ACC, cv_asset_id=CV)
    assert err.value.code == "bad_cv"
    with pytest.raises(ValidationFailed) as err:
        save(location_ids=[uuid.uuid4()])
    assert err.value.code == "bad_location"


def test_profile_belongs_to_the_personal_account_whatever_the_acting_one(s) -> None:
    save()
    assert run(career.get(ctx(ANA, E_ACC)))["profile"]["full_name"] == "Ana Hoxha"   # acting for another page
    assert run(career.get(ctx(BEN, B_ACC))) is None


def test_jobs_for_you_best_first_without_own_posts(s) -> None:
    save(target_roles=["Backend developer"], needs_visa=True)
    out = run(career.for_you(ctx(ANA, A_ACC), limit=20, visa_only=False))
    ids = [i["id"] for i in out["items"]]
    assert ids[0] == str(DEV_JOB) and str(ANA_JOB) not in ids and str(CHEF_JOB) not in ids
    top = out["items"][0]
    assert top["match"]["level"] == "strong" and top["match"]["reasons"]["visa"] == "sponsors"
    assert top["company"]["name"] == "Hotel Arta" and top["visa_sponsorship"] is True
    citizens = next(i for i in out["items"] if i["id"] == str(CITIZENS_JOB))
    assert citizens["match"]["score"] <= 35 and citizens["match"]["reasons"]["visa"] == "citizens_only"
    visa = run(career.for_you(ctx(ANA, A_ACC), limit=20, visa_only=True))
    assert [i["id"] for i in visa["items"]] == [str(DEV_JOB)]


def test_fit_on_the_job_page_and_on_the_application(s) -> None:
    save(target_roles=["Backend developer"])
    fit = run(career.match_for(ctx(ANA, A_ACC), DEV_JOB))["match"]
    assert fit["reasons"]["skills"] == ["Python", "PostgreSQL", "Docker"]
    with pytest.raises(NotFound):
        run(career.match_for(ctx(ANA, A_ACC), uuid.uuid4()))
    out = run(jobs.apply(ctx(ANA, A_ACC), DEV_JOB, jobs.ApplyIn(profile=PROFILE, answers=[], note="")))
    assert out["match_score"] == fit["score"]
    assert s.run(f"SELECT match_score FROM listing.job_applications WHERE id = '{out['application_id']}'") == str(fit["score"])
    # applied: it leaves "jobs for you" and shows in the person's own list
    assert str(DEV_JOB) not in [i["id"] for i in run(career.for_you(ctx(ANA, A_ACC), limit=20, visa_only=False))["items"]]
    mine = run(career.my_applications(ctx(ANA, A_ACC), offset=0, limit=20))
    assert [(m["title"], m["status"], m["company"], m["match_score"]) for m in mine] == [
        ("Backend developer", "applied", "Hotel Arta", fit["score"])]


def test_application_without_a_saved_profile_is_scored_from_what_was_sent(s) -> None:
    out = run(jobs.apply(ctx(BEN, B_ACC), CHEF_JOB, jobs.ApplyIn(
        profile={"full_name": "Ben Kola", "headline": "Chef", "skills": ["Italian kitchen"]}, answers=[], note="")))
    assert out["match_score"] == 100


def test_the_profile_and_applications_are_in_the_export_and_can_be_deleted(s) -> None:
    save(target_roles=["Backend developer"])
    run(jobs.apply(ctx(ANA, A_ACC), DEV_JOB, jobs.ApplyIn(profile=PROFILE, answers=[], note="")))
    data = run(identity.export_my_data(ctx(ANA, A_ACC)))
    assert data["career_profile"][0]["target_roles"] == ["Backend developer"]
    assert [a["title"] for a in data["job_applications"]] == ["Backend developer"]
    run(career.delete(ctx(ANA, A_ACC)))
    assert run(career.get(ctx(ANA, A_ACC))) is None
