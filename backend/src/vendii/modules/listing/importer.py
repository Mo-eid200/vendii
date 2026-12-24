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
USER_AGENT = "VENDII-Importer/1.1 (+https://vendii.net/import; one page on the owner's request)"
_SKIP_IMG = re.compile(r"(logo|icon|sprite|avatar|placeholder|blank|pixel|banner|badge|flag|\.svg($|\?)|1x1)", re.I)


class ImportBlocked(ValidationFailed):
    pass


BLOCKED_STATUSES = {401, 403, 429, 503}
_BLOCK_MARKS = re.compile(r"cf-error-details|_cf_chl_opt|challenge-platform|cf-browser-verification|ddos-guard|"
                          r"captcha-delivery\.com|px-captcha|perimeterx|datadome|sucuri_cloudproxy|incapsula", re.I)
_BLOCK_TITLE = re.compile(r"<title>[^<]*(attention required|just a moment|access denied|you have been blocked|"
                          r"are you a robot|verify you are human|security check|ddos|captcha|robot check)[^<]*</title>", re.I)


def looks_blocked(page: str) -> bool:
    """A bot-protection page (Cloudflare block or challenge, DataDome, PerimeterX…) instead of the ad:
    its own markup or title, on a page with little text. An ad that mentions a captcha is still an ad."""
    head = page[:30_000]
    return bool(_BLOCK_MARKS.search(head) or _BLOCK_TITLE.search(head)) and _short_text(page)


def _short_text(page: str) -> bool:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>|<[^>]+>", " ", page)
    return len(re.sub(r"\s+", " ", text)) < 4_000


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
                if resp.status_code in BLOCKED_STATUSES or (resp.status_code == 403 and resp.headers.get("cf-ray")):
                    # bot protection (Cloudflare and the like) refuses servers; the seller's own browser gets in
                    raise ImportBlocked(f"the site refused our server ({resp.status_code})", code="import_site_blocked")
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
    period: str | None = None                        # "month" / "day" / "week" / "year" next to a rent price
    specs: list[dict[str, str]] = field(default_factory=list)   # the page's own "label: value" pairs, in order
    breadcrumbs: list[str] = field(default_factory=list)        # category trail shown above the ad
    origin: dict[str, str] = field(default_factory=dict)        # attribute -> "page" (structured) or "text" (prose)
    adapter: str | None = None                       # site reader that handled the page, if any
    contacts_removed: bool = False                   # phone numbers / emails taken out of the description
    found: list[str] = field(default_factory=list)   # which sources contributed: json-ld, opengraph, text

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_BLOCK = {"div", "p", "section", "article", "main", "aside", "li", "ul", "ol", "dl", "dt", "dd", "table", "tbody",
          "thead", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "form", "figure"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_SKIPPED = {"script", "style", "noscript", "svg", "nav", "footer", "header", "template", "select", "button"}
_IMG_URL = re.compile(r"""https?://[^\s"'<>()]+?\.(?:jpe?g|png|webp|avif)(?:\?[^\s"'<>()]*)?""", re.I)


@dataclass
class Seg:
    """One piece of visible text, with just enough context to read a page's layout."""
    text: str
    tag: str              # innermost element
    blk: int              # nearest block element (text in one block belongs together)
    heading: int = 0      # 1..6 inside a heading
    href: str | None = None
    label_cell: bool = False   # inside <dt>/<th>: the label half of a pair


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.ld: list[str] = []
        self.imgs: list[str] = []
        self.gallery: list[str] = []      # image addresses found in attributes (links, data-*), page order
        self.title = ""
        self.text: list[str] = []
        self.segs: list[Seg] = []
        self._in: str | None = None
        self._skip = 0
        self._stack: list[tuple[str, int]] = []   # (tag, block id)
        self._blocks = 0
        self._href: list[str | None] = []
        self._heading: list[int] = []
        self._content = 0                  # inside <main>/<article>: a <header> there is the ad's own header
        self._cell: list[bool] = []

    def _block(self) -> int:
        return self._stack[-1][1] if self._stack else 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key and a.get("content") and key not in self.meta:
                self.meta[key] = a["content"]
            return
        if tag == "script" and "ld+json" in a.get("type", ""):
            self._in = "ld"
            self.ld.append("")
            return
        if tag == "header" and self._content:
            pass  # an <article><header> holds the title: keep reading
        elif tag in _SKIPPED:
            self._skip += 1
            return
        if tag == "title":
            self._in = "title"
            return
        if self._skip:
            return
        for k, v in a.items():  # galleries keep full-size photos in links and data-* attributes
            if k in {"href", "data-vendii-src", "data-src", "data-original", "data-zoom", "data-full", "data-large", "data-image",
                     "data-lazy", "data-big", "data-hires", "content", "data-bg", "style", "data-srcset", "srcset"} and v:
                self.gallery += _IMG_URL.findall(v)
        if tag == "img":
            src = a.get("data-vendii-src") or a.get("data-src") or a.get("data-lazy") or a.get("data-original") or a.get("src") or ""
            if not src and a.get("srcset"):
                src = a["srcset"].split(",")[-1].strip().split(" ")[0]
            w = a.get("width", "")
            if src and not src.startswith("data:") and not (w.isdigit() and int(w) < 200):
                self.imgs.append(src)
        if tag in _VOID:
            if tag == "br" and self.segs and self.segs[-1].blk == self._block():
                self.segs[-1].text += "\n"
            return
        if tag in {"main", "article"}:
            self._content += 1
        blk = self._block()
        if tag in _BLOCK:
            self._blocks += 1
            blk = self._blocks
        self._stack.append((tag, blk))
        if tag == "a":
            self._href.append(a.get("href") or None)
        if re.fullmatch(r"h[1-6]", tag):
            self._heading.append(int(tag[1]))
        if tag in {"dt", "th", "dd", "td"}:
            self._cell.append(tag in {"dt", "th"})

    def handle_endtag(self, tag: str) -> None:
        if self._in == "ld" and tag == "script":
            self._in = None
            return
        if self._in == "title" and tag == "title":
            self._in = None
            return
        if tag in _SKIPPED and not (tag == "header" and self._content):
            if self._skip:
                self._skip -= 1
            return
        if self._skip or tag in _VOID:
            return
        if not any(t == tag for t, _ in self._stack):
            return  # stray end tag
        while self._stack:
            t, _ = self._stack.pop()
            if t == "a" and self._href:
                self._href.pop()
            elif re.fullmatch(r"h[1-6]", t) and self._heading:
                self._heading.pop()
            elif t in {"dt", "th", "dd", "td"} and self._cell:
                self._cell.pop()
            elif t in {"main", "article"} and self._content:
                self._content -= 1
            if t == tag:
                break

    def handle_data(self, data: str) -> None:
        if self._in == "ld":
            self.ld[-1] += data
        elif self._in == "title":
            self.title += data
        elif not self._skip and data.strip():
            text = re.sub(r"[ \t\r\f\v\u00a0]+", " ", data.strip())
            self.text.append(text)
            self.segs.append(Seg(text=text, tag=self._stack[-1][0] if self._stack else "", blk=self._block(),
                                 heading=self._heading[-1] if self._heading else 0,
                                 href=self._href[-1] if self._href else None,
                                 label_cell=bool(self._cell and self._cell[-1])))


# --- reading the layout: pairs, price under the title, description, breadcrumbs ----------------------------

_PHONE_RX = r"(?<![\d.,])(?<![\d.,] )(?<!\d -)(?<!\d - )(?:\+|00|0)\d[\d\s().-]{6,}\d|\b3556\d{7,8}\b"
_CONTACT = re.compile(_PHONE_RX + r"|[\w.+-]+@[\w-]+\.[\w.]+|https?://\S+|www\.\S+")
_PAIR = re.compile(r"^([^:\n]{2,40}?)\s*:\s*(\S[^\n]{0,90})$")
_MONEY = re.compile(r"^(?:(€|eur|euro|lek|leke|lekë|all|usd|\$|£|gbp|chf|mkd|ден|rsd|din)\s*)?(\d[\d\s.,']{0,14})\s*"
                    r"(€|eur|euro|lek|leke|lekë|all|usd|\$|£|gbp|chf|mkd|ден|rsd|din)?\s*(?:/\s*(\w+))?$", re.I)
_CURRENCY = {"€": "EUR", "eur": "EUR", "euro": "EUR", "lek": "ALL", "leke": "ALL", "lekë": "ALL", "all": "ALL",
             "usd": "USD", "$": "USD", "£": "GBP", "gbp": "GBP", "chf": "CHF", "mkd": "MKD", "ден": "MKD",
             "rsd": "RSD", "din": "RSD"}
PERIODS = {"month": ("muaj", "month", "monthly", "mese", "mensile", "mois", "monat", "شهر", "شهريا", "mjesec", "mesec"),
           "day": ("dite", "ditë", "nate", "natë", "day", "night", "giorno", "notte", "nuit", "tag", "يوم", "ليلة", "dan"),
           "week": ("jave", "javë", "week", "settimana", "semaine", "woche", "اسبوع", "أسبوع", "nedelja"),
           "year": ("vit", "year", "anno", "an", "jahr", "سنة", "godina")}


def period_of(word: str | None) -> str | None:
    w = fold(word or "").strip(" ./")
    for period, words in PERIODS.items():
        if any(w == fold(x) or (w.startswith(fold(x)) and len(fold(x)) > 3) for x in words):
            return period
    return None


def _contact_like(v: str) -> bool:
    return bool(_CONTACT.search(v)) and not re.fullmatch(r"[\d\s.,]+\s*[-–]\s*[\d\s.,]+", v.strip())


def pairs_from(segs: list[Seg]) -> list[tuple[int, str, str]]:
    """The page's "label: value" pairs (spec tables, definition lists, chips), as (segment index, label, value).
    Contact details are never taken (the seller's VENDII contact settings apply instead)."""
    out: list[tuple[int, str, str]] = []
    taken: set[int] = set()
    for i, sg in enumerate(segs):
        if i in taken or sg.heading:
            continue
        t = sg.text.strip()
        label = value = None
        if (m := _PAIR.match(t)) and not re.match(r"^\d{1,2}$", m.group(1).strip()):
            label, value = m.group(1), m.group(2)
        elif (t.endswith(":") and 2 <= len(t) <= 41) or (sg.label_cell and 2 <= len(t) <= 40):
            nxt = next((j for j in range(i + 1, min(i + 3, len(segs))) if segs[j].text.strip()), None)
            if nxt is not None and not segs[nxt].text.strip().endswith(":") and len(segs[nxt].text) <= 90 \
                    and not segs[nxt].heading:
                label, value = t.rstrip(":"), segs[nxt].text
                taken.add(nxt)
        if label is None or value is None:
            continue
        label, value = label.strip(" •·-*\t"), value.strip(" •·\t")
        if not label or not value or _contact_like(value) or len(label.split()) > 6:
            continue
        out.append((i, label, value))
    return out


def price_after_title(segs: list[Seg], h1: int | None) -> tuple[float | None, str | None, str | None]:
    """(amount, currency, period) printed just under the ad's title, the way most classifieds show it."""
    if h1 is None:
        return None, None, None
    window = [s for s in segs[h1 + 1:h1 + 9] if not s.heading or s.heading >= 3]
    for k, sg in enumerate(window):
        t = sg.text.strip()
        m = _MONEY.match(t.replace("\u202f", " "))
        if not m or not (m.group(1) or m.group(3)):
            # currency in the next piece ("11 500" + "EUR")
            if m and k + 1 < len(window) and window[k + 1].text.strip().lower() in _CURRENCY:
                amount, cur0 = _num(m.group(2)), _CURRENCY[window[k + 1].text.strip().lower()]
                per = period_of(window[k + 2].text) if k + 2 < len(window) else None
                return amount, cur0, per
            continue
        cur = _CURRENCY.get((m.group(1) or m.group(3) or "").lower())
        per = period_of(m.group(4)) if m.group(4) else None
        if per is None and k + 1 < len(window) and window[k + 1].text.strip().startswith("/"):
            per = period_of(window[k + 1].text.strip()[1:])
        return _num(m.group(2)), cur, per
    return None, None, None


def blocks_of(segs: list[Seg], start: int = 0, stop: int | None = None) -> list[tuple[int, str, int]]:
    """Text of each block in document order: (first segment index, text, characters that are links)."""
    order: list[int] = []
    text: dict[int, list[str]] = {}
    first: dict[int, int] = {}
    links: dict[int, int] = {}
    for i, sg in enumerate(segs[start:stop], start):
        if sg.heading:
            continue
        if sg.blk not in text:
            order.append(sg.blk)
            text[sg.blk], first[sg.blk], links[sg.blk] = [], i, 0
        text[sg.blk].append(sg.text)
        if sg.href:
            links[sg.blk] += len(sg.text)
    return [(first[b], "\n".join(t.rstrip() for t in text[b]).strip(), links[b]) for b in order]


def description_block(segs: list[Seg], h1: int | None, hint: str | None) -> str | None:
    """The ad's own description: the block that starts like the page's summary, else the first real paragraph
    under the title (mostly prose, not links)."""
    blocks = blocks_of(segs)
    if hint:
        head = fold(hint)[:60].strip()
        if len(head) >= 25:
            for _, t, _ in blocks:
                if fold(t).replace("\n", " ").startswith(head) or head in fold(t).replace("\n", " ")[:400]:
                    return t if len(t) > len(hint) else hint
    if h1 is None:
        return None
    for first, t, linked in blocks:
        if first > h1 and len(t) >= 120 and linked < len(t) * 0.3:
            return t
    return None


def breadcrumbs_from(segs: list[Seg], h1: int | None, nodes: list[dict[str, Any]]) -> list[str]:
    for n in nodes:  # schema.org BreadcrumbList first
        if "breadcrumblist" in _types(n):
            items = n.get("itemListElement") or []
            names = [(_name(i.get("item")) if isinstance(i.get("item"), dict) else None) or _name(i.get("name"))
                     for i in (items if isinstance(items, list) else []) if isinstance(i, dict)]
            if names := [x for x in names if x]:
                return names[:8]
    if h1 is None:
        return []
    # links in one short list just above the title
    crumbs: dict[int, list[str]] = {}
    for sg in segs[max(0, h1 - 60):h1]:
        if sg.href and len(sg.text) <= 40 and not sg.heading:
            crumbs.setdefault(sg.blk, []).append(sg.text)
    best = max(crumbs.values(), key=len, default=[])
    return best[:8] if len(best) >= 2 else []


def scrub_contacts(text: str) -> tuple[str, bool]:
    """Phone numbers, emails and links come out of an imported description: on VENDII buyers reach the
    seller through the contact options they choose, and numbers never sit in page text."""
    cleaned = _CONTACT.sub(lambda m: "" if len(re.sub(r"\D", "", m.group(0))) >= 8 or "@" in m.group(0)
                           or m.group(0).lower().startswith(("http", "www")) else m.group(0), text)
    cleaned = re.sub(r"(?im)\b(?:nr\.?\s*)?(?:cel|tel|telefon\w*|phone|mob\w*|whatsapp|viber|kontakto\w*|kontakt)"
                     r"\s*[:.]?\s*(?=$|\n)", "", cleaned)
    cleaned = re.sub(r"(?im)^\s*(?:nr\.?\s*)?(?:cel|tel|telefon\w*|phone|mob\w*|whatsapp|viber|kontakt\w*|"
                     r"email|e-mail|cell)\s*[:.]?\s*$", "", cleaned)
    cleaned = re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", cleaned)).strip()
    return cleaned, cleaned != text.strip()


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


def _strip_site_suffix(title: str | None, site: str | None) -> str | None:
    if not title:
        return title
    parts = re.split(r"\s+[|\-–—]\s+", title)
    if len(parts) > 1 and site and fold(site.split(".")[0]) in fold(parts[-1]).replace(" ", ""):
        parts = parts[:-1]
        if len(parts) > 1 and len(parts[-1]) <= 25:   # "… | Durrës | MerrJep.al" — the town goes too
            parts = parts[:-1]
    return " - ".join(parts).strip() or title


def extract(page: str, url: str) -> Extracted:
    from vendii.modules.listing import import_sites

    c = _Collector()
    with contextlib.suppress(Exception):  # broken HTML still gives partial data
        c.feed(page)
    ex = Extracted(source_url=url, site=(urlsplit(url).hostname or "").removeprefix("www."))
    nodes = [n for raw in c.ld for n in _ld_items(raw)]
    if nodes:
        before = set(ex.attributes)
        _from_ld(nodes, ex, url)
        ex.origin.update({k: "page" for k in set(ex.attributes) - before})
        if ex.title or ex.price:
            ex.found.append("json-ld")
    m = c.meta
    if m.get("og:title") or m.get("og:image"):
        ex.found.append("opengraph")
    h1 = next((i for i, sg in enumerate(c.segs) if sg.heading == 1 and len(sg.text) >= 4), None)
    h1_text = c.segs[h1].text.strip() if h1 is not None else None
    meta_title = m.get("og:title") or m.get("twitter:title") or (c.title.strip() or None)
    if not ex.title:
        if h1_text and (not meta_title or fold(h1_text)[:30] in fold(meta_title) or len(h1_text) >= 12):
            ex.title = h1_text
        else:
            ex.title = _strip_site_suffix(meta_title, ex.site)
    hint = ex.description or m.get("og:description") or m.get("description")
    ex.description = description_block(c.segs, h1, hint) or hint
    ex.price = ex.price or _num(m.get("product:price:amount") or m.get("og:price:amount") or m.get("price"))
    ex.currency = ex.currency or m.get("product:price:currency") or m.get("og:price:currency") or m.get("pricecurrency")
    if ex.price is None:
        amount, cur, per = price_after_title(c.segs, h1)
        if amount:
            ex.price, ex.currency, ex.period = amount, ex.currency or cur, per
            ex.found.append("layout")
    for k in ("og:image", "og:image:url", "og:image:secure_url", "twitter:image"):
        if m.get(k):
            ex.images.insert(0, urljoin(url, m[k]))
    if ex.lat is None and m.get("place:location:latitude"):
        ex.lat, ex.lng = _num(m["place:location:latitude"]), _num(m.get("place:location:longitude"))
    ex.images += [urljoin(url, i) for i in c.imgs]
    ex.specs = [{"label": lbl, "value": val} for _, lbl, val in pairs_from(c.segs)][:60]
    ex.breadcrumbs = breadcrumbs_from(c.segs, h1, nodes)
    import_sites.adapt(ex, c, page, url, h1)   # site readers (MerrJep family first) refine all of the above
    if ex.specs and "specs" not in ex.found:
        ex.found.append("specs")
    body = " \n".join(c.text)[:20_000]
    before = set(ex.attributes)
    # a site reader has already isolated the ad; elsewhere the page body may still hold details (as before)
    mine_text("\n".join(filter(None, [ex.title, c.title.strip(), ex.description, " ".join(ex.breadcrumbs),
                                      "" if ex.adapter else body])), ex)
    ex.origin.update({k: "text" for k in set(ex.attributes) - before})
    if ex.description:
        ex.description = htmllib.unescape(re.sub(r"<[^>]+>", " ", ex.description))
        ex.description = re.sub(r"[ \t]{2,}", " ", ex.description).strip()
        ex.description, ex.contacts_removed = scrub_contacts(ex.description)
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
