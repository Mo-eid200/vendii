"""Importer extraction, assistant, price insight maths, and Arabic / spoken search parsing."""

from __future__ import annotations

import pytest

from tests.harness import pgsession

pgsession.install_stubs()

from vendii.modules.ai.query_parser import parse  # noqa: E402
from vendii.modules.listing import assistant, importer  # noqa: E402
from vendii.modules.listing.tools import comps_stats, percentile, position_of  # noqa: E402

LOCS = [{"path": "al.tirana.blloku", "names": ["blloku", "bllok", "بلوكو"]}, {"path": "al.durres", "names": ["durres", "دوريس"]}]


@pytest.mark.parametrize(("q", "want"), [
    ("عاوز شقة 3 غرف للإيجار في بلوكو من 400 إلى 700 يورو",
     {"category": "real_estate.residential.apartments", "tx": "rent_long", "location": "al.tirana.blloku",
      "price_min": "400", "price_max": "700", "a.bedrooms": "3..3"}),
    ("عايز عربية بي ام دبليو ديزل اوتوماتيك موديل 2018 وطالع في حدود ٢٠ الف",
     {"category": "vehicles.cars", "price_max": "20000", "a.make": "bmw", "a.fuel_type": "diesel",
      "a.transmission": "automatic", "a.year": "2018.."}),
    ("شقة للبيع في دوريس بين 80 ألف و 120 ألف", {"tx": "sale", "location": "al.durres", "price_min": "80000",
                                                "price_max": "120000"}),
    ("فيلا للبيع أقل من 1.5 مليون", {"category": "real_estate.residential.villas", "price_max": "1500000"}),
    ("apartament 2+1 nga 100 deri 150 mije", {"price_min": "100000", "price_max": "150000", "a.bedrooms": "2..2"}),
    ("flat 100-150k 85 m2", {"price_min": "100000", "price_max": "150000", "a.area_m2": "85.."}),
    ("I want an apartment in blloku between 100k and 150k", {"location": "al.tirana.blloku", "price_min": "100000"}),
    ("اوضتين وصالة للايجار يومي", {"tx": "rent_short", "a.bedrooms": "2..2"}),
])
def test_spoken_and_arabic_queries(q: str, want: dict[str, str]) -> None:
    got = parse(q, locations=LOCS, makes=["bmw", "mercedes_benz"], models={"x5": "bmw"}).as_params()
    assert {k: got.get(k) for k in want} == want
    assert "q" not in got or got["q"] not in {"euro", "يورو"}


PAGE = """<html><head><title>Shitet apartament 2+1 | Example</title>
<meta property="og:title" content="Apartament 2+1 ne Bllok, 95 m2">
<meta property="og:image" content="/img/main.jpg?w=1200">
<meta name="description" content="Apartament i mobiluar, kati 5, me ashensor.">
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
 {"@type":"Organization","name":"Example Realty","logo":"https://ex.al/logo.png"},
 {"@type":"Apartment","name":"Apartament 2+1 ne Bllok","numberOfRooms":3,"floorSize":{"value":95,"unitCode":"MTK"},
  "geo":{"latitude":41.3201,"longitude":19.8178},"address":{"streetAddress":"Rr. Ismail Qemali","addressLocality":"Tirane"},
  "image":["https://ex.al/img/1.jpg","https://ex.al/img/2.jpg"],
  "offers":{"@type":"Offer","price":"145.000","priceCurrency":"EUR"}}]}</script></head>
<body><nav><img src="/logo.svg"></nav><img src="https://ex.al/img/1.jpg?w=300"><img data-src="https://ex.al/img/3.jpg">
<img src="https://ex.al/pixel.gif" width="1"><p>Cmimi 145.000 €. Kati 5. 2 banjo.</p></body></html>"""


def test_extract_reads_json_ld_opengraph_and_text() -> None:
    ex = importer.extract(PAGE, "https://www.ex.al/listing/123")
    assert ex.site == "ex.al"
    assert ex.title == "Apartament 2+1 ne Bllok"
    assert ex.price == 145000 and ex.currency == "EUR"
    assert ex.attributes["area_m2"] == 95 and ex.attributes["bedrooms"] == 2 and ex.attributes["floor"] == 5
    assert ex.attributes["bathrooms"] == 2 and ex.attributes["has_elevator"] is True
    assert ex.attributes["furnishing"] == "fully_furnished"
    assert (ex.lat, ex.lng) == (41.3201, 19.8178)
    assert ex.category_path == "real_estate.residential.apartments" and ex.transaction_type == "sale"
    assert ex.images[0] == "https://www.ex.al/img/main.jpg?w=1200"
    assert "https://ex.al/img/3.jpg" in ex.images
    assert not any("logo" in i or "pixel" in i for i in ex.images)
    assert sum("img/1.jpg" in i for i in ex.images) == 1
    assert {"json-ld", "opengraph", "text"} <= set(ex.found)


def test_extract_vehicle_json_ld() -> None:
    page = """<script type="application/ld+json">{"@type":"Car","name":"BMW X5 xDrive30d","brand":{"name":"BMW"},
      "model":"X5","vehicleModelDate":"2019","mileageFromOdometer":{"value":"98.500","unitCode":"KMT"},
      "fuelType":"Diesel","vehicleTransmission":"Automatic","offers":{"price":38900,"priceCurrency":"EUR"}}</script>"""
    ex = importer.extract(page, "https://cars.example.com/x5")
    assert ex.sector == "vehicles"
    assert ex.attributes["make"] == "BMW" and ex.attributes["year"] == 2019 and ex.attributes["mileage_km"] == 98500
    assert ex.price == 38900


def test_paste_text_mode() -> None:
    ex = importer.mine_text("Shitet Golf 7 1.6 TDI, viti 2016, 185.000 km, nafte, manual, 110 hp. Cmimi 9.800 €")
    assert ex.attributes["year"] == 2016 and ex.attributes["mileage_km"] == 185000
    assert ex.attributes["engine_cc"] == 1600 and ex.attributes["power_kw"] == 81
    assert ex.price == 9800 and ex.sector == "vehicles"


@pytest.mark.parametrize("url", ["ftp://x.com/a", "http://localhost/a", "http://127.0.0.1/a", "http://10.0.0.5/",
                                 "http://169.254.169.254/latest/meta-data", "http://[::1]/", "http://router.local/",
                                 "https://user:pw@x.com/", "http://x.com:8080/"])
def test_importer_refuses_private_or_odd_urls(url: str) -> None:
    with pytest.raises(importer.ImportBlocked):
        importer.check_url(url)


def test_public_ip_check() -> None:
    assert importer.is_public_ip("93.184.216.34")
    assert not importer.is_public_ip("192.168.1.1")
    assert not importer.is_public_ip("::ffff:127.0.0.1")
    assert not importer.is_public_ip("100.64.0.1")


UI = {"groups": [
    {"key": "details", "fields": [
        {"key": "area_m2", "widget": "measure", "label": {"en": "Living area"}, "required": True, "unit": "m2", "min": 1},
        {"key": "bedrooms", "widget": "number", "label": {"en": "Bedrooms"}, "required": True},
        {"key": "furnishing", "widget": "select", "label": {"en": "Furnishing"}, "required": False,
         "options": [{"value": "unfurnished", "label": {"en": "Unfurnished"}},
                     {"value": "fully_furnished", "label": {"en": "Fully furnished", "sq": "I mobiluar plotësisht"}}]},
        {"key": "has_elevator", "widget": "switch", "label": {"en": "Elevator"}, "required": False},
        {"key": "condition", "widget": "select", "label": {"en": "Condition"}, "required": True,
         "options": [{"value": "new", "label": {"en": "New"}}]},
    ]}]}


def test_importer_connects_only_to_the_address_it_checked(monkeypatch) -> None:
    """DNS rebinding: the first answer is public, a later one private. The socket goes to the address checked at
    connect time, so a private answer is refused there and never reached."""
    import asyncio
    import http.server
    import socket
    import threading

    srv = http.server.HTTPServer(("127.0.0.1", 0), type("H", (http.server.BaseHTTPRequestHandler,), {
        "do_GET": lambda self: (self.send_response(200), self.send_header("Content-Type", "text/html"),
                                self.send_header("Content-Length", "2"), self.end_headers(), self.wfile.write(b"ok")),
        "log_message": lambda *a: None}))
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    answers: list[str] = []

    async def fake_getaddrinfo(self, host, p, **kw):  # type: ignore[no-untyped-def]
        assert host == "shop.test"
        ip = "127.0.0.1"
        answers.append(ip)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, p))]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(importer, "check_url", lambda url: ("shop.test", port))
    try:
        # 127.0.0.1 is private: refused at the connect step itself, not just at the pre-check.
        monkeypatch.setattr(importer, "is_public_ip", lambda ip: len(answers) < 2)
        with pytest.raises(importer.ImportBlocked):
            asyncio.run(importer.safe_get(f"http://shop.test:{port}/", max_bytes=100, accept="text/html"))
        # once the address is acceptable the page is read from exactly that address
        answers.clear()
        monkeypatch.setattr(importer, "is_public_ip", lambda ip: True)
        _, ctype, body = asyncio.run(importer.safe_get(f"http://shop.test:{port}/", max_bytes=100, accept="text/html"))
        assert (ctype, body) == ("text/html", b"ok") and answers == ["127.0.0.1", "127.0.0.1"]
    finally:
        srv.shutdown()


def test_fit_to_schema_keeps_valid_values_and_lists_gaps() -> None:
    f = assistant.fit_to_schema({"area_m2": "95", "bedrooms": 2, "furnishing": "I mobiluar plotësisht",
                                 "has_elevator": "po", "rooms": 3, "condition": "like new-ish"},
                                UI, sector="real_estate", locale="en")
    assert f.attributes == {"area_m2": 95.0, "bedrooms": 2, "furnishing": "fully_furnished", "has_elevator": True}
    assert f.unmatched == {"condition": "like new-ish", "rooms": 3}
    assert [m["key"] for m in f.missing_required] == ["condition"]


def test_titles_and_review() -> None:
    attrs = {"area_m2": 95.0, "bedrooms": 2}
    assert assistant.suggest_title(sector="real_estate", locale="sq", category_name="Apartament", tx="sale",
                                   attrs=attrs, place="Blloku", ui_tx=UI) == "Apartament 2+1 në shitje, 95 m² në Blloku"
    assert assistant.suggest_title(sector="real_estate", locale="en", category_name="apartment", tx="rent_long",
                                   attrs=attrs, place=None, ui_tx=UI) == "2-bedroom apartment for rent, 95 m²"
    desc = assistant.suggest_description(sector="real_estate", locale="en", attrs={**attrs, "has_elevator": True}, ui_tx=UI)
    assert "• Living area: 95.0 m²" in desc and "• Elevator" in desc
    fitted = assistant.fit_to_schema(attrs, UI, sector="real_estate", locale="en")
    tips = assistant.review(sector="real_estate", locale="en", title="SUPER APARTAMENT!!!",
                            description="call 069 123 4567", photos=2, fitted=fitted, price_position="high")
    codes = {t["code"] for t in tips}
    assert {"required_field", "few_photos", "all_caps_title", "shouty_title", "contact_in_description",
            "price_above_market"} <= codes
    assert assistant.quality_preview(tips) < 50


def test_price_insight_maths() -> None:
    assert percentile([1, 2, 3, 4], 0.5) == 2.5
    assert position_of(90, 100, 200) == "low" and position_of(150, 100, 200) == "fair" and position_of(250, 100, 200) == "high"
    rows = [{"price": 100_000_00 + i * 1_000_00, "area": 100, "bedrooms": "2"} for i in range(10)]
    rows.append({"price": 1, "area": 100, "bedrooms": "5"})  # other size: ignored
    st = comps_stats(rows, sector="real_estate", attrs={"area_m2": 90, "bedrooms": 2})
    assert st and st["basis"] == "per_m2" and st["count"] == 10 and 100_000 <= st["median"] <= 110_000
    assert comps_stats(rows[:3], sector="real_estate", attrs={"area_m2": 90}) is None
    cars = [{"price": 20_000_00 + i, "make": "bmw", "model": "x5", "year": 2018 + (i % 3)} for i in range(6)]
    cars.append({"price": 5, "make": "bmw", "model": "x5", "year": 2010})
    st = comps_stats(cars, sector="vehicles", attrs={"make": "bmw", "model": "x5", "year": 2019})
    assert st and st["count"] == 6
