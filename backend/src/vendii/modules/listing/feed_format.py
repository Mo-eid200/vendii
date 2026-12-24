"""Reading an agency's or dealership's listing feed (property or vehicles): a VENDII XML or CSV file the agency already exports. Pure functions, no I/O.

XML: any root element; each listing is an element named listing, property, vehicle, car, ad, item or offer. Fields are child
elements (case and namespaces ignored). Attributes come either as <attributes><attr key="rooms">3</attr></attributes>
or as plain children whose name is not a known field (<rooms>3</rooms>). Photos are <images><image>url</image>…
or repeated <image>/<photo> elements. A DOCTYPE or ENTITY declaration rejects the whole file: a feed never needs one
and they are how XML bombs work.

CSV: a header row, comma, semicolon or tab separated, UTF-8 (a BOM is fine) or Windows-1252. Columns: id, category,
transaction, title, description, language, price, currency, period, location, address, lat, lng, images (several
links separated by |), video_url, tour_url, agent_email, and attr.<key> for each attribute.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from vendii.core.money import parse_human_amount

MAX_FIELD = 8000

ITEM_TAGS = {"listing", "property", "ad", "item", "offer", "realty", "vehicle", "car"}
ALIASES = {
    "id": "id", "external_id": "id", "ref": "id", "reference": "id", "code": "id", "listing_id": "id", "property_id": "id",
    "category": "category", "type": "category", "property_type": "category", "vehicle_type": "category",
    "transaction": "transaction", "transaction_type": "transaction", "offer_type": "transaction", "deal": "transaction",
    "title": "title", "name": "title", "headline": "title",
    "description": "description", "body": "description", "text": "description", "details": "description",
    "language": "language", "lang": "language", "locale": "language",
    "price": "price", "amount": "price",
    "currency": "currency",
    "period": "period", "price_period": "period", "rent_period": "period",
    "location": "location", "location_path": "location", "area": "location", "city": "location_hint",
    "district": "location_hint", "neighbourhood": "location_hint", "neighborhood": "location_hint",
    "address": "address", "street": "address",
    "lat": "lat", "latitude": "lat", "lng": "lng", "lon": "lng", "long": "lng", "longitude": "lng",
    "images": "images", "photos": "images", "pictures": "images", "image": "image", "photo": "image", "picture": "image",
    "video_url": "video_url", "video": "video_url", "tour_url": "tour_url", "virtual_tour": "tour_url", "tour": "tour_url",
    "agent_email": "agent_email", "agent": "agent_email",
    "attributes": "attributes", "features": "attributes",
}

# Words agencies use for a property type, mapped to VENDII's real estate categories.
CATEGORY_WORDS: dict[str, str] = {
    "apartment": "apartments", "apartments": "apartments", "flat": "apartments", "flats": "apartments",
    "apartament": "apartments", "apartamente": "apartments", "appartamento": "apartments", "studio": "apartments",
    "penthouse": "apartments", "duplex": "apartments", "شقة": "apartments",
    "house": "houses", "houses": "houses", "shtepi": "houses", "shtëpi": "houses", "casa": "houses", "home": "houses",
    "townhouse": "houses", "منزل": "houses", "بيت": "houses",
    "villa": "villas", "villas": "villas", "vile": "villas", "vilë": "villas", "فيلا": "villas",
    "room": "rooms", "rooms": "rooms", "dhome": "rooms", "dhomë": "rooms", "stanza": "rooms", "غرفة": "rooms",
    "office": "offices", "offices": "offices", "zyre": "offices", "zyrë": "offices", "ufficio": "offices", "مكتب": "offices",
    "shop": "shops", "shops": "shops", "store": "shops", "retail": "shops", "dyqan": "shops", "negozio": "shops", "محل": "shops",
    "warehouse": "warehouses", "warehouses": "warehouses", "magazine": "warehouses", "depo": "warehouses",
    "magazzino": "warehouses", "مخزن": "warehouses",
    "land": "land", "plot": "land", "lot": "land", "toke": "land", "tokë": "land", "truall": "land", "terreno": "land",
    "أرض": "land",
}
# Words dealerships use for a vehicle type.
CATEGORY_WORDS.update({
    "car": "cars", "cars": "cars", "auto": "cars", "automobile": "cars", "makina": "cars", "makine": "cars",
    "makinë": "cars", "automjet": "cars", "automjete": "cars", "sedan": "cars", "suv": "cars", "hatchback": "cars",
    "coupe": "cars", "wagon": "cars", "estate_car": "cars", "سيارة": "cars", "سيارات": "cars",
    "electric_car": "electric_cars", "electric_cars": "electric_cars", "ev": "electric_cars",
    "makine_elektrike": "electric_cars", "makina_elektrike": "electric_cars",
    "motorcycle": "motorcycles", "motorcycles": "motorcycles", "motorbike": "motorcycles", "motor": "motorcycles",
    "moto": "motorcycles", "motocikleta": "motorcycles", "motoçikleta": "motorcycles", "دراجة_نارية": "motorcycles",
    "scooter": "scooters", "scooters": "scooters", "skuter": "scooters",
    "van": "commercial_vehicles", "vans": "commercial_vehicles", "truck": "commercial_vehicles",
    "trucks": "commercial_vehicles", "furgon": "commercial_vehicles", "kamion": "commercial_vehicles",
    "commercial_vehicle": "commercial_vehicles", "commercial_vehicles": "commercial_vehicles", "شاحنة": "commercial_vehicles",
})
CATEGORY_PATHS: dict[str, str] = {
    "apartments": "real_estate.residential.apartments", "houses": "real_estate.residential.houses",
    "villas": "real_estate.residential.villas", "rooms": "real_estate.residential.rooms",
    "offices": "real_estate.commercial.offices", "shops": "real_estate.commercial.shops",
    "warehouses": "real_estate.commercial.warehouses", "land": "real_estate.land",
    "cars": "vehicles.cars", "electric_cars": "vehicles.electric_vehicles.electric_cars",
    "motorcycles": "vehicles.motorcycles", "scooters": "vehicles.scooters",
    "commercial_vehicles": "vehicles.commercial_vehicles",
}
TRANSACTION_WORDS: dict[str, str] = {
    "sale": "sale", "sell": "sale", "for_sale": "sale", "buy": "sale", "shitje": "sale", "shitet": "sale",
    "vendita": "sale", "بيع": "sale", "للبيع": "sale",
    "rent": "rent_long", "rent_long": "rent_long", "for_rent": "rent_long", "lease": "rent_long", "let": "rent_long",
    "long_term": "rent_long", "monthly": "rent_long", "qira": "rent_long", "qera": "rent_long", "jepet_me_qira": "rent_long",
    "affitto": "rent_long", "إيجار": "rent_long", "ايجار": "rent_long", "للإيجار": "rent_long",
    "rent_short": "rent_short", "short_term": "rent_short", "short": "rent_short", "holiday": "rent_short",
    "vacation": "rent_short", "daily": "rent_short", "nightly": "rent_short", "ditore": "rent_short",
    "affitto_breve": "rent_short",
}
PERIOD_WORDS: dict[str, str] = {
    "once": "once", "night": "night", "nightly": "night", "day": "day", "daily": "day", "week": "week", "weekly": "week",
    "month": "month", "monthly": "month", "year": "year", "yearly": "year", "annual": "year", "annually": "year",
}
DEFAULT_PERIOD = {"sale": None, "rent_long": "month", "rent_short": "night"}
LOCALES = {"sq", "en", "it", "ar"}


class FeedError(ValueError):
    """The file itself cannot be read (as opposed to one bad listing in it)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class FeedItem:
    external_id: str
    category: str = ""
    transaction: str = ""
    title: str = ""
    description: str = ""
    language: str = ""
    price: str = ""
    currency: str = ""
    period: str = ""
    location: str = ""
    location_hint: str = ""
    address: str = ""
    lat: str = ""
    lng: str = ""
    images: list[str] = field(default_factory=list)
    video_url: str = ""
    tour_url: str = ""
    agent_email: str = ""
    attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class Parsed:
    items: list[FeedItem] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)   # {"ref": row or id, "code": why}
    total: int = 0   # listings in the file, including skipped and those past the cap
    seen: set[str] = field(default_factory=set, repr=False)


# --- small normalisers ----------------------------------------------------------------------------------------

def _key(name: str) -> str:
    name = name.rsplit("}", 1)[-1].strip().lower()
    return re.sub(r"[\s\-.]+", "_", name)


def _clean(v: str | None, limit: int = MAX_FIELD) -> str:
    return (v or "").replace("\x00", "").strip()[:limit]


def _word(v: str) -> str:
    return re.sub(r"[\s\-/]+", "_", v.strip().lower())


def category_path(raw: str) -> str | None:
    """A VENDII property or vehicle path, or the seller's word for the type."""
    w = raw.strip().lower()
    if w in CATEGORY_PATHS.values():
        return w
    if w.startswith(("real_estate.", "vehicles.")):
        return None
    last = _word(w.rsplit(".", 1)[-1].rsplit("/", 1)[-1])
    slug = CATEGORY_WORDS.get(last) or CATEGORY_WORDS.get(last.rstrip("s"))
    return CATEGORY_PATHS.get(slug) if slug else None


def transaction(raw: str) -> str | None:
    return TRANSACTION_WORDS.get(_word(raw)) if raw.strip() else None


def period(raw: str, tx: str, sector: str | None = None) -> str | None:
    if raw.strip():
        return PERIOD_WORDS.get(_word(raw))
    if sector == "vehicles" and tx == "rent_short":
        return "day"   # cars are hired by the day, homes let by the night
    return DEFAULT_PERIOD.get(tx)


def price_major(raw: str) -> Decimal | None:
    s = raw.strip()
    if not s:
        return None
    s = re.sub(r"(?i)\b(eur|euro|all|lek[ëe]?|usd|gbp)\b|[€$£]", "", s).strip()
    if re.fullmatch(r"\d+(\.\d{1,2})?", s):
        try:
            return Decimal(s)
        except InvalidOperation:
            return None
    return parse_human_amount(s)


def coordinate(raw: str, bound: float) -> float | None:
    try:
        v = float(raw.strip().replace(",", "."))
    except ValueError:
        return None
    return v if -bound <= v <= bound and v != 0 else None


def locale(raw: str) -> str:
    w = raw.strip().lower()[:2]
    return w if w in LOCALES else "sq"


def images(raw: list[str], limit: int = 30) -> list[str]:
    out: list[str] = []
    for u in raw:
        u = u.strip()
        if u.startswith(("http://", "https://")) and len(u) <= 1000 and u not in out:
            out.append(u)
    return out[:limit]


def content_hash(item: FeedItem) -> str:
    """Changes when anything but the photos changes, so an untouched listing is not rewritten every run."""
    d = {k: v for k, v in item.__dict__.items() if k != "images"}
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]


def images_hash(item: FeedItem) -> str:
    return hashlib.sha256("\n".join(item.images).encode()).hexdigest()[:32]


# --- XML ------------------------------------------------------------------------------------------------------

def _text(el: ET.Element) -> str:
    return _clean("".join(el.itertext()))


def _xml_item(el: ET.Element) -> FeedItem:
    item = FeedItem(external_id=_clean(el.get("id") or el.get("ref"), 100))
    pics: list[str] = []
    for child in el:
        k = _key(child.tag)
        field_name = ALIASES.get(k)
        if field_name == "images":
            pics += [_text(c) or _clean(c.get("url") or c.get("src")) for c in child] or [_text(child)]
        elif field_name == "image":
            pics.append(_text(child) or _clean(child.get("url") or child.get("src")))
        elif field_name == "attributes":
            for a in child:
                ak = _key(a.get("key") or a.get("name") or a.tag)
                if ak and ak not in {"attr", "attribute", "feature"}:
                    item.attributes[ak[:60]] = _text(a)[:500]
        elif field_name == "price":
            item.price = _text(child)
            item.currency = item.currency or _clean(child.get("currency"), 3)
            item.period = item.period or _clean(child.get("period"), 20)
        elif field_name == "id":
            item.external_id = item.external_id or _text(child)[:100]
        elif field_name:
            if not getattr(item, field_name):
                setattr(item, field_name, _text(child))
        elif len(child) == 0 and k:
            item.attributes[k[:60]] = _text(child)[:500]
    item.images = images(pics)
    return item


def parse_xml(body: bytes, *, max_items: int) -> Parsed:
    low = body.lower()
    if b"<!doctype" in low or b"<!entity" in low:
        raise FeedError("feed_bad_xml", "the file declares a DOCTYPE or ENTITY, which feeds never need")
    try:
        # Safe without defusedxml: entities can only be declared inside a DOCTYPE, refused above, and ElementTree
        # never fetches external resources.
        root = ET.fromstring(body)  # noqa: S314
    except ET.ParseError as exc:
        raise FeedError("feed_bad_xml", f"the XML could not be read ({exc})") from exc
    nodes = [root] if _key(root.tag) in ITEM_TAGS else [e for e in root.iter() if _key(e.tag) in ITEM_TAGS and e is not root]
    # Nested matches (an <item> inside a <listing>) are not separate listings.
    inner = {id(d) for n in nodes for d in n.iter() if d is not n}
    nodes = [n for n in nodes if id(n) not in inner]
    if not nodes:
        raise FeedError("feed_empty", "no listings found in the file")
    out = Parsed(total=len(nodes))
    for i, n in enumerate(nodes[:max_items], start=1):
        _keep(out, _xml_item(n), ref=f"#{i}")
    return out


# --- CSV ------------------------------------------------------------------------------------------------------

def _decode(body: bytes) -> str:
    if body.startswith(b"\xef\xbb\xbf"):
        body = body[3:]
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("cp1252", errors="replace")


def parse_csv(body: bytes, *, max_items: int) -> Parsed:
    text = _decode(body)
    sample = text[:20_000]
    try:
        dialect: Any = csv.Sniffer().sniff(sample.split("\n", 1)[0] + "\n", delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        header = [_key(h) for h in next(reader)]
    except StopIteration as exc:
        raise FeedError("feed_empty", "the file is empty") from exc
    if "id" not in {ALIASES.get(h) for h in header}:
        raise FeedError("feed_no_id", "the first row must name the columns, including an id column")
    out = Parsed()
    for n, row in enumerate(reader, start=2):
        if not any(c.strip() for c in row):
            continue
        out.total += 1
        if len(out.items) + len(out.skipped) >= max_items:
            continue
        item = FeedItem(external_id="")
        for h, v in zip(header, row, strict=False):
            if h.startswith("attr_") or h.startswith("attr."):
                ak = h[5:]
                if ak and v.strip():
                    item.attributes[ak[:60]] = _clean(v, 500)
                continue
            field_name = ALIASES.get(h)
            if field_name in {"images", "image"}:
                item.images += re.split(r"[|\n]+", v)
            elif field_name == "id":
                item.external_id = _clean(v, 100)
            elif field_name and field_name != "attributes" and not getattr(item, field_name):
                setattr(item, field_name, _clean(v))
        item.images = images(item.images)
        _keep(out, item, ref=f"row {n}")
    if not out.total:
        raise FeedError("feed_empty", "no listings found in the file")
    return out


def _keep(out: Parsed, item: FeedItem, *, ref: str) -> None:
    if not item.external_id:
        out.skipped.append({"ref": ref, "code": "no_id"})
    elif item.external_id in out.seen:
        out.skipped.append({"ref": item.external_id, "code": "duplicate_id"})
    else:
        out.seen.add(item.external_id)
        out.items.append(item)


def parse(body: bytes, *, content_type: str = "", fmt: str = "auto", max_items: int = 2000) -> Parsed:
    if fmt == "auto":
        start = body.lstrip(b"\xef\xbb\xbf \t\r\n")[:1]
        fmt = "xml" if "xml" in content_type or start == b"<" else "csv"
    return parse_xml(body, max_items=max_items) if fmt == "xml" else parse_csv(body, max_items=max_items)
