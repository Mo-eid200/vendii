"""Companies, part 1: who is offering a listing (owner / broker / company) and its search filter, the team board,
the company phone, the review clock and the saved promotion pick."""

from __future__ import annotations

import pytest

from tests.unit.test_listing_and_search import _psql, _render, pg_available
from tests.unit.test_search_pipeline_sql import FIXTURE, LID, ids
from vendii.core.errors import ValidationFailed
from vendii.modules.listing.agency import MEMBER_LISTINGS_SQL, PERFORMANCE_SQL, PERIODS
from vendii.modules.listing.service import PERSON_SELLER_TYPES, seller_role
from vendii.modules.search.indexer import UPSERT_VANILLA as UPSERT
from vendii.modules.search.query import SELLER_ROLES, SearchQuery, build, seller_param

needs_pg = pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")


# --- pure rules -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("seller_type", "role"), [
    ("owner", "owner"), ("private", "owner"), ("individual_broker", "broker"), ("licensed_agent", "broker"),
    ("agency", "company"), ("developer", "company"), ("dealer", "company"), ("business", "company"),
    ("property_manager", "company"), (None, None),
])
def test_seller_role_groups(seller_type, role):
    assert seller_role(seller_type) == role


def test_people_can_only_pick_owner_or_broker():
    assert set(PERSON_SELLER_TYPES.values()) == {"owner", "individual_broker", "licensed_agent"}
    assert "agency" not in PERSON_SELLER_TYPES and "business" not in PERSON_SELLER_TYPES


def test_seller_param_reads_a_comma_list():
    assert seller_param(None) == ()
    assert seller_param("owner, Broker") == ("owner", "broker")
    assert seller_param("owner,broker,company,owner") == ("owner", "broker", "company")


def test_unknown_seller_group_is_refused():
    with pytest.raises(ValidationFailed):
        build(SearchQuery(country="AL", seller=("landlord",)), {})


def test_seller_filter_adds_a_condition_only_when_it_narrows():
    assert "seller_role" in build(SearchQuery(country="AL", seller=("owner",)), {}).sql
    assert "seller_role" not in build(SearchQuery(country="AL", seller=SELLER_ROLES), {}).sql
    assert "seller_role" not in build(SearchQuery(country="AL"), {}).sql


def test_board_periods():
    assert PERIODS == {"7d": 7, "30d": 30, "90d": 90, "365d": 365}


# --- on PostgreSQL ------------------------------------------------------------------------------------------------

def _run(*statements: str) -> str:
    res = _psql("BEGIN;\n" + FIXTURE + "\n".join(statements) + "\nROLLBACK;")
    assert res.returncode == 0, res.stderr
    return res.stdout


@needs_pg
def test_sql_role_matches_python():
    out = _run("SELECT string_agg(t || '=' || listing.seller_role(t), ',' ORDER BY t) FROM unnest(ARRAY"
               "['owner','private','individual_broker','licensed_agent','agency','developer','dealer','business']) t;")
    line = next(x for x in out.splitlines() if "owner=" in x)
    pairs = dict(p.split("=") for p in line.strip().split(","))
    assert pairs == {t: seller_role(t) for t in pairs}


@needs_pg
@pytest.mark.parametrize(("kind", "expected"), [
    ("real_estate_agency", "agency"), ("property_manager", "property_manager"), ("developer", "developer"),
    ("dealership", "dealer"), ("car_rental", "dealer"), ("store", "business"), ("business", "business"),
])
def test_company_kind_gives_the_listing_type(kind, expected):
    assert f"T:{expected}" in _run(f"SELECT 'T:' || listing.org_listing_seller_type('{kind}');")


@needs_pg
@pytest.mark.parametrize(("seller", "hit"), [(("owner",), True), (("broker",), False), (("company",), False),
                                             (("broker", "owner"), True)])
def test_search_filters_by_who_is_offering(seller, hit):
    built = build(SearchQuery(country="AL", seller=seller), ids())
    out = _run(_render(UPSERT, {"id": LID}) + ";",
               f"SELECT 'HIT:' || listing_id FROM ({_render(built.sql, built.params)}) hits;")
    assert (f"HIT:{LID}" in out) is hit, out


@needs_pg
def test_broker_listing_card_and_column_say_broker():
    out = _run(f"UPDATE listing.listings SET seller_type = 'individual_broker' WHERE id = '{LID}';",
               _render(UPSERT, {"id": LID}) + ";",
               f"SELECT 'R:' || (card->'seller'->>'role') || '|' || seller_role FROM search.listing_documents "
               f"WHERE listing_id = '{LID}';")
    assert "R:broker|broker" in out, out


@needs_pg
def test_one_company_number_per_kind():
    res = _psql("BEGIN;\n" + FIXTURE + """
INSERT INTO identity.contact_channels (account_id, kind, value, value_hash, verified_at)
  VALUES ('00000000-0000-7000-8000-00000000aa11', 'phone', '+355690000010', 'h1', now());
INSERT INTO identity.contact_channels (account_id, kind, value, value_hash, verified_at)
  VALUES ('00000000-0000-7000-8000-00000000aa11', 'phone', '+355690000011', 'h2', now());
ROLLBACK;""")
    assert res.returncode != 0 and "ux_contact_account_kind" in res.stderr


@needs_pg
def test_business_phone_codes_are_allowed():
    out = _run("INSERT INTO identity.otp_challenges (channel, destination, purpose, code_hash, expires_at) "
               "VALUES ('whatsapp', '+355690000012', 'verify_business_phone', 'x', now() + interval '10 minutes');",
               "SELECT 'OK:' || count(*) FROM identity.otp_challenges WHERE purpose = 'verify_business_phone';")
    assert "OK:1" in out


@needs_pg
def test_promotion_pick_must_be_a_small_object():
    ok = _run(f"""UPDATE listing.listings SET promotion_pick = '{{"tier": "top"}}' WHERE id = '{LID}';""",
              f"SELECT 'P:' || (promotion_pick->>'tier') FROM listing.listings WHERE id = '{LID}';")
    assert "P:top" in ok
    res = _psql("BEGIN;\n" + FIXTURE + f"UPDATE listing.listings SET promotion_pick = '[1]' WHERE id = '{LID}';\nROLLBACK;")
    assert res.returncode != 0 and "listings_promotion_pick_shape" in res.stderr


ORG = "00000000-0000-7000-8000-0000000bb001"
ORG_ACC = "00000000-0000-7000-8000-0000000bb002"
BOSS = "00000000-0000-7000-8000-0000000bb010"
AGENT = "00000000-0000-7000-8000-0000000bb011"
GONE = "00000000-0000-7000-8000-0000000bb012"
TEAM = f"""
INSERT INTO identity.users (id, email) VALUES ('{BOSS}', 'boss@team.vendii'), ('{AGENT}', 'agent@team.vendii'),
  ('{GONE}', 'gone@team.vendii');
INSERT INTO identity.organizations (id, kind, legal_name, country_code) VALUES ('{ORG}', 'real_estate_agency', 'Team Homes', 'AL');
INSERT INTO identity.accounts (id, kind, organization_id, display_name) VALUES ('{ORG_ACC}', 'organization', '{ORG}', 'Team Homes');
INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES ('{ORG}', '{BOSS}', 'owner'),
  ('{ORG}', '{AGENT}', 'agent');
INSERT INTO identity.organization_members (organization_id, user_id, role, removed_at) VALUES ('{ORG}', '{GONE}', 'agent', now());
-- the agent posted two (one live, one sold this week); the boss posted one and assigned it to the agent;
-- the colleague who left still has one live listing
INSERT INTO listing.listings (id, account_id, created_by_user_id, agent_user_id, seller_type, sector_key, category_id,
  transaction_type, schema_version, country_code, title, original_locale, status, created_at, published_at, location_id)
SELECT x.id::uuid, '{ORG_ACC}', x.by::uuid, x.agent::uuid, 'agency', 'real_estate', c.id, 'sale', 9999, 'AL', x.title, 'sq',
       x.status, now() - x.age, now() - x.age, l.id
  FROM catalog.categories c, geo.locations l,
       (VALUES ('00000000-0000-7000-8000-0000000bb101', '{AGENT}', NULL, 'Flat A', 'active', interval '2 days'),
               ('00000000-0000-7000-8000-0000000bb102', '{AGENT}', NULL, 'Flat B', 'sold', interval '40 days'),
               ('00000000-0000-7000-8000-0000000bb103', '{BOSS}', '{AGENT}', 'Flat C', 'active', interval '100 days'),
               ('00000000-0000-7000-8000-0000000bb104', '{GONE}', NULL, 'Flat D', 'active', interval '5 days'))
         AS x(id, by, agent, title, status, age)
 WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';
INSERT INTO listing.status_history (listing_id, from_status, to_status, changed_at)
  VALUES ('00000000-0000-7000-8000-0000000bb102', 'active', 'sold', now() - interval '3 days');
INSERT INTO listing.stats_daily (listing_id, day, views, conversations, phone_reveals)
  VALUES ('00000000-0000-7000-8000-0000000bb101', current_date, 40, 3, 1),
         ('00000000-0000-7000-8000-0000000bb103', current_date - 1, 10, 1, 0),
         ('00000000-0000-7000-8000-0000000bb103', current_date - 60, 99, 9, 9);
"""


def _board(days: int) -> dict[str, list[str]]:
    sql = _render(PERFORMANCE_SQL, {"a": ORG_ACC, "o": ORG, "since": f"{days} days"}).replace(
        "'" + f"{days} days" + "'", f"now() - interval '{days} days'")
    out = _run(TEAM, "SELECT user_id || '|' || coalesce(role, '-') || '|' || left_team || '|' || posted || '|' || live "
                     "|| '|' || sold || '|' || views || '|' || messages || '|' || calls FROM (" + sql + ") b;")
    return {line.split("|")[0]: line.split("|")[1:] for line in out.strip().splitlines() if "|" in line}


@needs_pg
def test_board_counts_each_colleague():
    board = _board(30)
    # agent: posted Flat A in the period (Flat B is older), live A + C (assigned), sold B this week,
    # views/messages/calls from A and C inside the 30 days only
    assert board[AGENT] == ["agent", "false", "1", "2", "1", "50", "4", "1"]
    assert board[BOSS] == ["owner", "false", "0", "0", "0", "0", "0", "0"]
    # someone who left stays while they still have a listing here
    assert board[GONE] == ["agent", "true", "1", "1", "0", "0", "0", "0"]  # keeps the role they had


@needs_pg
def test_board_period_widens_the_counts():
    board = _board(90)
    assert board[AGENT][2] == "2" and board[AGENT][5] == "149"


@needs_pg
def test_member_listings_follow_the_assignment():
    sql = _render(MEMBER_LISTINGS_SQL, {"a": ORG_ACC, "u": AGENT, "st": "live", "lim": 50})
    out = _run(TEAM, "SELECT 'L:' || title FROM (" + sql + ") x ORDER BY title;")
    assert "L:Flat A" in out and "L:Flat C" in out and "L:Flat B" not in out and "L:Flat D" not in out
    closed = _render(MEMBER_LISTINGS_SQL, {"a": ORG_ACC, "u": AGENT, "st": "closed", "lim": 50})
    assert "L:Flat B" in _run(TEAM, "SELECT 'L:' || title FROM (" + closed + ") x;")
