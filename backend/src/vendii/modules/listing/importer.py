"""Bring your own listing from another site (or pasted text) instead of retyping it.

Policy (see docs/ARCHITECTURE.md → "Listing import"):
  * The seller must confirm the ad is theirs (attestation is stored on the listing).
  * We fetch exactly one public page, like a link preview — no crawling, no logins, no paging.
  * Photos are copied by our worker and go through the same pipeline as uploads
    (EXIF strip, hashing, duplicate/reused-photo detection), so stolen photos are still caught.

Security: the fetcher is SSRF-hardened — http(s) only, default ports only, every hop's DNS answer must
be a public address, redirects are followed by hand (max 3, each re-checked), body capped, short
timeouts. The address that passed the check is the one the socket connects to (no second DNS lookup,
so a rebinding DNS answer can't swap in a private address); TLS still checks the site's own name.
`IMPORT_PROXY_URL` (a proxy that refuses private ranges) can add a second wall.

`extract()` and `mine_text()` are pure and unit-tested.
"""

from __future__ import annotations

import asyncio
import contextlib
import html as htmllib
import ipaddress
import json
import re
import socket
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

from vendii.core.errors import ValidationFailed
from vendii.modules.ai.query_parser import fold, normalize_spoken, parse

MAX_PAGE_BYTES = 3 * 1024 * 1024
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_REDIRECTS = 3
USER_AGENT = "VENDII-Importer/1.0 (+https://vendii.al/import; one page on the owner's request)"
_SKIP_IMG = re.compile(r"(logo|icon|sprite|avatar|placeholder|blank|pixel|banner|badge|flag|\.svg($|\?)|1x1)", re.I)


class ImportBlocked(ValidationFailed):
    pass


# --- safe fetching ------------------------------------------------------------------------------------------

def check_url(url: str) -> tuple[str, int]:
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ImportBlocked("only http(s) links can be imported", code="import_bad_url")
    if parts.username or parts.password:
        raise ImportBlocked("links with credentials are not allowed", code="import_bad_url")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if port not in {80, 443}:
        raise ImportBlocked("unusual port", code="import_bad_url")
    host = parts.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
        raise ImportBlocked("private address", code="import_private_address")
    try:  # literal IPs must be public too
        if not ipaddress.ip_address(host).is_global:
            raise ImportBlocked("private address", code="import_private_address")
    except ValueError:
        pass
    return host, port


def is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


async def _resolve_public(host: str, port: int) -> str:
    """Resolve once and return the address to connect to; every answer must be public."""
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips = [str(i[4][0]) for i in infos]
    if not ips or not all(is_public_ip(ip) for ip in ips):
        raise ImportBlocked("that address is not reachable from the public internet", code="import_private_address")
    return ips[0]


def _pinned_transport() -> Any:
    """An httpx transport whose sockets only ever open to an address that was checked just before. httpcore
    still sends the site's name for TLS (SNI and certificate check), so only the TCP target changes."""
    import httpcore
    import httpx

    class PublicOnly(httpcore.AsyncNetworkBackend):
        def __init__(self) -> None:
            self._inner = httpcore.AnyIOBackend()

        async def connect_tcp(self, host: str, port: int, timeout: float | None = None,  # noqa: ASYNC109
                              local_address: str | None = None, socket_options: Any = None) -> Any:
            ip = await _resolve_public(host, port)
            return await self._inner.connect_tcp(ip, port, timeout=timeout, local_address=local_address,
                                                 socket_options=socket_options)

        async def connect_unix_socket(self, path: str, timeout: float | None = None,  # noqa: ASYNC109
                                      socket_options: Any = None) -> Any:
            raise ImportBlocked("private address", code="import_private_address")

        async def sleep(self, seconds: float) -> None:
            await self._inner.sleep(seconds)

    transport = httpx.AsyncHTTPTransport(trust_env=False)
    # httpx has no public hook for the network backend, so the pool is swapped for one that uses ours.
    transport._pool = httpcore.AsyncConnectionPool(
        ssl_context=httpx.create_ssl_context(trust_env=False), max_connections=4, network_backend=PublicOnly())
    return transport


async def safe_get(url: str, *, max_bytes: int, accept: str, proxy: str | None = None,
                   timeout_s: float = 8.0) -> tuple[str, str, bytes]:
    """Returns (final_url, content_type, body)."""
    import httpx

    current = url
    async with httpx.AsyncClient(follow_redirects=False, timeout=httpx.Timeout(timeout_s, connect=4.0),
                                 headers={"User-Agent": USER_AGENT, "Accept": accept,
                                          "Accept-Language": "sq,en;q=0.8,it;q=0.6"},
                                 proxy=proxy or None, trust_env=False,
                                 transport=None if proxy else _pinned_transport()) as client:
        for _ in range(MAX_REDIRECTS + 1):
            host, port = check_url(current)
            await _resolve_public(host, port)
            async with client.stream("GET", current) as resp:
                if resp.status_code in {301, 302, 303, 307, 308}:
                    loc = resp.headers.get("location")
                    if not loc:
                        break
                    current = urljoin(current, loc)
                    continue
                if resp.status_code != 200:
                    raise ImportBlocked(f"the page answered {resp.status_code}", code="import_unreachable")
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                declared = int(resp.headers.get("content-length") or 0)
                if declared > max_bytes:
                    raise ImportBlocked("the page is too large", code="import_too_large")
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        raise ImportBlocked("the page is too large", code="import_too_large")
                return current, ctype, bytes(body)
        raise ImportBlocked("too many redirects", code="import_redirects")


# --- extraction ----------------------------------------------------------------------------------------------

@dataclass
class Extracted:
    source_url: str | None = None
    site: str | None = None
    title: str | None = None
    description: str | None = None
    price: float | None = None
    currency: str | None = None
    images: list[str] = field(default_factory=list)
    attributes: dict[str, Any] = field(default_factory=dict)
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    category_path: str | None = None
    sector: str | None = None
    transaction_type: str | None = None
    found: list[str] = field(default_factory=list)   # which sources contributed: json-ld, opengraph, text

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.ld: list[str] = []
        self.imgs: list[str] = []
        self.title = ""
        self.text: list[str] = []
        self._in: str | None = None
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key and a.get("content") and key not in self.meta:
                self.meta[key] = a["content"]
        elif tag == "script" and "ld+json" in a.get("type", ""):
            self._in = "ld"
            self.ld.append("")
        elif tag in {"script", "style", "noscript", "svg", "nav", "footer", "header"}:
            self._skip += 1
        elif tag == "title":
            self._in = "title"
        elif tag == "img":
            src = a.get("data-src") or a.get("data-lazy") or a.get("data-original") or a.get("src") or ""
            if not src and a.get("srcset"):
                src = a["srcset"].split(",")[-1].strip().split(" ")[0]
            w = a.get("width", "")
            if src and not src.startswith("data:") and not (w.isdigit() and int(w) < 200):
                self.imgs.append(src)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "title"} and self._in:
            self._in = None
        elif tag in {"script", "style", "noscript", "svg", "nav", "footer", "header"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._in == "ld":
            self.ld[-1] += data
        elif self._in == "title":
            self.title += data
        elif not self._skip and data.strip():
            self.text.append(data.strip())


def _ld_items(raw: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(raw.strip())
    except ValueError:
        return []
    out: list[dict[str, Any]] = []
    stack = data if isinstance(data, list) else [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if "@graph" in node:
                stack.extend(node["@graph"] if isinstance(node["@graph"], list) else [node["@graph"]])
            out.append(node)
            for k in ("mainEntity", "itemOffered", "offers"):
                if isinstance(node.get(k), dict):
                    stack.append(node[k])
        elif isinstance(node, list):
            stack.extend(node)
    return out


def _types(node: dict[str, Any]) -> set[str]:
    t = node.get("@type", [])
    return {x.lower() for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)}


def _num(v: Any) -> float | None:
    if isinstance(v, dict):
        v = v.get("value") or v.get("price")
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"\d[\d\s.,']*", v)
        if m:
            raw = re.sub(r"[\s']", "", m.group(0)).rstrip(".,")
            if re.fullmatch(r"\d{1,3}([.,]\d{3})+", raw):
                raw = re.sub(r"[.,]", "", raw)
            else:
                raw = raw.replace(",", ".")
            try:
                return float(raw)
            except ValueError:
                return None
    return None


def _name(v: Any) -> str | None:
    if isinstance(v, dict):
        v = v.get("name")
    return str(v).strip() if v else None


VEHICLE_LD = {"brand": "make", "manufacturer": "make", "model": "model", "vehiclemodeldate": "year",
              "productiondate": "year", "modeldate": "year", "fueltype": "fuel_type",
              "vehicletransmission": "transmission", "color": "color", "bodytype": "body_type",
              "numberofdoors": "doors", "vehicleseatingcapacity": "seats"}


def _from_ld(nodes: list[dict[str, Any]], ex: Extracted, base: str) -> None:
    for n in nodes:
        types = _types(n)
        low = {k.lower(): v for k, v in n.items()}
        if types & {"offer", "aggregateoffer"} or "price" in low or "lowprice" in low:
            ex.price = ex.price or _num(low.get("price") or low.get("lowprice"))
            ex.currency = ex.currency or low.get("pricecurrency")
            if (spec := low.get("pricespecification")) and isinstance(spec, dict):
                ex.price = ex.price or _num(spec.get("price"))
                ex.currency = ex.currency or spec.get("priceCurrency")
        if types & {"product", "car", "vehicle", "motorizedbicycle", "residence", "apartment", "house",
                    "singlefamilyresidence", "accommodation", "realestatelisting", "offer", "place"} or "name" in low:
            if not ex.title and types - {"organization", "website", "webpage", "breadcrumblist", "person"}:
                ex.title = _name(low.get("name"))
            ex.description = ex.description or (low.get("description") if isinstance(low.get("description"), str) else None)
            img = low.get("image")
            for i in (img if isinstance(img, list) else [img] if img else []):
                url = i.get("url") if isinstance(i, dict) else i
                if isinstance(url, str):
                    ex.images.append(urljoin(base, url))
        if types & {"car", "vehicle", "motorizedbicycle"} or "vehicleengine" in low or "mileagefromodometer" in low:
            ex.sector = "vehicles"
            for k, attr in VEHICLE_LD.items():
                if low.get(k) and attr not in ex.attributes:
                    val: str | int | None = _name(low[k])
                    if attr == "year":
                        m = re.search(r"(19|20)\d\d", str(val))
                        val = int(m.group(0)) if m else None
                    if val is not None:
                        ex.attributes[attr] = val
            if (km := _num(low.get("mileagefromodometer"))) is not None:
                ex.attributes["mileage_km"] = int(km)
        if types & {"residence", "apartment", "house", "singlefamilyresidence", "accommodation"}:
            ex.sector = "real_estate"
        for src, attr in (("numberofrooms", "rooms"), ("numberofbedrooms", "bedrooms"),
                          ("numberofbathroomstotal", "bathrooms"), ("floorlevel", "floor")):
            if (v := _num(low.get(src))) is not None and attr not in ex.attributes:
                ex.attributes[attr] = int(v)
        if (v := _num(low.get("floorsize"))) is not None:
            ex.attributes.setdefault("area_m2", v)
        geo = low.get("geo")
        if isinstance(geo, dict) and ex.lat is None:
            ex.lat, ex.lng = _num(geo.get("latitude")), _num(geo.get("longitude"))
        addr = low.get("address")
        if addr and not ex.address:
            ex.address = ", ".join(str(addr[k]) for k in ("streetAddress", "addressLocality", "addressRegion")
                                   if isinstance(addr, dict) and addr.get(k)) if isinstance(addr, dict) else str(addr)


# Albanian / English / Italian / Arabic patterns sellers write in free text
TEXT_RULES: list[tuple[str, str, Any]] = [
    ("area_m2", r"(\d{2,4}(?:[.,]\d+)?)\s*(?:m2|m²|m\s?q|sqm|metra\s+katror\w*|م2|متر)", float),
    ("bedrooms", r"\b(\d)\s*\+\s*1\b", int),
    ("bedrooms", r"\b(\d{1,2})\s*(?:bedrooms?|dhoma\s+gjumi|camere\s+da\s+letto|bedrooms)\b", int),
    ("bathrooms", r"\b(\d)\s*(?:bathrooms?|banj\w*|tualet\w*|bagn\w*|bedrooms_bath)\b", int),
    ("floor", r"\b(?:kati|floor|piano)\s*(-?\d{1,2})\b|\b(-?\d{1,2})\s*(?:st|nd|rd|th)?\s*floor\b", int),
    ("year", r"\b(?:viti|year|anno|model|modeli)\s*:?\s*((?:19|20)\d\d)\b", int),
    ("mileage_km", r"\b(\d{1,3}(?:[.,\s]\d{3})+|\d{2,7})\s*(?:km|kilometra)\b", "km"),
    ("engine_cc", r"\b(\d[.,]\d)\s*(?:l|tdi|tsi|cdi|d|hdi|crdi|i)\b", "cc"),
    ("power_kw", r"\b(\d{2,4})\s*(?:hp|cv|ps|kf|kuaj)\b", "hp"),
    ("power_kw", r"\b(\d{2,4})\s*kw\b", int),
]
FURNISHED = r"\b(i\s+mobiluar|e\s+mobiluar|mobiluar|furnished|arredato|مفروش\w*)\b"
ELEVATOR = r"\b(ashensor|elevator|lift|ascensore|اسانسير|مصعد)\b"
PARKING = r"\b(parking|garazh\w*|posto\s+auto|garage|جراج|موقف)\b"


def mine_text(text: str, ex: Extracted | None = None) -> Extracted:
    """Pull category, transaction, price and attributes out of free text (pasted ad or page body)."""
    ex = ex or Extracted()
    folded = fold(text)
    for attr, rx, kind in TEXT_RULES:
        if attr in ex.attributes:
            continue
        m = re.search(rx, folded)
        if not m:
            continue
        raw = next(g for g in m.groups() if g)
        if kind == "km":
            ex.attributes[attr] = int(re.sub(r"[.,\s]", "", raw))
        elif kind == "hp":
            ex.attributes[attr] = round(int(raw) * 0.7355)
        elif kind == "cc":
            ex.attributes[attr] = int(float(raw.replace(",", ".")) * 1000)
        else:
            ex.attributes[attr] = kind(raw.replace(",", "."))
    if "furnishing" not in ex.attributes and re.search(FURNISHED, folded):
        ex.attributes["furnishing"] = "fully_furnished"
    for attr, rx in (("has_elevator", ELEVATOR), ("has_parking", PARKING)):
        if attr not in ex.attributes and re.search(rx, folded):
            ex.attributes[attr] = True
    p = parse(text)
    ex.category_path = ex.category_path or p.category_path
    ex.sector = ex.sector or p.sector
    car_signals = sum(k in ex.attributes for k in ("mileage_km", "engine_cc", "power_kw")) + \
        sum(k in p.attrs for k in ("fuel_type", "transmission", "make"))
    if ex.sector is None and car_signals >= 2:
        ex.sector = "vehicles"
    if ex.sector == "vehicles" and (ex.category_path is None or not ex.category_path.startswith("vehicles")):
        ex.category_path = "vehicles.cars"
    ex.transaction_type = ex.transaction_type or p.transaction_type
    for k in ("make", "model", "fuel_type", "transmission"):
        if k in p.attrs and k not in ex.attributes:
            ex.attributes[k] = p.attrs[k]
    if ex.price is None:
        m = re.search(r"(?:€|eur|euro|cmimi|price|prezzo|السعر)\s*:?\s*(\d[\d\s.,']*\s*(?:k|mije)?)|"
                      r"(\d[\d\s.,']*)\s*(?:€|eur\b|euro\b|leke\b|lek\b|all\b|يورو)", folded)
        if m:
            ex.price = _num(m.group(1) or m.group(2))
            if m.group(0).strip().endswith(("leke", "lek", "all")):
                ex.currency = ex.currency or "ALL"
            elif ex.currency is None:
                ex.currency = "EUR"
            if m.group(1) and m.group(1).strip().endswith(("k", "mije")) and ex.price and ex.price < 10_000:
                ex.price *= 1000
    if not ex.title:
        first = next((ln.strip() for ln in text.splitlines() if len(ln.strip()) > 8), None)
        ex.title = first[:120] if first else None
    if not ex.description and len(text) > 40:
        ex.description = text.strip()[:5000]
    if "text" not in ex.found:
        ex.found.append("text")
    return ex


def extract(page: str, url: str) -> Extracted:
    c = _Collector()
    with contextlib.suppress(Exception):  # broken HTML still gives partial data
        c.feed(page)
    ex = Extracted(source_url=url, site=(urlsplit(url).hostname or "").removeprefix("www."))
    nodes = [n for raw in c.ld for n in _ld_items(raw)]
    if nodes:
        _from_ld(nodes, ex, url)
        if ex.title or ex.price:
            ex.found.append("json-ld")
    m = c.meta
    if m.get("og:title") or m.get("og:image"):
        ex.found.append("opengraph")
    ex.title = ex.title or m.get("og:title") or m.get("twitter:title") or (c.title.strip() or None)
    ex.description = ex.description or m.get("og:description") or m.get("description")
    ex.price = ex.price or _num(m.get("product:price:amount") or m.get("og:price:amount") or m.get("price"))
    ex.currency = ex.currency or m.get("product:price:currency") or m.get("og:price:currency") or m.get("pricecurrency")
    for k in ("og:image", "og:image:url", "og:image:secure_url", "twitter:image"):
        if m.get(k):
            ex.images.insert(0, urljoin(url, m[k]))
    if ex.lat is None and m.get("place:location:latitude"):
        ex.lat, ex.lng = _num(m["place:location:latitude"]), _num(m.get("place:location:longitude"))
    ex.images += [urljoin(url, i) for i in c.imgs]
    body = " \n".join(c.text)[:20_000]
    mine_text("\n".join(filter(None, [ex.title, c.title.strip(), ex.description, body])), ex)
    if ex.description:
        ex.description = htmllib.unescape(re.sub(r"<[^>]+>", " ", ex.description)).strip()
    ex.images = clean_images(ex.images)
    if ex.currency:
        ex.currency = ex.currency.upper()[:3]
        ex.currency = {"LEK": "ALL"}.get(ex.currency, ex.currency)
    return ex


def clean_images(urls: list[str], limit: int = 30) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for u in urls:
        if not u.startswith(("http://", "https://")) or _SKIP_IMG.search(u):
            continue
        key = re.sub(r"([?&](w|h|width|height|size|resize|quality|q)=\d+)|(_\d{2,4}x\d{2,4})", "", u)
        if key in seen:
            continue
        seen.add(key)
        out.append(u)
    return out[:limit]


def spoken(text: str) -> str:
    """Normalised form of a voice transcript (handy to show the user what we understood)."""
    return normalize_spoken(fold(text))
