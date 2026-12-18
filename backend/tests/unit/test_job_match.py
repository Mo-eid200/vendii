"""Jobs part 3: how well a job fits a person (pure rules, no database)."""

from __future__ import annotations

from vendii.modules.jobs.career import CareerIn
from vendii.modules.jobs.match import Job, Seeker, language_codes, norm, score

DEV = {"headline": "Backend developer", "years_experience": 4, "skills": ["Python", "PostgreSQL", "Docker", "C++", "Node.js"],
       "languages": [{"language": "English", "level": "fluent"}, {"language": "Shqip", "level": "native"}]}


def _job(title="Backend developer", description="We use Python, PostgreSQL and Docker on AWS.", **attrs):
    return Job.build(title=title, description=description, category="IT", attributes=attrs,
                     location_path=attrs.pop("_path", "al.tirana.tirana"))


def test_words_are_found_whole_and_keep_cpp_and_dotjs():
    assert " c++ " in norm("We need C++.") and " node.js " in norm("Node.js, React")
    assert " java " not in norm("JavaScript")


def test_language_names_in_any_language_become_codes():
    assert language_codes([{"language": "English"}, {"language": "Shqip"}, "italiano", {"language": "الألمانية"}]) == {
        "en", "sq", "it", "de"}
    assert language_codes(None) == set()


def test_strong_fit_names_its_reasons():
    out = score(Seeker.build(DEV), _job(experience_level="mid", job_languages=["en", "sq"]))
    assert out["level"] == "strong" and out["score"] == 89   # 3 of the 4 skills that make a full skills fit
    assert out["reasons"]["skills"] == ["Python", "PostgreSQL", "Docker"]
    assert out["reasons"]["role"] is True and out["reasons"]["experience"] == "meets"
    assert out["reasons"]["languages_missing"] == []


def test_a_different_job_scores_low():
    out = score(Seeker.build(DEV), _job(title="Chef", description="Italian kitchen, pasta and pizza.", experience_level="senior"))
    assert out["level"] == "low" and out["reasons"]["role"] is False and out["reasons"]["skills"] == []
    assert out["reasons"]["experience"] == "close"


def test_parts_count_only_when_both_sides_say_something():
    bare = score(Seeker.build({"skills": ["Python", "Docker", "PostgreSQL", "AWS"]}), _job(title="Engineer"))
    assert bare["score"] == 100 and "experience" not in bare["reasons"] and "languages_missing" not in bare["reasons"]


def test_missing_language_and_years_lower_the_score():
    out = score(Seeker.build(DEV), _job(experience_years=8, job_languages=["en", "it"]))
    assert out["reasons"]["experience"] == "below" and out["reasons"]["years_needed"] == 8
    assert out["reasons"]["languages_missing"] == ["it"]
    assert out["score"] < score(Seeker.build(DEV), _job())["score"]


def test_place_and_remote():
    want_durres = Seeker.build(DEV, location_paths=["al.durres"])
    assert score(want_durres, _job())["reasons"]["place"] is False
    assert score(Seeker.build(DEV, location_paths=["al.tirana"]), _job())["reasons"]["place"] is True
    remote = score(want_durres, _job(work_mode=["remote"]))
    assert remote["reasons"]["place"] is True and remote["reasons"]["remote"] is True
    office_only = Seeker.build(DEV, location_paths=["al.tirana"], work_modes=["remote"])
    assert score(office_only, _job(work_mode="on_site"))["reasons"]["place"] is False


def test_wrong_contract_type_lowers_but_does_not_hide():
    full = score(Seeker.build(DEV, employment_types=["full_time"]), _job(employment_type=["full_time"]))
    part = score(Seeker.build(DEV, employment_types=["full_time"]), _job(employment_type="part_time"))
    assert full["reasons"]["type"] is True and part["reasons"]["type"] is False
    assert part["score"] == round(full["score"] * 0.8)


def test_visa_needs():
    needs = Seeker.build(DEV, needs_visa=True)
    assert score(needs, _job(work_authorization=["visa_sponsorship"]))["reasons"]["visa"] == "sponsors"
    assert score(needs, _job(work_authorization="work_permit_support"))["reasons"]["visa"] == "permit_help"
    citizens = score(needs, _job(work_authorization="citizens_only"))
    assert citizens["reasons"]["visa"] == "citizens_only" and citizens["score"] <= 35
    assert score(needs, _job())["reasons"]["visa"] == "unknown"
    assert "visa" not in score(Seeker.build(DEV), _job(work_authorization="citizens_only"))["reasons"]


def test_empty_profile_is_empty():
    assert Seeker.build({}).empty and not Seeker.build({}, target_roles=["Driver"]).empty
    assert score(Seeker.build({}), _job())["score"] == 0


def test_target_roles_are_tidied():
    body = CareerIn(target_roles=["  Data   analyst ", "data analyst", "BI developer"])
    assert body.target_roles == ["Data analyst", "BI developer"]
