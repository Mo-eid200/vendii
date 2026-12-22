"""The price ladder a seller's agent walks down in a listing chat.

The seller sets the asking price, a sealed lowest price, a first drop and a smallest drop. The agent never gives the
whole way at once: each move comes only after the buyer pushes, and each is smaller than the one before, down to the
smallest drop, and the last one lands exactly on the lowest price.

    asking 100, lowest 60, first drop 10, smallest drop 5  ->  90, 85, 80, 75, 70, 65, 60

How fast the drops shrink follows the strategy: firm goes to the smallest drop at once, flexible keeps larger drops for
longer. Every price is rounded to a step that suits the size of the price (no one offers €27,349), never past the
lowest price.

The words around each price are written elsewhere; this module only decides numbers, and the lowest price never leaves
it except as the last rung.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Strategy = Literal["firm", "balanced", "flexible"]

# How much each drop keeps of the one before it, until it reaches the smallest drop.
SHRINK: dict[str, float] = {"firm": 0.5, "balanced": 0.7, "flexible": 0.85}


@dataclass(frozen=True)
class Ladder:
    asking: int  # minor units (cents)
    floor: int
    first_step: int = 0  # 0: a tenth of the room between asking and floor
    min_step: int = 0  # 0: a quarter of the first drop
    strategy: Strategy = "balanced"

    def __post_init__(self) -> None:
        if self.asking <= 0 or self.floor <= 0:
            raise ValueError("prices must be positive")
        if self.floor > self.asking:
            raise ValueError("the lowest price cannot be above the asking price")


def unit(price: int) -> int:
    """The step prices are rounded to, in minor units: €1 under €100, €5 under €1,000, €10 under €5,000, €50 under
    €20,000, €100 under €100,000, €500 under €500,000, €1,000 above."""
    euros = price / 100
    for limit, step in ((100, 1), (1_000, 5), (5_000, 10), (20_000, 50), (100_000, 100), (500_000, 500)):
        if euros < limit:
            return step * 100
    return 1_000 * 100


def steps(ladder: Ladder) -> list[int]:
    """The drops, largest first. Their sum is exactly the room between asking and floor."""
    room = ladder.asking - ladder.floor
    if room <= 0:
        return []
    first = ladder.first_step or max(room // 10, 1)
    smallest = ladder.min_step or max(first // 4, 1)
    smallest = min(smallest, first)
    first = min(first, room)
    r = SHRINK.get(ladder.strategy, SHRINK["balanced"])
    out: list[int] = []
    left = room
    k = 0
    while left > 0 and len(out) < 200:
        step = max(smallest, round(first * (r ** k)))
        step = min(step, left)
        out.append(step)
        left -= step
        k += 1
    return out


def rungs(ladder: Ladder) -> list[int]:
    """Every price the agent may offer, from the asking price down to the floor, rounded and never below the floor.
    Rounding can make two rungs equal; those are merged, so every rung is a real move."""
    prices = [ladder.asking]
    at = ladder.asking
    for s in steps(ladder):
        at -= s
        prices.append(at)
    u = unit(ladder.asking)
    out: list[int] = []
    for i, p in enumerate(prices):
        if i == 0:
            q = p
        elif i == len(prices) - 1:
            q = ladder.floor  # the last rung is the lowest price itself, never rounded past it
        else:
            q = max(ladder.floor, (p + u // 2) // u * u)
        if not out or q < out[-1]:
            out.append(q)
    return out


@dataclass(frozen=True)
class Move:
    price: int  # what the agent offers now
    rung: int  # its place on the ladder (0 = asking)
    last: bool  # nothing lower is left
    meets_buyer: bool  # the buyer's offer is already at or above this price: confirm with the owner, don't go lower


def next_move(ladder: Ladder, current_rung: int, buyer_offer: int | None) -> Move:
    """One step down after the buyer pushed, or no step when the buyer's offer already reaches our price.

    `current_rung` is where the agent stands now (0 = the asking price). A buyer offer at or above the next rung means
    there is nothing to give: the agent holds at the higher of the buyer's offer and the rung, and the owner decides.
    """
    r = rungs(ladder)
    here = max(0, min(current_rung, len(r) - 1))
    if buyer_offer is not None and buyer_offer >= r[here]:
        return Move(price=r[here], rung=here, last=here == len(r) - 1, meets_buyer=True)
    nxt = min(here + 1, len(r) - 1)
    if buyer_offer is not None and buyer_offer >= r[nxt]:
        # The buyer is between two rungs: no need to drop below what they already offered.
        return Move(price=max(buyer_offer, r[nxt]), rung=nxt, last=nxt == len(r) - 1, meets_buyer=True)
    return Move(price=r[nxt], rung=nxt, last=nxt == len(r) - 1, meets_buyer=False)
