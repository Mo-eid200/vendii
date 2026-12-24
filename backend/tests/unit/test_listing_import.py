"""Importing a listing from another site: page layout reading, the MerrJep reader, the label dictionary,
and the AI mapping guard (no quote from the ad, no value)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from tests.harness import pgsession

pgsession.install_stubs()

from vendii.modules.listing import import_map, importer  # noqa: E402

# Laid out the way merrjep.al serves an ad (breadcrumb, gallery links, title, price, spec chips, description,
# shop box, the seller's other ads, similar ads).
MJ_CAR = """<!doctype html><html><head>
<title>2015 AUDI SQ5 3.0T FULL OPTIONS | Durrës | MerrJep.al</title>
<meta property="og:title" content="2015 AUDI SQ5 3.0T FULL OPTIONS | Durrës | MerrJep.al">
<meta property="og:image" content="https://media.merrjep.al/Image/859e69e2-d768-4397-83d0-819c9208a094/20261210/1280/1024/2015%20AUDI%20SQ5%203.0T%20FULL%20OPTIONS.jpeg?AllowCropping=True">
</head><body>
<header><nav><a href="/njoftime/">Njoftime</a><a href="/posto-njoftim-falas">Krijoni njoftim</a></nav></header>
<select><option>Makina</option><option>Apartamente</option></select>
<div class="container"><ul class="crumbs">
 <li><a href="/njoftime/">Njoftime</a></li><li><a href="/njoftime/durres">Durrës</a></li>
 <li><a href="/njoftime/automjete/durres">Automjete</a></li><li><a href="/njoftime/automjete/makina/durres">Makina</a></li>
 <li><a href="/njoftime/automjete/makina/audi/durres">Audi</a></li><li><a href="/njoftime/automjete/makina/audi/sq5/durres">SQ5</a></li>
 <li><a href="/njoftime/automjete/makina/audi/sq5">Audi, SQ5 në gjithë Shqipërinë</a></li></ul>
<div><span>Njoftimet e kompanisë</span> Publikuar: dhj 23 2026 05:29</div>
<div class="gallery"><ul>
 <li data-src="https://media.merrjep.al/Image/859e69e2-d768-4397-83d0-819c9208a094/20261210/500/400/2015-audi-sq5-3-0t-full-options.jpeg?AllowCropping=True"></li>
 <li data-src="https://media.merrjep.al/Image/a1a45a34-28f0-4d64-8ebb-31edadcb689b/20261210/500/400/2015-audi-sq5-3-0t-full-options.jpeg?AllowCropping=True"></li>
 <li data-src="https://media.merrjep.al/Image/99e4feae-a21d-4c93-9664-30ab5ae04356/20261210/500/400/2015-audi-sq5-3-0t-full-options.jpeg?AllowCropping=True"></li>
</ul>
<a href="https://media.merrjep.al/Image/859e69e2-d768-4397-83d0-819c9208a094/20261210/0/0/2015-audi-sq5-3-0t-full-options.jpeg?AllowCropping=True"><img src="https://www.merrjep.al/Content/Images/dark-skeleton-animated.svg" alt="x"></a>
</div>
<h1>2015 AUDI SQ5 3.0T FULL OPTIONS</h1>
<h4><span>11 500</span><span>LEK</span></h4>
<div class="financing"><h2>Financim me</h2><h4><span>939LEK</span><span>në muaj</span></h4><span>36 muaj</span></div>
<div class="tags">
 <a href="/njoftime/automjete/makina/ne-shitje?Prop=150"><span>Gjendje:</span><bdi>I përdorur - Në gjendje të mirë</bdi></a>
 <a href="/x"><span>Viti:</span><bdi>2015</bdi></a>
 <a href="/x"><span>Transmetuesi:</span><bdi>Automatik</bdi></a>
 <a href="/x"><span>Kilometrazha:</span><bdi>180 000 - 189 999</bdi></a>
 <a href="/x"><span>Karburanti:</span><bdi>Benzin</bdi></a>
 <a href="/x"><span>Targa:</span><bdi>Shqiptare</bdi></a>
 <a href="/njoftime/automjete/makina/ne-shitje">Lloji i njoftimit:Shitet</a>
 <a href="/x"><span>Njoftim nga:</span><bdi>Kompani</bdi></a>
 <a href="/x">Komuna:Durrës</a>
 <a href="/x">Ngjyra:E Zezë</a>
 <a href="/x">Prodhuesi:Audi</a>
 <a href="/x">Modeli:SQ5</a>
 <a href="/sherbimi">Dërgesat e MerrJep</a>
</div>
<div class="description"><div>2015 AUDI SQ5 - 3.0T FULL OPTIONS<br>- Motorri 3.0 Benzine Supercharged<br>- Kambio automatike 8G S Tronic<br>
- Tavan panoramik<br>- Kamera Parkimi<br>Ne gjendje perfekte gati per cdo prove.<br>Nr Cel: 0696568888</div>
<a href="">Përshkrimi i linkut</a>
<div><span>Informacionet e dyqanit</span><h4>Exclusive Cars</h4>
<div>Makinat me te mira ne treg me cmimet me konkuruese. Exclusive Cars është destinacioni juaj kryesor në Durrës
për blerjen dhe shitjen e makinave të përdorura të cilësisë së lartë, Mercedes, Audi, Volvo dhe Passat.</div></div>
<div>Kontakti</div><p>Durres</p><p><a href="tel:+355696568888">+355696568888</a></p>
</div>
<aside><h4>Njoftimet nga ky shitës:</h4>
<a href="/njoftim/2015-renault-capture-qm3-1-5-nafte/20331102"><img src="https://media.merrjep.al/Image/11111111-2222-3333-4444-555555555555/20261201/300/200/2015-renault-capture-qm3-1-5-nafte.jpeg"></a>
</aside></div></body></html>"""

MJ_FLAT = """<html><head><title>APARTAMENT ME QERA 1+1 MYSLYM SHYRI 65.000 LEKE | Tiranë | MerrJep.al</title></head><body>
<ul><li><a href="/njoftime/">Njoftime</a></li><li><a href="/njoftime/tirane">Tiranë</a></li>
<li><a href="/njoftime/imobiliare-vendbanime/tirane">Prona</a></li>
<li><a href="/njoftime/imobiliare-vendbanime/apartamente/tirane">Apartamente</a></li></ul>
<a href="https://media.merrjep.al/Image/9b5bec5c-f8b8-4da8-a421-85de8f37bf19/20260212/0/0/apartament-me-qera-1%2B1-myslym-shyri-65-000-leke.jpeg?AllowCropping=True">p</a>
<h1>APARTAMENT ME QERA 1+1 MYSLYM SHYRI 65.000 LEKE</h1>
<h4><span>65 000LEK</span></h4> / muaj
<div><a href="/x">Numri i dhomave: 2</a><a href="/x">Gjendje: I ri</a><a href="/x">Adresa/Rruga: MYSLYM SHYRI</a>
<a href="/x">Lloji i njoftimit:Jepet me qera</a><a href="/x">Komuna:Tiranë</a></div>
<div><div>JEPET APARTAMENT ME QERA<br>•1+1<br>•SIPERFAQE NETO 50 M2<br>•KATI 3 BANIM<br>•E MOBILUAR NE DETAJE<br>
•ME DY ASHENSOR<br>KONTAKTONI 0684447771</div><a href="">Përshkrimi i linkut</a><div>Informacionet e dyqanit</div></div>
</body></html>"""

MJ_CAR_URL = "https://www.merrjep.al/njoftim/2015-audi-sq5-3-0t-full-options/20331260"
MJ_FLAT_URL = "https://www.merrjep.al/njoftim/apartament-me-qera-1+1-myslym-shyri-65-000-leke/19215860"


def test_merrjep_car_page_reads_like_a_person_would() -> None:
    ex = importer.extract(MJ_CAR, MJ_CAR_URL)
    assert ex.adapter == "merrjep"
    assert ex.title == "2015 AUDI SQ5 3.0T FULL OPTIONS"
    assert (ex.price, ex.currency) == (11500.0, "ALL")
    labels = [s["label"] for s in ex.specs]
    assert labels[:4] == ["Gjendje", "Viti", "Transmetuesi", "Kilometrazha"]
    assert "Publikuar" not in labels and "Kontakti" not in labels
    assert ex.breadcrumbs[:3] == ["Durrës", "Automjete", "Makina"]
    # every gallery photo, at original size, none of the seller's other ads
    assert len(ex.images) == 3
    assert all("/0/0/" in u for u in ex.images)
    assert not any("renault" in u for u in ex.images)
    # the ad's description, without the shop's blurb or the phone number
    assert "Tavan panoramik" in ex.description
    assert "Exclusive Cars" not in ex.description
    assert "0696568888" not in ex.description
    assert ex.contacts_removed


def test_merrjep_flat_rent_by_the_month() -> None:
    ex = importer.extract(MJ_FLAT, MJ_FLAT_URL)
    assert (ex.price, ex.currency, ex.period) == (65000.0, "ALL", "month")
    assert ex.images == ["https://media.merrjep.al/Image/9b5bec5c-f8b8-4da8-a421-85de8f37bf19/20260212/0/0/"
                         "apartament-me-qera-1%2B1-myslym-shyri-65-000-leke.jpeg"]
    m = import_map.map_specs(ex.specs, sector="real_estate")
    assert m.transaction_type == "rent_long"
    assert m.attributes["bedrooms"] == 1          # "2 rooms" in Albania = 1 bedroom + living room
    assert m.attributes["condition"] == "new"
    assert "MYSLYM SHYRI" in m.address and "Tiranë" in m.address
    assert ex.attributes["area_m2"] == 50.0       # from the description
    assert import_map.category_candidates(" ".join(ex.breadcrumbs), ex.title)[0] == "real_estate.residential.apartments"


def test_label_dictionary_on_the_car() -> None:
    ex = importer.extract(MJ_CAR, MJ_CAR_URL)
    m = import_map.map_specs(ex.specs, sector="vehicles")
    a = m.attributes
    assert a["year"] == 2015 and a["mileage_km"] == 180000
    assert a["fuel_type"] == "petrol" and a["transmission"] == "automatic" and a["color"] == "black"
    assert a["make"] == "Audi" and a["model"] == "SQ5"
    assert a["customs_cleared"] is True            # Albanian plates
    assert m.transaction_type == "sale" and m.seller_type == "business"
    assert m.evidence["mileage_km"] == {"label": "Kilometrazha", "value": "180 000 - 189 999"}
    assert import_map.category_candidates(" ".join(ex.breadcrumbs), ex.title)[0] == "vehicles.cars"


@pytest.mark.parametrize(("label", "value", "want"), [
    ("Kilometraggio", "125.000 km", {"mileage_km": 125000}),
    ("Mileage", "60,000 miles", {"mileage_km": 96540}),
    ("Cilindrata", "1.968 cc", {"engine_cc": 1968}),
    ("Motori", "2.0 TDI 150 hp", {"engine_cc": 2000, "power_kw": 110}),
    ("Fuqia", "190 kW", {"power_kw": 190}),
    ("Alimentazione", "Gasolio", {"fuel_type": "diesel"}),
    ("Karburanti", "Benzinë/Gaz", {"fuel_type": "lpg"}),
    ("Cambio", "Manuale", {"transmission": "manual"}),
    ("Karroceria", "Fuoristrada", {"body_type": "suv"}),
    ("Kati", "3/7", {"floor": 3, "total_floors": 7}),
    ("Piano", "Piano terra", {"floor": 0}),
    ("Tipologjia", "2+1", {"bedrooms": 2}),
    ("Superficie", "85 m²", {"area_m2": 85.0}),
    ("Ashensor", "Po", {"has_elevator": True}),
    ("Parkim", "Jo", {"has_parking": False}),
    ("Arredamento", "Parzialmente arredato", {"furnishing": "semi_furnished"}),
    ("Ngrohja", "Kaldaje me gaz", {"heating": "autonomous"}),
    ("الوقود", "ديزل", {"fuel_type": "diesel"}),
])
def test_values_in_many_languages(label: str, value: str, want: dict[str, Any]) -> None:
    key = import_map.canonical_label(label)
    assert key is not None, label
    assert import_map.normalize(key, value) == want


def test_wanted_ads_and_ignored_labels() -> None:
    m = import_map.map_specs([{"label": "Lloji i njoftimit", "value": "Kërkohet me qera"},
                              {"label": "Publikuar", "value": "dhj 23 2026"}])
    assert m.transaction_type == "wanted"
    assert import_map.canonical_label("Publikuar") is None


GENERIC = """<html><head><meta property="og:title" content="Fiat 500 Lounge - AutoSite">
<meta property="og:image" content="https://cdn.autosite.example/ads/42/main.jpg">
<meta property="og:description" content="Fiat 500 Lounge del 2019 in ottime condizioni, unico proprietario, tagliandi"></head>
<body><main><article><header><h1>Fiat 500 Lounge</h1></header>
<p class="price">€ 9.900</p>
<div class="gallery"><a href="https://cdn.autosite.example/ads/42/1.jpg"></a><a href="https://cdn.autosite.example/ads/42/2.jpg"></a></div>
<table><tr><th>Anno</th><td>2019</td></tr><tr><th>Chilometraggio</th><td>48.000 km</td></tr>
<tr><th>Alimentazione</th><td>Benzina</td></tr><tr><th>Cambio</th><td>Manuale</td></tr></table>
<div class="text">Fiat 500 Lounge del 2019 in ottime condizioni, unico proprietario, tagliandi sempre fatti in concessionaria,
tetto panoramico, sensori di parcheggio. Chiamare al 333 1234567 o scrivere a mario@example.com</div>
</article></main>
<section><h3>Annunci simili</h3><img src="https://cdn.autosite.example/ads/77/main.jpg" width="300"></section></body></html>"""


def test_generic_site_tables_gallery_and_price() -> None:
    ex = importer.extract(GENERIC, "https://www.autosite.example/annuncio/42")
    assert ex.title == "Fiat 500 Lounge"
    assert (ex.price, ex.currency) == (9900.0, "EUR")
    assert {s["label"]: s["value"] for s in ex.specs}["Chilometraggio"] == "48.000 km"
    assert ex.images[:3] == ["https://cdn.autosite.example/ads/42/main.jpg", "https://cdn.autosite.example/ads/42/1.jpg",
                             "https://cdn.autosite.example/ads/42/2.jpg"]
    assert "tetto panoramico" in ex.description      # the full text, not the cut summary
    assert "mario@example.com" not in ex.description
    m = import_map.map_specs(ex.specs, sector="vehicles")
    assert m.attributes == {"year": 2019, "mileage_km": 48000, "fuel_type": "petrol", "transmission": "manual"}


def test_scrubbing_keeps_numbers_that_are_not_contacts() -> None:
    text, removed = importer.scrub_contacts("Kilometra 180 000 - 189 999, cmimi 11 200 000 lek.\nTel: +355 69 656 8888")
    assert "180 000 - 189 999" in text and "11 200 000" in text
    assert "656" not in text and removed


UI: dict[str, Any] = {"groups": [{"fields": [
    {"key": "fuel_type", "widget": "select", "label": {"en": "Fuel"},
     "options": [{"value": "petrol", "label": {"en": "Petrol"}}, {"value": "diesel", "label": {"en": "Diesel"}}]},
    {"key": "power_kw", "widget": "measure", "label": {"en": "Power"}},
    {"key": "doors", "widget": "number", "label": {"en": "Doors"}},
    {"key": "first_owner", "widget": "switch", "label": {"en": "First owner"}},
]}]}


def test_ai_mapping_keeps_only_what_the_ad_says(monkeypatch: pytest.MonkeyPatch) -> None:
    from vendii.modules.ai import llm

    seen: dict[str, Any] = {}

    async def fake(settings: Any, system: str, messages: list[dict[str, str]], **kw: Any) -> dict[str, Any]:
        seen["prompt"] = messages[0]["content"]
        return {"attributes": {"fuel_type": "diesel", "power_kw": 110, "doors": 5, "first_owner": True,
                               "not_a_field": 1},
                "evidence": {"fuel_type": "Motor nafte 2.0", "power_kw": "150 kuaj fuqi = 110 kW",
                             "first_owner": "single careful owner"}}

    monkeypatch.setattr(llm, "enabled", lambda s: True)
    monkeypatch.setattr(llm, "chat_json", fake)
    text = import_map.ad_text("VW Golf", "Motor nafte 2.0, 110 kW. Dogana e paguar.", [], [])
    attrs, quotes, status = asyncio.run(import_map.ai_map(object(), text, UI, {"fuel_type", "power_kw", "doors",
                                                                               "first_owner"}))
    assert status == "used"
    assert attrs == {"fuel_type": "diesel", "power_kw": 110}   # doors (no "5" in the ad) and the made-up owner go
    assert quotes["fuel_type"] == "Motor nafte 2.0"
    assert '"missing"' in seen["prompt"] and "not_a_field" not in seen["prompt"]


def test_ai_mapping_off_or_failing_is_quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    from vendii.modules.ai import llm

    monkeypatch.setattr(llm, "enabled", lambda s: False)
    assert asyncio.run(import_map.ai_map(object(), "x", UI, {"doors"})) == ({}, {}, "off")

    async def broken(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(llm, "enabled", lambda s: True)
    monkeypatch.setattr(llm, "chat_json", broken)
    assert asyncio.run(import_map.ai_map(object(), "x", UI, {"doors"}))[2] == "failed"
    assert asyncio.run(import_map.ai_map(object(), "x", UI, set()))[2] == "not_needed"


CF_BLOCK = """<!DOCTYPE html><html><head><title>Attention Required! | Cloudflare</title></head><body>
<div id="cf-wrapper"><div id="cf-error-details"><h1>Sorry, you have been blocked</h1>
<h2>You are unable to access merrjep.al</h2><p>This website is using a security service to protect itself.</p>
<span>Cloudflare Ray ID: 8f1</span></div></div></body></html>"""
CF_CHALLENGE = """<html><head><title>Just a moment...</title></head><body><script>window._cf_chl_opt={};</script>
<noscript>Enable JavaScript and cookies to continue</noscript></body></html>"""


def test_block_pages_are_recognised_and_ads_are_not() -> None:
    assert importer.looks_blocked(CF_BLOCK)
    assert importer.looks_blocked(CF_CHALLENGE)
    assert not importer.looks_blocked(MJ_CAR)
    # a long ad that happens to mention a captcha is still an ad
    assert not importer.looks_blocked(MJ_CAR.replace("Tavan panoramik", "Are you a robot? No, a panoramic roof."))


def test_server_refusals_read_as_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    def answer(status: int, headers: dict[str, str] | None = None):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status, headers=headers or {}, text="no")
        return handler

    real = httpx.AsyncClient

    async def fetch(status: int, headers: dict[str, str] | None = None) -> str:
        transport = httpx.MockTransport(answer(status, headers))

        def client(*a: Any, **k: Any) -> httpx.AsyncClient:
            k["transport"] = transport
            k.pop("proxy", None)
            return real(*a, **k)

        monkeypatch.setattr(httpx, "AsyncClient", client)

        async def public(host: str, port: int) -> str:
            return "93.184.216.34"

        monkeypatch.setattr(importer, "_resolve_public", public)
        monkeypatch.setattr(importer, "_pinned_transport", lambda: transport)
        try:
            await importer.safe_get("https://www.merrjep.al/njoftim/a/1", max_bytes=1000, accept="text/html")
        except importer.ImportBlocked as e:
            return e.code
        return "ok"

    assert asyncio.run(fetch(403, {"cf-ray": "8f1"})) == "import_site_blocked"
    assert asyncio.run(fetch(503)) == "import_site_blocked"
    assert asyncio.run(fetch(429)) == "import_site_blocked"
    assert asyncio.run(fetch(404)) == "import_unreachable"
