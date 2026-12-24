"""Pure rules for the bookings ledger: fees, net amounts and payout dates. No database here."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


def gateway_fee(amount: int, bps: int, fixed: int) -> int:
    """The card gateway's charge on one payment: a share in basis points plus a fixed amount (nothing on 0)."""
    if amount <= 0:
        return 0
    return round(amount * max(0, bps) / 10_000) + max(0, fixed)


def add_business_days(start: date, days: int) -> date:
    """The day `days` working days (Monday to Friday) after `start`."""
    d = start
    left = max(0, days)
    while left > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            left -= 1
    return d


@dataclass(frozen=True)
class Entry:
    status: str            # pending, held, due, owed, cancelled
    booked: int
    refunded: int
    gross: int
    gateway_fee: int
    platform_fee: int
    net: int


def card_entry(*, booked: int, refunded: int, platform_fee: int, bps: int, fixed: int, over: bool) -> Entry:
    """A booking paid by card on VENDII. The gateway charged the whole price when it was paid, so its fee stays
    when part is refunded; a full refund leaves nothing for anyone (VENDII carries that gateway fee)."""
    gross = max(0, booked - refunded)
    if gross == 0:
        return Entry("cancelled", booked, refunded, 0, 0, 0, 0)
    gw = gateway_fee(booked, bps, fixed)
    fee = min(platform_fee, gross)
    return Entry("due" if over else "held", booked, refunded, gross, gw, fee, max(0, gross - gw - fee))


def cash_entry(*, booked: int, platform_fee: int, over: bool) -> Entry:
    """A booking paid in cash to the merchant: no gateway, and VENDII's fee is what the merchant owes."""
    fee = min(platform_fee, booked)
    return Entry("owed" if over else "pending", booked, 0, booked, 0, fee, -fee)
