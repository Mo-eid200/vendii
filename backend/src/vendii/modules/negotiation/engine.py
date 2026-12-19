"""NegotiationEngine: the only code that ever sees a reservation price in clear.

Time-dependent concession tactic (Faratin, Sierra & Jennings 1998):

    offer(t) = opening + (reservation - opening) * (t / T) ** (1 / beta)

    beta < 1  Boulware  — holds firm, concedes late       ("firm")
    beta = 1  linear                                      ("balanced")
    beta > 1  Conceder  — concedes early                  ("flexible")

t is the round index, T the number of rounds the agent may use. A small deterministic jitter
hides the curve's shape from a counterparty probing it, and the result is always clamped so it
never crosses the reservation price. Decisions:

    request_approval counter-offer is at least as good as what we would offer next: the owner confirms it
                     (an agent never accepts on its own; "accept" stays in the type for old timeline rows)
    counter          make `amount`
    escalate         the gap is small: propose meeting in the middle (`amount`); both humans still confirm the result
    walk_away        out of rounds / past deadline without agreement

Output is a `Decision`, which by construction has no field that could carry the reservation
price — that is the property the tests pin down.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Side = Literal["buyer", "seller"]
Action = Literal["accept", "request_approval", "counter", "escalate", "walk_away"]

STRATEGY_BETA = {"firm": 0.35, "balanced": 1.0, "flexible": 2.5}


@dataclass(frozen=True, slots=True)
class Mandate:
    side: Side
    reservation: int          # buyer: max they pay; seller: min they accept (minor units)
    opening: int              # first offer
    beta: float = 1.0
    min_step: int = 0
    jitter_bps: int = 150
    near_deal_gap_bps: int = 300
    rounding: int = 100       # round offers to whole units of this many minor units (100 = 1.00)

    def __post_init__(self) -> None:
        if self.reservation <= 0 or self.opening <= 0:
            raise ValueError("amounts must be positive")
        if self.side == "buyer" and self.opening > self.reservation:
            raise ValueError("a buyer cannot open above their maximum")
        if self.side == "seller" and self.opening < self.reservation:
            raise ValueError("a seller cannot open below their minimum")
        if not 0.05 <= self.beta <= 20:
            raise ValueError("beta out of range")


@dataclass(frozen=True, slots=True)
class State:
    round: int                          # rounds already played by this side (0 before first offer)
    max_rounds: int
    last_own_offer: int | None
    counterpart_offer: int | None       # latest offer from the other side, if any
    deadline: datetime | None = None
    now: datetime | None = None
    seed: str = ""                      # negotiation id; makes jitter reproducible


@dataclass(frozen=True, slots=True)
class Decision:
    action: Action
    amount: int | None = None
    reason: str = ""


def _better_or_equal(side: Side, a: int, b: int) -> bool:
    """Is price a at least as good as b for this side?"""
    return a <= b if side == "buyer" else a >= b


def _jitter(seed: str, rnd: int, bps: int) -> float:
    if bps <= 0:
        return 0.0
    h = hashlib.sha256(f"{seed}:{rnd}".encode()).digest()
    unit = int.from_bytes(h[:8], "big") / 2**64          # [0, 1)
    return (unit * 2 - 1) * bps / 10_000                  # ±bps


def target_offer(m: Mandate, rnd: int, total_rounds: int, seed: str = "") -> int:
    """Offer for round `rnd` (1-based) out of `total_rounds`."""
    t = min(max(rnd, 1), total_rounds) / total_rounds
    if rnd <= 1:
        raw = float(m.opening)
    elif rnd >= total_rounds:
        raw = float(m.reservation)  # last round: no jitter, or the agent could never reach its limit
    else:
        raw = m.opening + (m.reservation - m.opening) * t ** (1 / m.beta)
        raw *= 1 + _jitter(seed, rnd, m.jitter_bps)
    # round toward our own interest, then clamp inside [opening, reservation]
    step = max(m.rounding, 1)
    amount = math.floor(raw / step) * step if m.side == "buyer" else math.ceil(raw / step) * step
    lo, hi = sorted((m.opening, m.reservation))
    return int(min(max(amount, lo), hi))


def decide(m: Mandate, s: State) -> Decision:
    out_of_time = s.deadline is not None and s.now is not None and s.now >= s.deadline
    next_round = s.round + 1
    if out_of_time or next_round > s.max_rounds:
        if s.counterpart_offer is not None and _better_or_equal(m.side, s.counterpart_offer, m.reservation):
            return _accept(m, s.counterpart_offer, "final round: counter-offer is within mandate")
        return Decision("walk_away", reason="deadline" if out_of_time else "max_rounds")

    proposal = target_offer(m, next_round, s.max_rounds, s.seed)
    # Never go backwards, and concede at least min_step when we do move.
    if s.last_own_offer is not None:
        if m.side == "buyer":
            proposal = max(proposal, s.last_own_offer)
            if proposal > s.last_own_offer:
                proposal = max(proposal, min(s.last_own_offer + m.min_step, m.reservation))
        else:
            proposal = min(proposal, s.last_own_offer)
            if proposal < s.last_own_offer:
                proposal = min(proposal, max(s.last_own_offer - m.min_step, m.reservation))

    if s.counterpart_offer is not None:
        their = s.counterpart_offer
        if _better_or_equal(m.side, their, proposal):
            return _accept(m, their, "counter-offer meets our next offer")
        if _better_or_equal(m.side, their, m.reservation):
            gap = abs(their - proposal)
            if gap * 10_000 <= m.near_deal_gap_bps * max(proposal, 1):
                # Close enough: offer to meet in the middle. Built only from the two visible prices, never the limit.
                step = max(m.rounding, 1)
                mid = (their + proposal) / 2
                mid_r = math.floor(mid / step) * step if m.side == "buyer" else math.ceil(mid / step) * step
                lo, hi = sorted((their, proposal))
                return Decision("escalate", amount=int(min(max(mid_r, lo), hi)), reason="near deal: split the difference")
    return Decision("counter", amount=proposal)


def _accept(m: Mandate, amount: int, reason: str) -> Decision:
    # The person who set the agent always says the final yes (VENDII's rule), so this is a request, never a deal.
    return Decision("request_approval", amount=amount, reason=reason)


def nice_step(amount: int) -> int:
    """Round offers like a person would: €1 under €1k, €10 under €10k, €100 under €100k, then €500 (minor units)."""
    if amount < 100_000:
        return 100
    if amount < 1_000_000:
        return 1_000
    if amount < 10_000_000:
        return 10_000
    return 50_000


def beta_for(strategy: str, custom: float | None = None) -> float:
    if strategy == "custom":
        if custom is None:
            raise ValueError("custom strategy needs beta")
        return custom
    return STRATEGY_BETA[strategy]
