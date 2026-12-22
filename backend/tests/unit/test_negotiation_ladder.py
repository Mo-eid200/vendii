"""The seller agent's price ladder: never all at once, smaller drops each time, never below the lowest price."""

from itertools import pairwise

import pytest

from vendii.modules.negotiation.ladder import Ladder, next_move, rungs, steps, unit

EUR = 100  # minor units


def test_mohameds_example_list_100_lowest_60_first_10_then_5() -> None:
    lad = Ladder(asking=100 * EUR, floor=60 * EUR, first_step=10 * EUR, min_step=5 * EUR)
    assert [p // EUR for p in rungs(lad)] == [100, 90, 85, 80, 75, 70, 65, 60]


@pytest.mark.parametrize("strategy", ["firm", "balanced", "flexible"])
def test_every_ladder_ends_on_the_floor_and_only_goes_down(strategy) -> None:
    lad = Ladder(asking=27_500 * EUR, floor=24_750 * EUR, first_step=1_500 * EUR, min_step=500 * EUR, strategy=strategy)
    r = rungs(lad)
    assert r[0] == 27_500 * EUR and r[-1] == 24_750 * EUR
    assert all(a > b for a, b in pairwise(r)), r
    assert sum(steps(lad)) == lad.asking - lad.floor


def test_drops_shrink_faster_when_firm() -> None:
    kw = dict(asking=1_000 * EUR, floor=500 * EUR, first_step=100 * EUR, min_step=20 * EUR)
    firm, flex = steps(Ladder(**kw, strategy="firm")), steps(Ladder(**kw, strategy="flexible"))
    assert firm[1] < flex[1] and firm[0] == flex[0] == 100 * EUR


def test_defaults_when_the_seller_set_no_drops() -> None:
    r = rungs(Ladder(asking=200_000 * EUR, floor=180_000 * EUR))
    assert r[1] == 198_000 * EUR and r[-1] == 180_000 * EUR


def test_prices_are_round_for_their_size() -> None:
    assert unit(50 * EUR) == 1 * EUR and unit(27_500 * EUR) == 100 * EUR and unit(150_000 * EUR) == 500 * EUR
    r = rungs(Ladder(asking=27_500 * EUR, floor=24_000 * EUR, first_step=1_234 * EUR, min_step=333 * EUR))
    assert all(p % (100 * EUR) == 0 for p in r)


def test_one_step_per_push_and_never_below_what_the_buyer_offered() -> None:
    lad = Ladder(asking=100 * EUR, floor=60 * EUR, first_step=10 * EUR, min_step=5 * EUR)
    m = next_move(lad, 0, 70 * EUR)
    assert (m.price, m.rung, m.meets_buyer) == (90 * EUR, 1, False)
    m = next_move(lad, 1, 87 * EUR)  # between 90 and 85: hold at their 87, the owner decides
    assert (m.price, m.meets_buyer) == (87 * EUR, True)
    m = next_move(lad, 1, 95 * EUR)  # already above our price
    assert (m.price, m.rung, m.meets_buyer) == (90 * EUR, 1, True)
    m = next_move(lad, 7, 50 * EUR)  # at the floor: nothing left to give
    assert (m.price, m.last) == (60 * EUR, True)


def test_floor_above_asking_is_refused() -> None:
    with pytest.raises(ValueError):
        Ladder(asking=100, floor=200)
