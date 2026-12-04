"""Phone numbers in E.164, per country (no dependencies, unit-tested)."""

from __future__ import annotations

import re

E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def normalize_phone(raw: str, phone_prefix: str, trunk_prefix: str = "0") -> str:
    """National numbers use the request country's prefix: in Albania '069 123 4567' → '+355691234567',
    in Kosovo '044 123 456' → '+38344123456'. International forms ('+…', '00…') are kept as typed."""
    digits = re.sub(r"[^\d+]", "", raw.strip())
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    elif not digits.startswith("+"):
        if trunk_prefix and digits.startswith(trunk_prefix):
            digits = digits[len(trunk_prefix):]
        digits = phone_prefix + digits
    if not E164.match(digits):
        raise ValueError("not a valid phone number")
    return digits


def loose_phone(v: str) -> str:
    v = v.strip()
    if not re.fullmatch(r"[+\d][\d\s().-]{5,24}", v):
        raise ValueError("not a valid phone number")
    return v
