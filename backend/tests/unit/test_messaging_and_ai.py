from __future__ import annotations

from decimal import Decimal

import pytest

from vendii.modules.ai.query_parser import parse
from vendii.modules.messaging.risk import flags_for, redact_contacts

LOCS = [
    {"path": "al.tirana.tirana", "names": ["Tiranë", "Tirane", "Tirana", "Tirona"]},
    {"path": "al.tirana.tirana.blloku", "names": ["Blloku", "Bllok", "Block"]},
    {"path": "al.durres.durres", "names": ["Durrës", "Durres", "Durazzo"]},
]
MAKES = ["bmw", "mercedes_benz", "tesla", "volkswagen"]
MODELS = {"x5": "bmw", "model_3": "tesla", "golf": "volkswagen"}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Is it still available?", []),
        ("Please pay the deposit by Western Union, I am abroad", ["off_platform_payment", "shipping_scam_pattern"]),
        ("Dergo paradhënie me transfertë bankare", ["off_platform_payment"]),
        ("Scrivimi su WhatsApp +355 69 123 4567", ["contact_shared", "move_off_platform"]),
        ("see photos at http://vendii-secure-pay.com/login", ["phishing_link"]),
        ("details: https://bit.ly/3xYz", ["shortened_link"]),
        ("listing https://vendii.com/l/RE8K2QXM", []),
        ("Built in 2019, 3rd floor", []),
        ("Pay with ＢＩＴＣＯＩＮ only", ["off_platform_payment"]),  # fullwidth letters folded
    ],
)
def test_message_flags(body, expected):
    assert flags_for(body) == sorted(expected)


def test_redact_contacts():
    assert redact_contacts("call 069 123 4567 or a@b.al, floor 3") == "call [phone hidden] or [email hidden], floor 3"


def test_parse_english_real_estate():
    p = parse("2 bedroom apartment in Blloku for rent under 900", locations=LOCS)
    assert p.category_path == "real_estate.residential.apartments"
    assert p.transaction_type == "rent_long"
    assert p.location_path == "al.tirana.tirana.blloku"
    assert p.attrs["bedrooms"] == "2..2"
    assert p.price_max == Decimal(900)
    assert p.confidence == 1.0


def test_parse_albanian():
    p = parse("apartament 2+1 me qira ne tiranë deri 600 euro", locations=LOCS)
    assert (p.category_path, p.transaction_type, p.location_path) == (
        "real_estate.residential.apartments", "rent_long", "al.tirana.tirana")
    assert p.attrs["bedrooms"] == "2..2" and p.price_max == Decimal(600)


def test_parse_vehicle():
    p = parse("bmw x5 diesel automatic after 2018 under 35k", makes=MAKES, models=MODELS)
    assert p.sector == "vehicles" and p.category_path == "vehicles.cars"
    assert p.attrs == {"make": "bmw", "model": "x5", "fuel_type": "diesel", "transmission": "automatic",
                       "year": "2018.."}
    assert p.price_max == Decimal(35000)
    assert p.as_params()["a.model"] == "x5" and p.as_params()["currency"] == "EUR"


def test_parse_keeps_unknown_words_as_free_text():
    p = parse("sunny apartment with sea view Durres", locations=LOCS)
    assert p.location_path == "al.durres.durres"
    assert p.leftover == "sunny sea view"
