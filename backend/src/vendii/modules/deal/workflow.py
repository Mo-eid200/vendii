"""Workflow engine: deal state machines stored as data (catalog.workflow_definitions).

    wf = Workflow.from_definition("vehicle_sale", 1, row["definition"])
    step = wf.fire(state="agreed", event="schedule_inspection", role="buyer", guards=ctx_guards)

A transition is chosen by (current state, event). "from": "*" matches any non-terminal state.
Guards are named predicates supplied by the caller (e.g. "agreement_fully_signed"), so business
checks live in code while the shape of the process lives in data that staff can version.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from vendii.core.errors import Forbidden, InvalidTransition

Guard = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class Transition:
    source: str
    target: str
    event: str
    actors: tuple[str, ...]
    guard: str | None = None


@dataclass(frozen=True, slots=True)
class Step:
    from_state: str
    to_state: str
    event: str
    terminal: bool


class WorkflowDefinitionError(ValueError):
    pass


@dataclass(frozen=True)
class Workflow:
    key: str
    version: int
    initial: str
    states: frozenset[str]
    terminal: frozenset[str]
    transitions: tuple[Transition, ...]

    @classmethod
    def from_definition(cls, key: str, version: int, definition: Mapping[str, Any]) -> Workflow:
        states = frozenset(definition.get("states", []))
        initial = definition.get("initial", "")
        terminal = frozenset(definition.get("terminal", []))
        transitions = tuple(
            Transition(
                source=t["from"],
                target=t["to"],
                event=t["event"],
                actors=tuple(t.get("actor", [])),
                guard=t.get("guard"),
            )
            for t in definition.get("transitions", [])
        )
        wf = cls(key, version, initial, states, terminal, transitions)
        wf.check()
        return wf

    def check(self) -> None:
        problems: list[str] = []
        if self.initial not in self.states:
            problems.append(f"initial state {self.initial!r} is not declared")
        if not self.terminal <= self.states:
            problems.append(f"terminal states not declared: {sorted(self.terminal - self.states)}")
        seen: set[tuple[str, str]] = set()
        for t in self.transitions:
            if t.source != "*" and t.source not in self.states:
                problems.append(f"{t.event}: unknown source {t.source!r}")
            if t.target not in self.states:
                problems.append(f"{t.event}: unknown target {t.target!r}")
            if t.source in self.terminal:
                problems.append(f"{t.event}: leaves terminal state {t.source!r}")
            if not t.actors:
                problems.append(f"{t.event}: no actor may fire it")
            if (t.source, t.event) in seen:
                problems.append(f"ambiguous: two transitions for ({t.source}, {t.event})")
            seen.add((t.source, t.event))
        reachable = self._reachable()
        unreachable = self.states - reachable
        if unreachable:
            problems.append(f"unreachable states: {sorted(unreachable)}")
        if problems:
            raise WorkflowDefinitionError(f"workflow {self.key} v{self.version}: " + "; ".join(problems))

    def _reachable(self) -> set[str]:
        seen = {self.initial}
        frontier = [self.initial]
        while frontier:
            s = frontier.pop()
            for t in self.transitions:
                if (t.source == s or (t.source == "*" and s not in self.terminal)) and t.target not in seen:
                    seen.add(t.target)
                    frontier.append(t.target)
        return seen

    def _match(self, state: str, event: str) -> Transition | None:
        exact = next((t for t in self.transitions if t.source == state and t.event == event), None)
        if exact:
            return exact
        if state in self.terminal:
            return None
        return next((t for t in self.transitions if t.source == "*" and t.event == event and t.target != state), None)

    def available(self, state: str, role: str) -> list[str]:
        events = []
        for t in self.transitions:
            if self._match(state, t.event) is t and role in t.actors and t.event not in events:
                events.append(t.event)
        return events

    def fire(self, *, state: str, event: str, role: str, guards: Mapping[str, Guard] | None = None) -> Step:
        if state not in self.states:
            raise InvalidTransition(f"unknown state {state!r}")
        t = self._match(state, event)
        if t is None:
            raise InvalidTransition(
                f"'{event}' is not possible from '{state}'",
                details={"state": state, "event": event},
            )
        if role not in t.actors:
            raise Forbidden(f"a {role} cannot '{event}'", code="role_not_allowed",
                            details={"allowed": list(t.actors)})
        if t.guard:
            check = (guards or {}).get(t.guard)
            if check is None:
                raise InvalidTransition(f"guard '{t.guard}' is not available", code="guard_missing")
            if not check():
                raise InvalidTransition(f"'{event}' needs '{t.guard}' first", code="guard_failed",
                                        details={"guard": t.guard})
        return Step(state, t.target, event, t.target in self.terminal)


def validate_all(definitions: Sequence[tuple[str, int, Mapping[str, Any]]]) -> list[str]:
    errors = []
    for key, version, definition in definitions:
        try:
            Workflow.from_definition(key, version, definition)
        except WorkflowDefinitionError as exc:
            errors.append(str(exc))
    return errors
