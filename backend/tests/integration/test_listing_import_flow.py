"""Import preview end to end on the test database: a MerrJep ad is read, matched onto the category form with
where each value came from, the model fills only what's left (and only with a quote), nothing is saved."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from tests.unit.test_listing_import import MJ_CAR, MJ_CAR_URL, MJ_FLAT, MJ_FLAT_URL  # noqa: E402
from vendii.config import Settings  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import ValidationFailed  # noqa: E402
from vendii.modules.ai import llm  # noqa: E402
from vendii.modules.listing import importer, tools  # noqa: E402

SETTINGS = Settings()
USER = uuid.UUID("00000000-0000-7000-8000-0000000e0001")
ACC = uuid.UUID("00000000-0000-7000-8000-0000000e0011")
CTX = RequestContext(actor=Actor(kind="user", user_id=USER, account_id=ACC, locale="en"), trace_id="t", country="AL")


def opts(*vals: str) -> list[dict[str, Any]]:
    return [{"value": v, "label": {"en": v.replace("_", " ").title()}} for v in vals]


CAR_UI = {"by_transaction_type": {"sale": {"groups": [{"key": "basics", "fields": [
    {"key": "make", "widget": "select", "required": True, "label": {"en": "Make"}, "options": opts("audi", "bmw")},
    {"key": "model", "widget": "select", "required": True, "label": {"en": "Model"}, "depends_on": "make",
     "options": [{"value": "q5", "label": {"en": "Q5"}, "parent": "audi"},
                 {"value": "sq5", "label": {"en": "SQ5"}, "parent": "audi"}]},
    {"key": "year", "widget": "year", "required": True, "label": {"en": "Year"}},
    {"key": "mileage_km", "widget": "measure", "required": True, "label": {"en": "Mileage"}, "unit": "km"},
    {"key": "fuel_type", "widget": "select", "required": True, "label": {"en": "Fuel"},
     "options": opts("petrol", "diesel")},
    {"key": "transmission", "widget": "select", "label": {"en": "Transmission"}, "options": opts("manual", "automatic")},
    {"key": "color", "widget": "select", "label": {"en": "Colour"}, "options": opts("black", "white")},
    {"key": "customs_cleared", "widget": "switch", "label": {"en": "Customs cleared"}},
    {"key": "body_type", "widget": "select", "label": {"en": "Body type"}, "options": opts("suv", "sedan")},
    {"key": "power_kw", "widget": "measure", "label": {"en": "Power"}, "unit": "kW"},
]}]}}}
FLAT_UI = {"by_transaction_type": {tx: {"groups": [{"key": "basics", "fields": [
    {"key": "area_m2", "widget": "measure", "required": True, "label": {"en": "Living area"}, "unit": "m²"},
    {"key": "bedrooms", "widget": "number", "required": True, "label": {"en": "Bedrooms"}},
    {"key": "floor", "widget": "number", "label": {"en": "Floor"}},
    {"key": "condition", "widget": "select", "label": {"en": "Condition"}, "options": opts("new", "good")},
    {"key": "furnishing", "widget": "select", "label": {"en": "Furnishing"},
     "options": opts("unfurnished", "fully_furnished")},
    {"key": "has_elevator", "widget": "switch", "label": {"en": "Elevator"}},
    {"key": "heating", "widget": "select", "label": {"en": "Heating"}, "options": opts("central", "autonomous")},
]}]} for tx in ("sale", "rent_long")}}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    pages = {MJ_CAR_URL: MJ_CAR, MJ_FLAT_URL: MJ_FLAT}

    async def fake_get(url, *, max_bytes, accept, proxy=None, timeout_s=8.0):
        if url not in pages:
            raise importer.ImportBlocked("the page answered 404", code="import_unreachable")
        return url, "text/html", pages[url].encode()

    monkeypatch.setattr(importer, "safe_get", fake_get)
    monkeypatch.setattr(llm, "enabled", lambda settings: False)
    sess.begin()
    for path, ui in (("vehicles.cars", CAR_UI), ("real_estate.residential.apartments", FLAT_UI)):
        txs = list(ui["by_transaction_type"])
        js = json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema",
                         "$defs": {t: {"type": "object", "properties": {}, "required": []} for t in txs}})
        sess.run(f"""
          INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
            SELECT id, 9997, '{js}', '{json.dumps(ui).replace("'", "''")}' FROM catalog.categories WHERE path = '{path}'
            ON CONFLICT DO NOTHING;
          UPDATE catalog.categories SET current_schema_version = 9997 WHERE path = '{path}';""")
    from vendii.modules.catalog import service as catalog

    catalog._schema_cache.clear()
    yield sess
    sess.rollback()
    sess.close()
    catalog._schema_cache.clear()


def test_merrjep_car_fills_the_form_with_sources(s) -> None:
    p = run(tools.import_preview(SETTINGS, CTX, url=MJ_CAR_URL, text=None, attested=True, category_id=None))
    assert p["category"]["path"] == "vehicles.cars" and p["transaction_type"] == "sale"
    assert p["source"]["reader"] == "merrjep"
    assert p["price"] == {"amount_minor": 1150000, "currency": "ALL"}
    assert p["attributes"] == {"make": "audi", "model": "sq5", "year": 2015, "mileage_km": 180000.0,
                               "fuel_type": "petrol", "transmission": "automatic", "color": "black",
                               "customs_cleared": True}
    by_key = {f["key"]: f for f in p["fields"]}
    assert by_key["mileage_km"]["source"] == {"label": "Kilometrazha", "value": "180 000 - 189 999"}
    assert by_key["mileage_km"]["display"] == "180 000 km" and by_key["fuel_type"]["display"] == "Petrol"
    assert all(f["via"] == "page" for f in p["fields"])
    assert [f["key"] for f in p["fields"]][:3] == ["make", "model", "year"]        # the form's own order
    assert len(p["images"]) == 3 and "contacts_removed" in p["warnings"]
    assert p["ai"] == "off"
    assert {m["key"] for m in p["missing_recommended"]} >= {"body_type", "power_kw"}
    used = {x["label"] for x in p["specs"] if x["used"]}
    assert {"Viti", "Kilometrazha", "Prodhuesi", "Lloji i njoftimit"} <= used


def test_merrjep_flat_rent_and_ai_fills_only_what_is_left(s, monkeypatch) -> None:
    asked: dict[str, Any] = {}

    async def fake_ai(settings, system, messages, **kw):
        asked["prompt"] = messages[0]["content"]
        return {"attributes": {"heating": "central", "floor": 3, "furnishing": "unfurnished"},
                "evidence": {"heating": "ngrohje qendrore", "floor": "KATI 3 BANIM", "furnishing": "pa mobilje"}}

    monkeypatch.setattr(llm, "enabled", lambda settings: True)
    monkeypatch.setattr(llm, "chat_json", fake_ai)
    p = run(tools.import_preview(SETTINGS, CTX, url=MJ_FLAT_URL, text=None, attested=True, category_id=None))
    assert p["category"]["path"] == "real_estate.residential.apartments"
    assert p["transaction_type"] == "rent_long" and p["period"] == "month"
    a = p["attributes"]
    assert a["bedrooms"] == 1 and a["area_m2"] == 50.0 and a["condition"] == "new"
    assert a["furnishing"] == "fully_furnished"          # the ad's own words win; the model can't overwrite
    assert a["floor"] == 3                                # the floor was mined from the text already
    assert "heating" not in a                             # no "qendrore" in the ad: the model's guess is dropped
    assert p["ai"] == "used"
    assert '"heating"' in asked["prompt"] and '"bedrooms"' not in asked["prompt"].split('"missing"')[1]
    assert p["location"] is None or "tiran" in p["location"]["path"]


def test_needs_the_owner_confirmation(s) -> None:
    with pytest.raises(ValidationFailed) as e:
        run(tools.import_preview(SETTINGS, CTX, url=MJ_CAR_URL, text=None, attested=False, category_id=None))
    assert e.value.code == "import_not_attested"


def test_a_page_read_in_the_sellers_browser_is_parsed_not_fetched(s, monkeypatch) -> None:
    async def no_fetch(*a, **k):
        raise AssertionError("a captured page must not be fetched")

    monkeypatch.setattr(importer, "safe_get", no_fetch)
    p = run(tools.import_preview(SETTINGS, CTX, url=MJ_CAR_URL, text=None, attested=True, category_id=None, html=MJ_CAR))
    assert p["source"]["captured"] is True and p["source"]["found"][0] == "browser"
    assert p["category"]["path"] == "vehicles.cars" and p["attributes"]["mileage_km"] == 180000.0
    assert len(p["images"]) == 3


def test_block_pages_point_to_the_browser(s, monkeypatch) -> None:
    from tests.unit.test_listing_import import CF_BLOCK

    with pytest.raises(ValidationFailed) as e:   # the seller captured the block page itself
        run(tools.import_preview(SETTINGS, CTX, url=MJ_CAR_URL, text=None, attested=True, category_id=None, html=CF_BLOCK))
    assert e.value.code == "import_capture_blocked"

    async def blocked_page(url, *, max_bytes, accept, proxy=None, timeout_s=8.0):
        return url, "text/html", CF_BLOCK.encode()

    monkeypatch.setattr(importer, "safe_get", blocked_page)  # the site answered 200 with a bot check
    with pytest.raises(ValidationFailed) as e:
        run(tools.import_preview(SETTINGS, CTX, url=MJ_CAR_URL, text=None, attested=True, category_id=None))
    assert e.value.code == "import_site_blocked"
    with pytest.raises(ValidationFailed) as e:   # a captured page still needs its address and the owner's word
        run(tools.import_preview(SETTINGS, CTX, url=None, text=None, attested=True, category_id=None, html=MJ_CAR))
    assert e.value.code in {"import_bad_url", "import_empty"}
    with pytest.raises(ValidationFailed) as e:
        run(tools.import_preview(SETTINGS, CTX, url=MJ_CAR_URL, text=None, attested=False, category_id=None, html=MJ_CAR))
    assert e.value.code == "import_not_attested"
