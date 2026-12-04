"""Natural-language search → structured filters.

The production path asks the LLM (task 'parse_search_query') with the category schema in the
prompt. This module is the deterministic fallback used when AI is disabled, times out, or for
the first keystrokes: it understands the common shapes people type in EN / SQ / IT, e.g.

    "2 bedroom apartment in blloku under 150k"
    "apartament 2+1 me qira ne tirane deri 600 euro"
    "bmw x5 diesel automatic after 2018"
    "عاوز شقة 3 غرف للإيجار في بلوكو من 400 إلى 700 يورو"     (Arabic, incl. Egyptian dialect; voice transcripts)
    "between 100k and 150k" / "100-150k" / "nga 100 deri 150 mije"

Output keys match /v1/search parameters so the frontend can show them as editable chips.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from vendii.core.money import parse_human_amount


@dataclass
class ParsedQuery:
    sector: str | None = None
    category_path: str | None = None
    transaction_type: str | None = None
    location_path: str | None = None
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    currency: str = "EUR"
    attrs: dict[str, str] = field(default_factory=dict)  # same syntax as a.<key> query params
    leftover: str = ""
    confidence: float = 0.0

    def as_params(self) -> dict[str, Any]:
        out: dict[str, Any] = {k: v for k, v in {
            "sector": self.sector, "category": self.category_path, "tx": self.transaction_type,
            "location": self.location_path,
            "price_min": _plain(self.price_min), "price_max": _plain(self.price_max),
            "q": self.leftover or None,
        }.items() if v}
        if self.price_min is not None or self.price_max is not None:
            out["currency"] = self.currency
        out.update({f"a.{k}": v for k, v in self.attrs.items()})
        return out


def _plain(v: Decimal | None) -> str | None:
    return None if v is None else format(v.normalize(), "f")


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    # Arabic: Arabic-Indic digits, tatweel, ta marbuta / alef maqsura spellings people mix freely
    return text.translate(_ARABIC_FOLD)


_ARABIC_FOLD = str.maketrans({**{chr(0x0660 + i): str(i) for i in range(10)}, **{chr(0x06F0 + i): str(i) for i in range(10)},
                              "\u0640": "", "\u0629": "\u0647", "\u0649": "\u064a", "\u066b": ".", "\u066c": ",",
                              "\u060c": ","})

_AR_NUMBERS = {"واحد": 1, "واحده": 1, "اثنين": 2, "اتنين": 2, "ثلاث": 3, "ثلاثه": 3, "تلات": 3, "تلاته": 3,
               "اربع": 4, "اربعه": 4, "خمس": 5, "خمسه": 5, "ست": 6, "سته": 6, "سبع": 7, "سبعه": 7}
_AR_N = "|".join(sorted(_AR_NUMBERS, key=len, reverse=True))

# Spoken / Arabic phrasing → the shapes the parser already understands. Applied to folded text, in order.
SPOKEN_RULES: list[tuple[str, str]] = [
    (rf"\b({_AR_N})\b", "__ARNUM__"),
    # amounts: "150 الف" → 150k, "1.5 مليون" → 1.5m (also Albanian "mije"/"milion", Italian "mila")
    (r"(\d+(?:[.,]\d+)?)\s*(?:الف|الاف|mije|mila|thousand)\b", r"\1k"),
    (r"(\d+(?:[.,]\d+)?)\s*(?:مليون|ملايين|milion\w*|milioni|million)\b", r"\1m"),
    # ranges first, so their words are not taken as single bounds
    (r"(?:في\s+حدود\s+)?(?:من|بين)\s+(\d[\d.,]*\s*[km]?)\s+(?:الي|لحد|ل|و|حتي|-)\s*(\d[\d.,]*\s*[km]?)",
     r" from \1 under \2 "),
    (r"\bbetween\s+(\d[\d.,]*\s*[km]?)\s+and\s+(\d[\d.,]*\s*[km]?)", r" from \1 under \2 "),
    (r"\btra\s+(\d[\d.,]*\s*[km]?)\s+e\s+(\d[\d.,]*\s*[km]?)", r" from \1 under \2 "),
    (r"\bnga\s+(\d[\d.,]*\s*[km]?)\s+(?:deri(?:\s+ne)?|-)\s*(\d[\d.,]*\s*[km]?)", r" from \1 under \2 "),
    (r"(?<![\w+])(\d[\d.,]*)\s*([km]?)\s*[-–]\s*(\d[\d.,]*)\s*([km]?)\b(?!\s*(?:m2|sqm))", "__RANGE__"),
    (r"(?:اقل\s+من|تحت|لحد|حد\s+اقصي|في\s+حدود|بحد\s+اقصي|مش\s+اكتر\s+من)\s+(\d)", r" under \1"),
    (r"(?:اكثر\s+من|اكتر\s+من|فوق|ابتداء\s+من|يبدا\s+من)\s+(\d)", r" over \1"),
    # property
    (r"\b(?:ال)?(?:شقه|شقق)\b", " apartment "), (r"\b(?:ال)?(?:استوديو|ستوديو)\b", " studio "),
    (r"\b(?:ال)?(?:فيلا|فلل|فيلات)\b", " villa "), (r"\b(?:ال)?(?:بيت|منزل|بيوت)\b", " house "),
    (r"\b(?:ال)?(?:ارض|اراضي|قطعه\s+ارض)\b", " land "), (r"\b(?:ال)?(?:مكتب|مكاتب)\b", " office "),
    (r"\b(?:ال)?(?:محل|محلات)\b", " shop "),
    (r"\b(\d{1,2})\s*(?:غرف|غرفه|اوض|اوضه|غرف\s+نوم|غرفه\s+نوم)\b", r" \1 bedrooms "),
    (r"\b(?:غرفتين|اوضتين)(?:\s+نوم)?\b", " 2 bedrooms "), (r"\b(?:غرفه|اوضه)\s+واحده\b", " 1 bedrooms "),
    (r"(\d{2,4})\s*(?:متر|م2|م)\b", r" \1 m2 "),
    # transaction
    (r"\b(?:لل|ل|ال)?(?:ايجار|اجار)\s+(?:يومي|بالليله|في\s+الليله|سياحي)\b", " per night "),
    (r"\b(?:لل|ل|ال)?(?:ايجار|اجار|تاجير)\b", " for rent "),
    (r"\b(?:لل|ل|ال)?(?:بيع|تمليك|شراء)\b", " for sale "),
    # vehicles
    (r"\b(?:ال)?(?:عربيه|عربيات|سياره|سيارات)\s+(?:كهربائيه|كهربا)\b", " electric car "),
    (r"\b(?:ال)?(?:عربيه|عربيات|سياره|سيارات)\b", " car "),
    (r"\b(?:ال)?(?:موتوسيكل|موتسيكل|دراجه\s+ناريه|سكوتر)\b", " motorcycle "),
    (r"\b(?:ال)?(?:فان|ميكروباص|شاحنه|نقل)\b", " van "),
    (r"\b(?:ديزل|سولار)\b", " diesel "), (r"\bبنزين\b", " petrol "), (r"\b(?:هايبرد|هايبريد|هجين)\b", " hybrid "),
    (r"\b(?:اوتوماتيك|اتوماتيك)\b", " automatic "), (r"\b(?:مانيوال|عادي)\b", " manual "),
    (r"(?:موديل\s+)?(?:بعد|من)\s+((?:19|20)\d\d)|موديل\s+((?:19|20)\d\d)\s+(?:وطالع|و\s+اعلي|فما\s+فوق)",
     "__YEAR__"),
    # car makes as people say them in Arabic
    (r"\bبي\s*ام\s*(?:دبليو)?\b", " bmw "), (r"\bمرسيدس(?:\s+بنز)?\b", " mercedes benz "), (r"\bتويوتا\b", " toyota "),
    (r"\bفولكس(?:\s*فاجن)?\b", " volkswagen "), (r"\bاودي\b", " audi "), (r"\bهيونداي\b", " hyundai "),
    (r"\bكيا\b", " kia "), (r"\bنيسان\b", " nissan "), (r"\bفيات\b", " fiat "), (r"\bبيجو\b", " peugeot "),
    (r"\bرينو\b", " renault "), (r"\bفورد\b", " ford "), (r"\bهوندا\b", " honda "), (r"\bسكودا\b", " skoda "),
    (r"\bاوبل\b", " opel "), (r"\bتسلا\b", " tesla "),
    (r"\bو?(?:صاله|ريسبشن|ليفنج)\b", " "),
    # currency
    (r"\b(?:يورو|اورو)\b", " euro "), (r"\b(?:ليك|ليكي)\b", " lek "), (r"\bدولار\b", " usd "),
    # filler words of spoken requests ("I want", "looking for", "in the area of")
    (r"\b(?:عاوز|عايز|عاوزه|عايزه|اريد|ابغي|محتاج|ابحث\s+عن|بدور\s+علي|دورلي\s+علي|لو\s+سمحت|منطقه|في|حي|ب)\b", " "),
    (r"\b(?:i\s+want|i\s+need|looking\s+for|show\s+me|find\s+me|please|dua|kerkoj|cerco|voglio)\b", " "),
]


def normalize_spoken(t: str) -> str:
    """Turn spoken or Arabic phrasing into canonical tokens. Input must already be fold()-ed."""
    for rx, rep in SPOKEN_RULES:
        if rep == "__ARNUM__":
            t = re.sub(rx, lambda m: str(_AR_NUMBERS[m.group(1)]), t)
        elif rep == "__RANGE__":
            def _range(m: re.Match[str]) -> str:
                lo, lu, hi, hu = m.group(1), m.group(2), m.group(3), m.group(4)
                return f" from {lo}{lu or hu} under {hi}{hu} "
            t = re.sub(rx, _range, t)
        elif rep == "__YEAR__":
            t = re.sub(rx, lambda m: f" after {m.group(1) or m.group(2)} ", t)
        else:
            t = re.sub(rx, rep, t)

    def _unit(m: re.Match[str]) -> str:  # "from 100 under 150k" → the unit said once applies to both
        lo, hi, unit = m.group(1), m.group(2), m.group(3)
        try:
            ok = float(lo.replace(",", ".")) <= float(hi.replace(",", "."))
        except ValueError:
            ok = False
        return f"from {lo}{unit if ok else ''} under {hi}{unit}"
    t = re.sub(r"from (\d[\d.,]*) under (\d[\d.,]*)([km])\b", _unit, t)
    return re.sub(r"\s+", " ", t).strip()


CATEGORY_WORDS: list[tuple[str, str, str]] = [
    # (regex on folded text, category path, sector)
    (r"\b(apartments?|apartament\w*|flat|appartament\w*|studio|garsonier\w*|\d\+1)\b",
     "real_estate.residential.apartments", "real_estate"),
    (r"\b(houses?|shtepi\w*|casa|case)\b", "real_estate.residential.houses", "real_estate"),
    (r"\b(villas?|vil[ae]\w*)\b", "real_estate.residential.villas", "real_estate"),
    (r"\b(rooms?|dhom[ae]\b|stanza)\b", "real_estate.residential.rooms", "real_estate"),
    (r"\b(office|zyr[ae]\w*|ufficio)\b", "real_estate.commercial.offices", "real_estate"),
    (r"\b(shop|dyqan\w*|negozio)\b", "real_estate.commercial.shops", "real_estate"),
    (r"\b(land|plot|tok[ae]\b|truall\w*|terreno)\b", "real_estate.land", "real_estate"),
    (r"\b(electric\s+car|ev|tesla|makin[ae]\s+elektrike?)\b", "vehicles.electric_vehicles.electric_cars", "vehicles"),
    (r"\b(motorcycles?|motor\b|motocikl\w*|moto|scooter|skuter)\b", "vehicles.motorcycles", "vehicles"),
    (r"\b(van|furgon\w*|truck|kamion\w*)\b", "vehicles.commercial_vehicles", "vehicles"),
    (r"\b(cars?|makin[ae]\w*|auto|automjet\w*)\b", "vehicles.cars", "vehicles"),
]
TX_WORDS = [
    (r"\b(for\s+rent|to\s+rent|rent|me\s+qira|qira|affitto|in\s+affitto)\b", "rent_long"),
    (r"\b(per\s+night|nightly|ditore|nat[ae]|holiday|vacation|airbnb)\b", "rent_short"),
    (r"\b(for\s+sale|buy|shitet|ne\s+shitje|shes|vendita|in\s+vendita)\b", "sale"),
]


def parse(text: str, *, locations: Sequence[Mapping[str, Any]] = (),
          makes: Sequence[str] = (), models: Mapping[str, str] | None = None) -> ParsedQuery:
    """`locations`: [{path, names: [...]}] from geo (names + aliases, folded).
    `makes`: option keys of 'make'; `models`: model key → make key."""
    t = normalize_spoken(fold(text))
    out = ParsedQuery()
    consumed: list[tuple[int, int]] = []
    hits = 0

    def take(m: re.Match[str]) -> None:
        consumed.append(m.span())

    for rx, path, sector in CATEGORY_WORDS:
        m = re.search(rx, t)
        if m:
            out.category_path, out.sector = path, sector
            take(m)
            hits += 1
            break
    for rx, tx in TX_WORDS:
        m = re.search(rx, t)
        if m:
            out.transaction_type = tx
            take(m)
            hits += 1
            break
    if out.transaction_type == "rent_long" and re.search(TX_WORDS[1][0], t):
        out.transaction_type = "rent_short"

    # bedrooms: "2 bedroom", "2 dhoma gjumi", "2+1" (Albanian: rooms + living room)
    m = re.search(r"\b(\d{1,2})\s*(?:bed(?:room)?s?|br|dhoma\s+gjumi|camere|camera)\b", t) or \
        re.search(r"\b(\d)\+1\b", t)
    if m:
        out.attrs["bedrooms"] = f"{m.group(1)}..{m.group(1)}"
        take(m)
        hits += 1
    m = re.search(r"\b(\d{2,4})\s*(?:m2|m²|sqm|metra\s+katror\w*|mq)\b", t)
    if m:
        out.attrs["area_m2"] = f"{m.group(1)}.."
        take(m)
        hits += 1

    # price: "under/deri/fino a X", "from/mbi/da X", "X-Y"
    m = re.search(r"\b(?:under|below|max|up\s+to|deri(?:\s+ne)?|nen|fino\s+a|massimo)\s+([\d.,\s]+\s*(?:k|m|mije)?)", t)
    if m and (v := parse_human_amount(m.group(1))) is not None:
        out.price_max = v
        take(m)
        hits += 1
    m = re.search(r"\b(?:over|above|from|min|mbi|nga|da|almeno)\s+([\d.,\s]+\s*(?:k|m|mije)?)", t)
    if m and not re.match(r"\s*(19|20)\d\d\b", m.group(1)) and (v := parse_human_amount(m.group(1))) is not None:
        out.price_min = v
        take(m)
        hits += 1
    if re.search(r"\b(lek|leke|all)\b", t):
        out.currency = "ALL"
    elif re.search(r"\b(usd|dollar|\$)", t):
        out.currency = "USD"

    # vehicles
    if out.sector in (None, "vehicles"):
        for mk in makes:
            m = re.search(rf"\b{re.escape(mk.replace('_', ' '))}\b", t)
            if m:
                out.attrs["make"] = mk
                out.sector = out.sector or "vehicles"
                out.category_path = out.category_path or "vehicles.cars"
                take(m)
                hits += 1
                break
        for model_key, make_key in (models or {}).items():
            m = re.search(rf"\b{re.escape(model_key.replace('_', ' '))}\b", t)
            if m and out.attrs.get("make", make_key) == make_key:
                out.attrs["model"] = model_key
                out.attrs.setdefault("make", make_key)
                take(m)
                hits += 1
                break
        for word, key in (("diesel", "diesel"), ("nafte", "diesel"), ("petrol", "petrol"), ("benzine", "petrol"),
                          ("hybrid", "hybrid"), ("hibrid", "hybrid"), ("electric", "electric"), ("elektrik", "electric")):
            m = re.search(rf"\b{word}\b", t)
            if m and out.sector == "vehicles":
                out.attrs["fuel_type"] = key
                take(m)
                hits += 1
                break
        m = re.search(r"\b(automatic|automatik\w*|manual\w*|manuale)\b", t)
        if m and out.sector == "vehicles":
            out.attrs["transmission"] = "automatic" if m.group(1).startswith("autom") else "manual"
            take(m)
        m = re.search(r"\b(?:after|since|from|pas|nga|dal)\s+((?:19|20)\d\d)\b", t)
        if m:
            out.attrs["year"] = f"{m.group(1)}.."
            take(m)
            hits += 1

    # location: longest matching name/alias wins
    best: tuple[int, str, tuple[int, int]] | None = None
    for loc in locations:
        for name in loc["names"]:
            m = re.search(rf"\b{re.escape(fold(name))}\b", t)
            if m and (best is None or len(name) > best[0]):
                best = (len(name), loc["path"], m.span())
    if best:
        out.location_path = best[1]
        consumed.append(best[2])
        hits += 1

    # whatever we did not understand stays as free text for full-text search
    chars = list(t)
    for a, b in consumed:
        for i in range(a, b):
            chars[i] = " "
    leftover = re.sub(r"\b(in|ne|a|at|with|me|per|the|for|and|e|dhe|di|con|euro|eur|lek|leke|usd|€)(?=\s|$)", " ",
                      "".join(chars))
    out.leftover = re.sub(r"\s+", " ", leftover).strip()
    out.confidence = min(1.0, hits / 4)
    return out
