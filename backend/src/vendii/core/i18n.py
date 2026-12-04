"""Locale negotiation and translatable JSONB labels ({"en": "...", "sq": "..."})."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

SUPPORTED_LOCALES = ("en", "sq", "it", "ar", "de", "tr")
RTL_LOCALES = frozenset({"ar"})
DEFAULT_LOCALE = "en"


def fallback_chain(locale: str, country_default: str | None = None) -> list[str]:
    """'sq-AL' -> ['sq-AL', 'sq', <country default>, 'en']; no duplicates, order kept."""
    chain: list[str] = []
    for loc in (locale, locale.split("-")[0], country_default, DEFAULT_LOCALE):
        if loc and loc not in chain:
            chain.append(loc)
    return chain


def pick(label: Mapping[str, str] | None, locale: str, country_default: str | None = None) -> str:
    """Best label for a locale; falls back through the chain, then to any value."""
    if not label:
        return ""
    for loc in fallback_chain(locale, country_default):
        value = label.get(loc)
        if value:
            return value
    return next(iter(label.values()), "")


def negotiate(accept_language: str | None, supported: Iterable[str] = SUPPORTED_LOCALES) -> str:
    """Pick a supported locale from an Accept-Language header (q-values respected)."""
    if not accept_language:
        return DEFAULT_LOCALE
    sup = list(supported)
    ranked: list[tuple[float, int, str]] = []
    for i, part in enumerate(accept_language.split(",")):
        piece = part.strip()
        if not piece:
            continue
        tag, _, params = piece.partition(";")
        q = 1.0
        if params.strip().startswith("q="):
            try:
                q = float(params.strip()[2:])
            except ValueError:
                q = 0.0
        ranked.append((-q, i, tag.strip().lower()))
    for neg_q, _, tag in sorted(ranked):
        if neg_q >= 0:  # q=0 means "not acceptable"
            continue
        for candidate in (tag, tag.split("-")[0]):
            if candidate in sup:
                return candidate
    return DEFAULT_LOCALE


def direction(locale: str) -> str:
    return "rtl" if locale.split("-")[0] in RTL_LOCALES else "ltr"
