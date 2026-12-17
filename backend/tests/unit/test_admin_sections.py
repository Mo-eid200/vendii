"""The admin data menu: every table sits in one job-based section, named in all four languages."""

from vendii.modules.admin.registry import NAV_SECTION, RESOURCES, SECTIONS, check_registry

LANGS = ("en", "ar", "sq", "it")


def test_registry_is_consistent() -> None:
    assert check_registry() == []


def test_every_section_is_named_in_every_language() -> None:
    for key, title in SECTIONS:
        for lang in LANGS:
            assert title.get(lang, "").strip(), f"section {key} has no {lang} title"


def test_every_table_has_an_italian_name_and_a_known_section() -> None:
    known = {key for key, _ in SECTIONS}
    for res in RESOURCES.values():
        assert res.title.get("it", "").strip(), f"{res.key} has no it title"
        assert res.section in known, f"{res.key} is in unknown section {res.section}"


def test_every_section_has_tables() -> None:
    used = {res.section for res in RESOURCES.values()}
    assert {key for key, _ in SECTIONS} == used


def test_team_tables_sit_together() -> None:
    assert RESOURCES["staff_members"].section == "team"
    assert RESOURCES["audit_log"].section == "team"
    assert NAV_SECTION["mediation_fees"] == "deals"
