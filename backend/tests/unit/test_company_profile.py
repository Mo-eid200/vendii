"""Companies, part 2: the company page (jobs tab, tab counts, verified domain, industry) and following a page."""

from __future__ import annotations

import pytest

from tests.unit.test_company_phase1 import BOSS, ORG, ORG_ACC, TEAM, _run
from tests.unit.test_listing_and_search import _psql, _render, pg_available
from tests.unit.test_search_pipeline_sql import FIXTURE
from vendii.modules.profiles.follows import (
    DEFAULT_KIND,
    FOLLOWERS_TO_TELL_SQL,
    NEW_POST_SQL,
    TARGET_SQL,
    follow_kind,
)
from vendii.modules.profiles.service import JOB_OPTIONS_SQL, LISTING_COUNTS_SQL, PROFILE_SQL, job_row

needs_pg = pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")

FAN = "00000000-0000-7000-8000-00000000aa11"     # the fixture's person
FAN2_USER = "00000000-0000-7000-8000-0000000cc010"
FAN2 = "00000000-0000-7000-8000-0000000cc011"
JOB = "00000000-0000-7000-8000-0000000cc101"


# --- pure rules -------------------------------------------------------------------------------------------------

def test_jobs_and_listings_are_told_apart():
    assert follow_kind("jobs") == "followed_new_job"
    assert follow_kind("real_estate") == DEFAULT_KIND == "followed_new_listing"
    assert follow_kind(None) == DEFAULT_KIND


def _card(**attrs):
    return {"id": JOB, "code": "JB1234", "title": "Backend engineer", "category_name": "IT",
            "location": {"name": "Tirana"}, "published_at": "2026-12-18T10:00:00+00:00",
            "price": {"amount": 1500, "currency": "EUR", "period": "month"}, "promotion_level": 0,
            "attributes": attrs}


LABELS = {("employment_type", "full_time"): {"en": "Full-time", "ar": "دوام كامل"},
          ("work_mode", "hybrid"): {"en": "Hybrid"},
          ("experience_level", "senior"): {"en": "Senior"}}


def test_job_row_reads_the_card_in_the_readers_language():
    row = job_row(_card(employment_type=["full_time"], work_mode="hybrid", experience_level="senior",
                        work_authorization="visa_sponsorship"), LABELS, "ar")
    assert row.employment_type == ["دوام كامل"]
    assert row.work_mode == ["Hybrid"]            # falls back to English
    assert row.experience_level == "Senior"
    assert row.visa_sponsorship and not row.work_permit_support
    assert row.salary == {"amount": 1500, "currency": "EUR", "period": "month"}
    assert row.location == "Tirana" and row.code == "JB1234"


def test_job_row_without_salary_or_fields():
    card = _card()
    card["price"] = {"amount": None, "currency": "EUR"}
    row = job_row(card, {}, "en")
    assert row.salary is None and row.employment_type == [] and row.experience_level is None
    assert not row.visa_sponsorship


def test_job_row_unknown_option_still_reads():
    assert job_row(_card(work_mode="four_day_week"), {}, "en").work_mode == ["four day week"]


# --- on PostgreSQL ------------------------------------------------------------------------------------------------

FOLLOWERS = f"""
INSERT INTO identity.users (id, email) VALUES ('{FAN2_USER}', 'fan2@test.vendii');
INSERT INTO identity.accounts (id, kind, user_id, display_name) VALUES ('{FAN2}', 'individual', '{FAN2_USER}', 'Fan Two');
UPDATE identity.organizations SET industry = 'Real estate', email_domain = 'teamhomes.al', domain_verified_at = now(),
  trade_name = 'Team Homes Sh.p.k.' WHERE id = '{ORG}';
UPDATE identity.accounts SET handle = 'team-homes' WHERE id = '{ORG_ACC}';
INSERT INTO identity.follows (follower_account_id, account_id) VALUES ('{FAN}', '{ORG_ACC}');
INSERT INTO identity.follows (follower_account_id, account_id, notify) VALUES ('{FAN2}', '{ORG_ACC}', false);
"""


@needs_pg
def test_nobody_follows_themselves():
    res = _psql("BEGIN;\n" + FIXTURE + f"INSERT INTO identity.follows (follower_account_id, account_id) "
                f"VALUES ('{FAN}', '{FAN}');\nROLLBACK;")
    assert res.returncode != 0 and "follows_not_self" in res.stderr


@needs_pg
def test_profile_shows_followers_industry_and_verified_domain():
    sql = PROFILE_SQL + f" WHERE a.id = '{ORG_ACC}'"
    out = _run(TEAM, FOLLOWERS, "SELECT 'P:' || followers || '|' || industry || '|' || verified_domain FROM (" + sql + ") p;")
    assert "P:2|Real estate|teamhomes.al" in out, out


@needs_pg
def test_domain_shows_only_once_checked():
    sql = PROFILE_SQL + f" WHERE a.id = '{ORG_ACC}'"
    out = _run(TEAM, FOLLOWERS, f"UPDATE identity.organizations SET domain_verified_at = NULL WHERE id = '{ORG}';",
               "SELECT 'D:' || coalesce(verified_domain, '-') FROM (" + sql + ") p;")
    assert "D:-" in out


@needs_pg
def test_target_found_by_handle_or_id():
    for key in ("team-homes", ORG_ACC):
        out = _run(TEAM, FOLLOWERS, "SELECT 'T:' || kind || '|' || name FROM (" + _render(TARGET_SQL, {"h": key}) + ") t;")
        assert "T:organization|Team Homes Sh.p.k." in out


@needs_pg
def test_listing_counts_by_sector():
    out = _run(TEAM, "SELECT 'C:' || sector_key || '=' || n FROM (" + _render(LISTING_COUNTS_SQL, {"a": ORG_ACC}) + ") c;")
    assert "C:" not in out   # nothing indexed for the team yet: the tabs read zero, not an error


def _job(age: str = "1 hour") -> str:
    return f"""
INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
  SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE sector_key = 'jobs' AND is_leaf
  ON CONFLICT DO NOTHING;
INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id, transaction_type,
  schema_version, country_code, title, original_locale, status, published_at, location_id, public_code)
SELECT '{JOB}', '{ORG_ACC}', '{BOSS}', 'agency', 'jobs', c.id, 'job', 9999, 'AL', 'Sales agent', 'sq', 'active',
       now() - interval '{age}', l.id, 'JB0001'
  FROM catalog.categories c, geo.locations l
 WHERE c.sector_key = 'jobs' AND c.is_leaf AND l.path = 'al.tirana.tirana.blloku' LIMIT 1;
"""


def _tell(kind: str = "followed_new_job") -> str:
    return _render(FOLLOWERS_TO_TELL_SQL, {"a": ORG_ACC, "a_text": ORG_ACC, "kind": kind, "quiet": 24, "lim": 100})


@needs_pg
def test_new_job_is_news_and_reaches_followers_who_want_it():
    out = _run(TEAM, FOLLOWERS, _job(),
               "SELECT 'N:' || sector_key || '|' || account_kind || '|' || is_news FROM ("
               + _render(NEW_POST_SQL, {"id": JOB, "fresh": 2}) + ") p;",
               "SELECT 'F:' || follower_account_id FROM (" + _tell() + ") f;")
    assert "N:jobs|organization|true" in out, out
    assert f"F:{FAN}" in out and f"F:{FAN2}" not in out      # the second fan muted this page


@needs_pg
def test_renewed_old_post_is_not_news():
    out = _run(TEAM, FOLLOWERS, _job("30 days"),
               "SELECT 'N:' || is_news FROM (" + _render(NEW_POST_SQL, {"id": JOB, "fresh": 2}) + ") p;")
    assert "N:false" in out


@needs_pg
def test_one_note_per_page_per_day():
    note = (f"INSERT INTO notify.notifications (account_id, kind, title_key, params, link) VALUES ('{FAN}', "
            f"'followed_new_job', 'notify.followed_new_job', '{{\"account_id\": \"{ORG_ACC}\"}}', '/l/JB0000');")
    out = _run(TEAM, FOLLOWERS, note, "SELECT 'F:' || follower_account_id FROM (" + _tell() + ") f;",
               "SELECT 'L:' || follower_account_id FROM (" + _tell("followed_new_listing") + ") f;")
    assert f"F:{FAN}" not in out           # already heard about a job from this page today
    assert f"L:{FAN}" in out               # a new listing is a different note


@needs_pg
def test_closed_follower_is_skipped():
    out = _run(TEAM, FOLLOWERS, f"UPDATE identity.accounts SET status = 'suspended' WHERE id = '{FAN}';",
               "SELECT 'F:' || follower_account_id FROM (" + _tell() + ") f;")
    assert f"F:{FAN}" not in out


@needs_pg
def test_job_labels_come_from_the_catalog():
    out = _run("SELECT 'O:' || key || '.' || value_key FROM ("
               + _render(JOB_OPTIONS_SQL, {"keys": ["work_authorization"]}) + ") o;")
    assert "O:work_authorization.visa_sponsorship" in out
