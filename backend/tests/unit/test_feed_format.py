from __future__ import annotations

from decimal import Decimal

import pytest

from vendii.modules.listing import feed_format as ff

XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="https://vendii.al/feed/1">
  <listing id="A-1">
    <category>Apartment</category>
    <transaction>for sale</transaction>
    <title>Apartament 2+1 te Blloku</title>
    <description>Ndricim i mire</description>
    <language>sq</language>
    <price currency="EUR">185.000</price>
    <location>al.tirana.tirana.blloku</location>
    <lat>41.3189</lat><lng>19.8172</lng>
    <images><image>https://cdn.example.com/1.jpg</image><image>https://cdn.example.com/2.jpg</image>
      <image>ftp://nope/3.jpg</image></images>
    <attributes><attr key="rooms">3</attr><attr key="area_m2">96</attr></attributes>
    <floor>4</floor>
    <agent_email>ana@agency.al</agent_email>
  </listing>
  <listing>
    <id>A-2</id><category>villa</category><transaction>rent</transaction><title>Vile me pishine</title>
    <price period="month">2500</price>
    <photo>https://cdn.example.com/v.jpg</photo>
  </listing>
  <listing><title>No id here</title></listing>
  <listing id="A-1"><title>Same id again</title></listing>
</feed>"""


def test_xml_reads_fields_attributes_and_photos() -> None:
    p = ff.parse(XML, content_type="application/xml")
    assert p.total == 4
    assert [i.external_id for i in p.items] == ["A-1", "A-2"]
    a = p.items[0]
    assert a.title == "Apartament 2+1 te Blloku" and a.currency == "EUR"
    assert a.images == ["https://cdn.example.com/1.jpg", "https://cdn.example.com/2.jpg"]
    assert a.attributes == {"rooms": "3", "area_m2": "96", "floor": "4"}
    assert a.agent_email == "ana@agency.al"
    b = p.items[1]
    assert b.period == "month" and b.images == ["https://cdn.example.com/v.jpg"]
    assert {s["code"] for s in p.skipped} == {"no_id", "duplicate_id"}


def test_xml_rejects_entities_and_garbage() -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><feed><listing id="1">&a;</listing></feed>'
    with pytest.raises(ff.FeedError) as e:
        ff.parse(bomb)
    assert e.value.code == "feed_bad_xml"
    with pytest.raises(ff.FeedError):
        ff.parse(b"<feed><listing>")
    with pytest.raises(ff.FeedError) as e:
        ff.parse(b"<feed><nothing/></feed>")
    assert e.value.code == "feed_empty"


def test_csv_semicolon_bom_and_attr_columns() -> None:
    body = ("\ufeffID;Category;Transaction;Title;Price;Currency;Images;attr.rooms;attr.area_m2\n"
            "B-7;house;sale;Shtepi ne Durres;95000;EUR;https://x.example/a.jpg|https://x.example/b.jpg;4;140\n"
            ";;;;;;;;\n"
            "B-8;office;rent_long;Zyre ne qender;1200;EUR;;;\n").encode()
    p = ff.parse(body, content_type="text/csv")
    assert p.total == 2
    assert [i.external_id for i in p.items] == ["B-7", "B-8"]
    assert p.items[0].images == ["https://x.example/a.jpg", "https://x.example/b.jpg"]
    assert p.items[0].attributes == {"rooms": "4", "area_m2": "140"}


def test_csv_needs_an_id_column_and_caps_items() -> None:
    with pytest.raises(ff.FeedError) as e:
        ff.parse(b"title,price\nx,1\n")
    assert e.value.code == "feed_no_id"
    rows = "id,title\n" + "".join(f"{n},Listing {n}\n" for n in range(10))
    p = ff.parse(rows.encode(), max_items=3)
    assert p.total == 10 and len(p.items) == 3


def test_normalisers() -> None:
    assert ff.category_path("Apartment") == "real_estate.residential.apartments"
    assert ff.category_path("real_estate.land") == "real_estate.land"
    assert ff.category_path("Residential/Villas") == "real_estate.residential.villas"
    assert ff.category_path("real_estate.made_up") is None
    assert ff.category_path("boat") is None
    assert ff.transaction("For Sale") == "sale"
    assert ff.transaction("short-term") == "rent_short"
    assert ff.transaction("auction") is None
    assert ff.period("", "rent_long") == "month"
    assert ff.period("weekly", "rent_short") == "week"
    assert ff.period("", "sale") is None
    assert ff.price_major("185.000") == Decimal("185000")
    assert ff.price_major("1200.50 EUR") == Decimal("1200.50")
    assert ff.price_major("€ 95,000") == Decimal("95000")
    assert ff.price_major("") is None
    assert ff.coordinate("41,3", 90) == 41.3
    assert ff.coordinate("0", 90) is None
    assert ff.coordinate("200", 180) is None
    assert ff.locale("EN-gb") == "en" and ff.locale("de") == "sq"


def test_hashes_track_content_and_photos_separately() -> None:
    a = ff.FeedItem(external_id="1", title="Apartment one", images=["https://x/1.jpg"])
    b = ff.FeedItem(external_id="1", title="Apartment one", images=["https://x/2.jpg"])
    assert ff.content_hash(a) == ff.content_hash(b)
    assert ff.images_hash(a) != ff.images_hash(b)
    b.title = "Apartment two"
    assert ff.content_hash(a) != ff.content_hash(b)


def test_dealership_feeds_map_vehicle_types() -> None:
    assert ff.category_path("Car") == "vehicles.cars"
    assert ff.category_path("SUV") == "vehicles.cars"
    assert ff.category_path("Vehicles/Motorcycles") == "vehicles.motorcycles"
    assert ff.category_path("furgon") == "vehicles.commercial_vehicles"
    assert ff.category_path("electric car") == "vehicles.electric_vehicles.electric_cars"
    assert ff.category_path("vehicles.cars") == "vehicles.cars"
    assert ff.category_path("vehicles.made_up") is None
    # cars are hired by the day; homes stay by the night
    assert ff.period("", "rent_short", "vehicles") == "day"
    assert ff.period("", "rent_short", "real_estate") == "night"
    xml = b"<feed><vehicle id='v1'><type>car</type><title>Golf 7 2018</title><make>Volkswagen</make></vehicle></feed>"
    parsed = ff.parse(xml)
    assert parsed.items[0].category == "car" and parsed.items[0].attributes["make"] == "Volkswagen"
