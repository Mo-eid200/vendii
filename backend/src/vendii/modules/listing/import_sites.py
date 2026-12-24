"""Site readers for the listing importer.

The generic reader (JSON-LD, OpenGraph, the page's "label: value" pairs, the price under the title) handles
most sites. A reader here adds what one platform does its own way: where the full-size photos live, which
text is the ad's description and which is the shop's blurb, how the category trail is written.

Readers are pure functions of the page (no network, no database) and are unit-tested with saved pages.
Adding a site: write `read_<site>(ex, collector, page, url, h1)` and register its hosts in `READERS`.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

from vendii.modules.ai.query_parser import fold

if TYPE_CHECKING:
    from vendii.modules.listing.importer import Extracted, _Collector


# --- MerrJep family (merrjep.al, merrjep.com, pazar3.mk, pazar3.me, mojtrg.rs: one platform) ---------------

MERRJEP_HOSTS = ("merrjep.al", "merrjep.com", "pazar3.mk", "pazar3.me", "mojtrg.rs")
_MJ_IMAGE = re.compile(r"https?://media\.(?:merrjep\.al|merrjep\.com|pazar3\.mk|pazar3\.me|mojtrg\.rs)/Image/"
                       r"([0-9a-fA-F-]{36})/(\d{8})/(\d+)/(\d+)/([^\"'?\s<>]+)", re.I)
# text that ends the ad's own description on these pages (shop blurb, contact box, report link)
_MJ_STOP = ("pershkrimi i linkut", "informacionet e dyqanit", "kontakti", "nese ky njoftim", "njoftime te ngjajshme",
            "njoftimet nga ky shites", "informacii za prodavnicata", "slicni oglasi", "slični oglasi", "сличнi огласи")
_MJ_NOT_SPECS = {"publikuar", "kontakti", "telefoni", "whatsapp", "viber", "adresa", "objavljeno", "објавено"}


def _slug_of(url: str) -> str | None:
    parts = [p for p in urlsplit(url).path.split("/") if p]
    # /njoftim/{slug}/{id} (also /oglas/, /оглас/ on the sister sites)
    if len(parts) >= 3 and parts[-1].isdigit():
        return fold(unquote(parts[-2]).replace("+", " ")).replace(" ", "-")
    return None


def merrjep_images(page: str, url: str) -> list[str]:
    """Every photo of this ad at original size, in gallery order. Thumbnails of other ads on the page
    (seller's other listings, similar ads) are left out: the gallery's files are named after the ad."""
    slug = _slug_of(url)
    seen: dict[str, str] = {}          # uuid -> original-size address, in page order
    mine: set[str] = set()
    for m in _MJ_IMAGE.finditer(page):
        uid, day, _w, _h, name = m.groups()
        uid = uid.lower()
        stem = fold(unquote(name.rsplit(".", 1)[0]).replace("+", " ")).replace(" ", "-")
        matches = bool(slug) and stem == slug
        if uid not in seen or (matches and uid not in mine):
            host = urlsplit(m.group(0)).hostname
            seen[uid] = f"https://{host}/Image/{uid}/{day}/0/0/{name}" if matches or uid not in seen else seen[uid]
        if matches:
            mine.add(uid)
    if mine:
        return [u for uid, u in seen.items() if uid in mine]
    # no file matched the address (renamed ad): keep the social-preview photo's batch only
    og = re.search(r"""property=["']og:image["'][^>]*content=["']([^"']+)""", page) or \
        re.search(r"""content=["']([^"']+)["'][^>]*property=["']og:image["']""", page)
    if og and (hit := _MJ_IMAGE.search(og.group(1))):
        day = hit.group(2)
        return [u for u in seen.values() if f"/{day}/" in u][:30]
    return []


def read_merrjep(ex: Extracted, c: _Collector, page: str, url: str, h1: int | None) -> None:
    from vendii.modules.listing.importer import pairs_from

    ex.adapter = "merrjep"
    photos = merrjep_images(page, url)
    if photos:
        ex.images = photos + [i for i in ex.images if "media." not in i]
    segs = c.segs
    pairs = [(i, lbl, val) for i, lbl, val in pairs_from(segs) if fold(lbl) not in _MJ_NOT_SPECS]
    # the chips under the price are the ad's specifications; pairs further down belong to the seller box
    if h1 is not None:
        pairs = [p for p in pairs if p[0] > h1]
    stop = next((i for i, sg in enumerate(segs) if (h1 is None or i > h1)
                 and any(fold(sg.text).startswith(s) for s in _MJ_STOP)), None)
    if stop is not None:
        pairs = [p for p in pairs if p[0] < stop]
    if pairs:
        ex.specs = [{"label": lbl, "value": val} for _, lbl, val in pairs]
        last = max(i for i, _, _ in pairs)
        # the description: prose between the last chip and the shop / contact box
        lines = [sg.text for sg in segs[last + 1:stop] if not sg.href and not sg.heading]
        lines = [ln for ln in lines if fold(ln).strip() not in {"", "/", "/ muaj"}]
        text = "\n".join(ln.rstrip() for ln in lines).strip()
        if len(text) >= 20:
            ex.description = text
    # category trail: the links above the title that point into the category tree
    crumbs = [sg.text for sg in segs[:h1 or 0] if sg.href and re.search(r"/(njoftime|oglasi|огласи)/", sg.href)
              and len(sg.text) <= 40]
    crumbs = [c for c in crumbs if fold(c) not in {"njoftime", "oglasi", "огласи"}
              and not fold(c).endswith(("ne gjithe shqiperine", "ne gjithe kosoven"))]
    if crumbs:
        ex.breadcrumbs = crumbs[:8]
    # "Lloji i njoftimit: Kërkohet / Blihet" is a wanted ad, not an offer
    for s in ex.specs:
        if fold(s["label"]) in {"lloji i njoftimit", "tip na oglas", "тип на оглас"}:
            v = fold(s["value"])
            if v.startswith(("kerkohet", "blihet", "kerkoj", "se bara", "се бара", "kupujem")):
                ex.transaction_type = "wanted"


READERS: dict[str, Callable[..., None]] = {h: read_merrjep for h in MERRJEP_HOSTS}


def reader_for(url: str) -> Callable[..., None] | None:
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.").removeprefix("m.")
    for h, fn in READERS.items():
        if host == h or host.endswith("." + h):
            return fn
    return None


def adapt(ex: Extracted, c: _Collector, page: str, url: str, h1: int | None) -> None:
    fn = reader_for(url)
    if fn is not None:
        with contextlib.suppress(Exception):  # a site reader never breaks the generic result
            fn(ex, c, page, url, h1)
    if not ex.adapter:
        _generic_gallery(ex, c, url)


def _generic_gallery(ex: Extracted, c: Any, url: str) -> None:
    """Full-size photos that galleries keep in links / data attributes: add the ones that share the
    social-preview photo's folder, or, without one, those that repeat the main image host."""
    if not c.gallery:
        return
    lead = ex.images[0] if ex.images else None
    if lead:
        folder = lead.rsplit("/", 1)[0]
        host = urlsplit(lead).hostname
        same = [g for g in c.gallery if g.rsplit("/", 1)[0] == folder]
        if len(same) < 2:
            same = [g for g in c.gallery if urlsplit(g).hostname == host]
    else:
        same = c.gallery
    ex.images = [*(ex.images[:1]), *same, *ex.images[1:]]
