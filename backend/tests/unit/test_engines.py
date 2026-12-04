from __future__ import annotations

import itertools
import json
import re
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from vendii.core.errors import Forbidden, InvalidTransition
from vendii.modules.deal.workflow import Workflow, WorkflowDefinitionError
from vendii.modules.negotiation.engine import Decision, Mandate, State, decide, target_offer

SEED = Path(__file__).parents[2] / "migrations" / "sql" / "0004_reference_data.sql"


def seeded_workflows() -> dict[str, dict]:
    text = SEED.read_text()
    found = re.findall(r"\('(\w+)', (\d+), true, \$\$(\{.*?\})\$\$::jsonb\)", text, flags=re.S)
    return {key: json.loads(body) for key, _, body in found}


# --- workflows -----------------------------------------------------------------------------------

def test_every_seeded_workflow_is_valid():
    wfs = seeded_workflows()
    assert set(wfs) == {"real_estate_sale", "real_estate_rent_long", "short_term_stay", "vehicle_sale"}
    for key, definition in wfs.items():
        Workflow.from_definition(key, 1, definition)


def vehicle() -> Workflow:
    return Workflow.from_definition("vehicle_sale", 1, seeded_workflows()["vehicle_sale"])


def test_happy_path_vehicle_sale():
    wf = vehicle()
    s = wf.fire(state="agreed", event="schedule_inspection", role="buyer").to_state
    s = wf.fire(state=s, event="inspection_passed", role="buyer").to_state
    s = wf.fire(state=s, event="payment_confirmed", role="system").to_state
    step = wf.fire(state=s, event="ownership_transferred", role="seller",
                   guards={"registration_document_uploaded": lambda: True})
    assert step.to_state == "completed" and step.terminal


def test_guards_roles_and_terminal_states():
    wf = vehicle()
    with pytest.raises(InvalidTransition, match="needs 'registration_document_uploaded'"):
        wf.fire(state="handover", event="ownership_transferred", role="seller",
                guards={"registration_document_uploaded": lambda: False})
    with pytest.raises(Forbidden):
        wf.fire(state="inspection", event="inspection_passed", role="seller")
    with pytest.raises(InvalidTransition):
        wf.fire(state="completed", event="cancel", role="buyer")  # '*' never leaves a terminal state
    assert wf.fire(state="handover", event="cancel", role="platform").to_state == "cancelled"


def test_available_events_per_role():
    wf = vehicle()
    assert set(wf.available("agreed", "buyer")) == {"schedule_inspection", "skip_inspection", "cancel", "open_dispute"}
    assert wf.available("completed", "buyer") == []


def test_broken_definitions_are_rejected():
    with pytest.raises(WorkflowDefinitionError, match="unreachable"):
        Workflow.from_definition("x", 1, {"initial": "a", "states": ["a", "b", "orphan"], "terminal": ["b"],
                                          "transitions": [{"from": "a", "to": "b", "event": "go", "actor": ["buyer"]}]})
    with pytest.raises(WorkflowDefinitionError, match="ambiguous"):
        Workflow.from_definition("x", 1, {"initial": "a", "states": ["a", "b"], "terminal": [],
                                          "transitions": [{"from": "a", "to": "b", "event": "go", "actor": ["s"]},
                                                          {"from": "a", "to": "a", "event": "go", "actor": ["s"]}]})


# --- negotiation ---------------------------------------------------------------------------------

BUYER = Mandate(side="buyer", reservation=150_000_00, opening=120_000_00, beta=1.0, jitter_bps=150, min_step=500_00)
SELLER = Mandate(side="seller", reservation=140_000_00, opening=165_000_00, beta=0.35, jitter_bps=150)


def test_offers_start_at_opening_end_at_reservation_and_never_cross_it():
    for m in (BUYER, SELLER):
        offers = [target_offer(m, r, 12, seed="neg-1") for r in range(1, 13)]
        assert offers[0] == m.opening
        assert offers[-1] == m.reservation
        if m.side == "buyer":
            assert all(o <= m.reservation for o in offers)
        else:
            assert all(o >= m.reservation for o in offers)


def test_agent_offers_through_decide_never_go_backwards():
    for m in (BUYER, SELLER):
        last, seen = None, []
        for rnd in range(12):
            d = decide(m, State(rnd, 12, last, None, seed="mono"))
            assert d.action == "counter"
            seen.append(d.amount)
            last = d.amount
        pairs = list(itertools.pairwise(seen))
        assert all(b >= a for a, b in pairs) if m.side == "buyer" else all(b <= a for a, b in pairs)
        assert seen[-1] == m.reservation


def test_boulware_concedes_later_than_conceder():
    firm = Mandate(side="seller", reservation=100_00, opening=200_00, beta=0.35, jitter_bps=0, rounding=1)
    flex = Mandate(side="seller", reservation=100_00, opening=200_00, beta=2.5, jitter_bps=0, rounding=1)
    assert target_offer(firm, 6, 12) > target_offer(flex, 6, 12)


def test_jitter_is_deterministic_per_negotiation():
    assert target_offer(BUYER, 5, 12, "neg-1") == target_offer(BUYER, 5, 12, "neg-1")
    assert {target_offer(BUYER, 5, 12, f"neg-{i}") for i in range(20)} != {target_offer(BUYER, 5, 12, "neg-1")}


def test_full_agent_vs_agent_negotiation_reaches_a_deal_inside_the_zopa():
    buyer = Mandate(side="buyer", reservation=150_000_00, opening=120_000_00, beta=1.0, auto_accept=True,
                    near_deal_gap_bps=0)
    seller = Mandate(side="seller", reservation=140_000_00, opening=165_000_00, beta=1.0, auto_accept=True,
                     near_deal_gap_bps=0)
    b_last = s_last = None
    for rnd in range(12):
        d = decide(buyer, State(rnd, 12, b_last, s_last, seed="n"))
        if d.action == "accept":
            deal = d.amount
            break
        b_last = d.amount
        d = decide(seller, State(rnd, 12, s_last, b_last, seed="n"))
        if d.action == "accept":
            deal = d.amount
            break
        s_last = d.amount
    else:
        pytest.fail("no agreement although the zones overlap")
    assert 140_000_00 <= deal <= 150_000_00


def test_no_zopa_walks_away():
    buyer = Mandate(side="buyer", reservation=100_00, opening=80_00)
    d = decide(buyer, State(round=12, max_rounds=12, last_own_offer=100_00, counterpart_offer=130_00))
    assert d.action == "walk_away" and d.reason == "max_rounds"


def test_deadline_and_approval():
    now = datetime(2027, 1, 1, tzinfo=UTC)
    d = decide(BUYER, State(1, 12, 120_000_00, 160_000_00, deadline=now - timedelta(seconds=1), now=now))
    assert d.action == "walk_away" and d.reason == "deadline"
    d = decide(BUYER, State(3, 12, 130_000_00, 125_000_00))
    assert d.action == "request_approval" and d.amount == 125_000_00  # auto_accept is off by default


def test_near_deal_escalates_to_humans():
    m = Mandate(side="buyer", reservation=150_000_00, opening=120_000_00, near_deal_gap_bps=500, jitter_bps=0)
    d = decide(m, State(5, 12, 135_000_00, 141_000_00, seed="x"))
    assert d.action == "escalate"
    assert d.amount is not None and 135_000_00 <= d.amount <= 141_000_00 and d.amount % 100 == 0


def test_decision_cannot_carry_the_reservation():
    assert {f.name for f in fields(Decision)} == {"action", "amount", "reason"}
    for rnd in range(0, 11):
        d = decide(BUYER, State(rnd, 12, None, 999_999_99, seed="leak"))
        assert d.amount != BUYER.reservation or rnd == 10, "reservation leaked before the final round"


def test_bad_mandates_rejected():
    with pytest.raises(ValueError):
        Mandate(side="buyer", reservation=100, opening=200)
    with pytest.raises(ValueError):
        Mandate(side="seller", reservation=200, opening=100)
