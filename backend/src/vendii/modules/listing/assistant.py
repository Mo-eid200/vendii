"""Listing assistant: fills the category form from imported data and suggests improvements.

Everything here is pure (no DB, no network) so it is fast, deterministic and unit-tested. The LLM
path (when enabled) only rewrites wording; facts always come from the seller's own fields.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from vendii.modules.ai.query_parser import fold

# Fields buyers filter on first, per sector — drive "what to add next" ordering.
IMPORTANCE: dict[str, list[str]] = {
    "real_estate": ["area_m2", "bedrooms", "bathrooms", "floor", "furnishing", "condition", "has_elevator",
                    "has_parking", "heating", "year_built", "ownership_doc", "has_balcony", "total_floors"],
    "vehicles": ["make", "model", "year", "mileage_km", "fuel_type", "transmission", "body_type", "power_kw",
                 "engine_cc", "color", "customs_cleared", "first_owner", "doors"],
}

PHOTO_CHECKLIST: dict[str, list[str]] = {
    "real_estate": ["living_room", "kitchen", "bedroom", "bathroom", "view_or_balcony", "building_entrance", "floor_plan"],
    "vehicles": ["front_three_quarter", "rear_three_quarter", "side", "interior_front", "dashboard_mileage",
                 "engine_bay", "tyres", "documents_hidden_vin"],
}
MIN_PHOTOS = {"real_estate": 6, "vehicles": 8}

TITLE_TEMPLATES: dict[str, dict[str, str]] = {
    "real_estate": {
        "en": "{bedrooms_txt}{category} {tx_txt}{area_txt}{place_txt}",
        "sq": "{category} {bedrooms_sq}{tx_sq}{area_txt}{place_sq}",
        "it": "{category} {bedrooms_it}{tx_it}{area_txt}{place_it}",
        "ar": "{category} {tx_ar}{bedrooms_ar}{area_txt}{place_ar}",
    },
    "vehicles": {
        "en": "{make} {model} {year}{fuel_txt}{trans_txt}{km_txt}",
        "sq": "{make} {model} {year}{fuel_txt}{trans_txt}{km_txt}",
        "it": "{make} {model} {year}{fuel_txt}{trans_txt}{km_txt}",
        "ar": "{make} {model} {year}{fuel_txt}{trans_txt}{km_txt}",
    },
}
TX_WORDS = {
    "en": {"sale": "for sale", "rent_long": "for rent", "rent_short": "for short stays"},
    "sq": {"sale": "në shitje", "rent_long": "me qira", "rent_short": "me qira ditore"},
    "it": {"sale": "in vendita", "rent_long": "in affitto", "rent_short": "per brevi soggiorni"},
    "ar": {"sale": "للبيع", "rent_long": "للإيجار", "rent_short": "للإيجار اليومي"},
}
_PHONE = re.compile(r"(?:\+|00)?\d[\d\s().-]{7,}\d")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_URL = re.compile(r"https?://\S+|www\.\S+")


@dataclass
class Fitted:
    attributes: dict[str, Any] = field(default_factory=dict)
    unmatched: dict[str, Any] = field(default_factory=dict)       # found but not a field (or value not allowed)
    missing_required: list[dict[str, Any]] = field(default_factory=list)
    missing_recommended: list[dict[str, Any]] = field(default_factory=list)


def _fields(ui_tx: dict[str, Any]) -> list[dict[str, Any]]:
    return [f for g in ui_tx.get("groups", []) for f in g.get("fields", [])]


def _label(f: dict[str, Any], locale: str) -> str:
    lbl = f.get("label") or {}
    return str(lbl.get(locale) or lbl.get("en") or f["key"])


def _match_option(value: Any, options: list[dict[str, Any]], parent_value: Any = None) -> str | None:
    want = fold(str(value)).strip().replace("-", " ").replace("_", " ")
    for o in options:
        if parent_value is not None and o.get("parent") not in (None, parent_value):
            continue
        names = [o["value"], *(o.get("label") or {}).values()]
        if any(fold(str(n)).replace("-", " ").replace("_", " ") == want for n in names):
            return str(o["value"])
    for o in options:  # loose: "Diesel 2.0" → diesel, "Mercedes-Benz" → mercedes_benz
        if parent_value is not None and o.get("parent") not in (None, parent_value):
            continue
        key = fold(str(o["value"])).replace("_", " ")
        if len(key) >= 2 and (want == key or want.startswith(key + " ")):
            return str(o["value"])
    return None


def fit_to_schema(found: dict[str, Any], ui_tx: dict[str, Any], *, sector: str | None, locale: str) -> Fitted:
    out = Fitted()
    fields = _fields(ui_tx)
    by_key = {f["key"]: f for f in fields}
    for f in fields:  # parents (make) before children (model)
        key = f["key"]
        if key not in found or found[key] in (None, ""):
            continue
        v, w = found[key], f["widget"]
        try:
            if w == "select":
                parent_val = out.attributes.get(f["depends_on"]) if f.get("depends_on") else None
                m = _match_option(v, f.get("options", []), parent_val)
                if m is None:
                    out.unmatched[key] = v
                    continue
                v = m
            elif w == "chips":
                vals = v if isinstance(v, list) else [v]
                v = [m for x in vals if (m := _match_option(x, f.get("options", [])))]
                if not v:
                    continue
            elif w == "switch":
                v = v if isinstance(v, bool) else fold(str(v)) in {"true", "yes", "po", "si", "1", "نعم"}
            elif w in {"number", "year"}:
                v = int(float(v))
            elif w == "measure":
                v = float(v)
            else:
                v = str(v)[:500]
        except (TypeError, ValueError):
            out.unmatched[key] = v
            continue
        if ("min" in f and isinstance(v, (int, float)) and v < f["min"]) or \
           ("max" in f and isinstance(v, (int, float)) and v > f["max"]):
            out.unmatched[key] = v
            continue
        out.attributes[key] = v
    out.unmatched.update({k: v for k, v in found.items() if k not in by_key})
    order = {k: i for i, k in enumerate(IMPORTANCE.get(sector or "", []))}
    for f in sorted(fields, key=lambda f: order.get(f["key"], 999)):
        if f["key"] in out.attributes:
            continue
        item = {"key": f["key"], "label": _label(f, locale), "widget": f["widget"]}
        (out.missing_required if f.get("required") else out.missing_recommended).append(item)
    return out


def _opt_label(ui_tx: dict[str, Any], key: str, value: Any, locale: str) -> str:
    for f in _fields(ui_tx):
        if f["key"] == key:
            for o in f.get("options", []):
                if o["value"] == value:
                    return (o.get("label") or {}).get(locale) or (o.get("label") or {}).get("en") or str(value)
    return str(value).replace("_", " ").title()


def suggest_title(*, sector: str, locale: str, category_name: str, tx: str, attrs: dict[str, Any],
                  place: str | None, ui_tx: dict[str, Any]) -> str:
    loc = locale if locale in TITLE_TEMPLATES.get(sector, {}) else "en"
    a = attrs
    b = a.get("bedrooms")
    area = a.get("area_m2")
    params = {
        "category": category_name, "tx_txt": TX_WORDS["en"].get(tx, ""),
        "tx_sq": TX_WORDS["sq"].get(tx, "") + " ", "tx_it": TX_WORDS["it"].get(tx, "") + " ",
        "tx_ar": TX_WORDS["ar"].get(tx, "") + " ",
        "bedrooms_txt": f"{b}-bedroom " if b else "", "bedrooms_sq": f"{b}+1 " if b else "",
        "bedrooms_it": f"{b + 1} locali " if b else "", "bedrooms_ar": f"{b} غرف " if b else "",
        "area_txt": f", {int(area)} m²" if area else "",
        "place_txt": f" in {place}" if place else "", "place_sq": f" në {place}" if place else "",
        "place_it": f" a {place}" if place else "", "place_ar": f" في {place}" if place else "",
        "make": _opt_label(ui_tx, "make", a["make"], loc) if a.get("make") else "",
        "model": _opt_label(ui_tx, "model", a["model"], loc) if a.get("model") else "",
        "year": str(a.get("year") or ""),
        "fuel_txt": f", {_opt_label(ui_tx, 'fuel_type', a['fuel_type'], loc)}" if a.get("fuel_type") else "",
        "trans_txt": f", {_opt_label(ui_tx, 'transmission', a['transmission'], loc)}" if a.get("transmission") else "",
        "km_txt": f", {int(a['mileage_km']):,} km".replace(",", ".") if a.get("mileage_km") else "",
    }
    title = TITLE_TEMPLATES.get(sector, {}).get(loc, "{category}").format(**params)
    title = re.sub(r"\s+", " ", re.sub(r"\s+,", ",", title)).strip(" ,")
    return title[:1].upper() + title[1:120]


def suggest_description(*, sector: str, locale: str, attrs: dict[str, Any], ui_tx: dict[str, Any]) -> str:
    """A factual, scannable draft: one line per known field, grouped like the form."""
    lines: list[str] = []
    for g in ui_tx.get("groups", []):
        for f in g.get("fields", []):
            k = f["key"]
            if k not in attrs or f.get("pii"):
                continue
            v = attrs[k]
            if f["widget"] == "switch":
                if not v:
                    continue
                txt = _label(f, locale)
            elif f["widget"] == "select":
                txt = f"{_label(f, locale)}: {_opt_label(ui_tx, k, v, locale)}"
            elif f["widget"] == "chips":
                txt = f"{_label(f, locale)}: " + ", ".join(_opt_label(ui_tx, k, x, locale) for x in v)
            else:
                unit = f" {f['unit']}".replace("m2", "m²") if f.get("unit") else ""
                txt = f"{_label(f, locale)}: {v}{unit}"
            lines.append(f"• {txt}")
    closing = {"en": "Message me here on VENDII to arrange a viewing.",
               "sq": "Më shkruani këtu në VENDII për ta parë.",
               "it": "Scrivimi qui su VENDII per una visita.",
               "ar": "راسلني هنا على VENDII لترتيب موعد للمعاينة."}
    if sector == "vehicles":
        closing = {"en": "Inspection welcome — message me here on VENDII.",
                   "sq": "Mund ta kontrolloni — më shkruani këtu në VENDII.",
                   "it": "Visione e prova benvenute — scrivimi qui su VENDII.",
                   "ar": "الفحص مرحّب به — راسلني هنا على VENDII."}
    return "\n".join([*lines, "", closing.get(locale, closing["en"])]).strip()


def review(*, sector: str | None, locale: str, title: str | None, description: str | None, photos: int,
           fitted: Fitted, price_position: str | None = None, seller_type: str | None = None,
           has_license: bool = True) -> list[dict[str, Any]]:
    """Ordered tips. `severity`: block (cannot publish), warn (hurts results), tip (nice to have)."""
    tips: list[dict[str, Any]] = []
    for f in fitted.missing_required:
        tips.append({"code": "required_field", "severity": "block", "field": f["key"], "label": f["label"]})
    need = MIN_PHOTOS.get(sector or "", 5)
    if photos == 0:
        tips.append({"code": "no_photos", "severity": "block"})
    elif photos < need:
        tips.append({"code": "few_photos", "severity": "warn", "have": photos, "recommended": need,
                     "checklist": PHOTO_CHECKLIST.get(sector or "", [])})
    t = title or ""
    if len(t) < 15:
        tips.append({"code": "short_title", "severity": "warn"})
    letters = [c for c in t if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6 and len(letters) > 8:
        tips.append({"code": "all_caps_title", "severity": "warn"})
    if re.search(r"(!{2,}|\?{2,}|€{2,})", t):
        tips.append({"code": "shouty_title", "severity": "tip"})
    d = description or ""
    if len(d) < 80:
        tips.append({"code": "short_description", "severity": "warn"})
    if _PHONE.search(d) or _EMAIL.search(d) or _URL.search(d):
        tips.append({"code": "contact_in_description", "severity": "warn"})
    for f in fitted.missing_recommended[:5]:
        tips.append({"code": "add_field", "severity": "tip", "field": f["key"], "label": f["label"]})
    if price_position == "high":
        tips.append({"code": "price_above_market", "severity": "tip"})
    elif price_position == "low":
        tips.append({"code": "price_below_market", "severity": "tip"})
    if seller_type == "broker" and not has_license:
        tips.append({"code": "add_broker_license", "severity": "warn"})
    return tips


def quality_preview(tips: list[dict[str, Any]]) -> int:
    weight = {"block": 25, "warn": 10, "tip": 3}
    return max(0, 100 - sum(weight[t["severity"]] for t in tips))
