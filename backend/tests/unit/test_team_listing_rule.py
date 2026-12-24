"""Who in a business may change a listing: managers all of them, an agent only the ones they handle."""

from __future__ import annotations

import uuid

from vendii.modules.listing.domain import member_may_handle

ME, COLLEAGUE = uuid.uuid4(), uuid.uuid4()


def test_managers_handle_everything() -> None:
    for role in ("owner", "admin", "manager"):
        assert member_may_handle(role, COLLEAGUE, ME)
        assert member_may_handle(role, None, ME)


def test_agent_handles_only_their_own() -> None:
    assert member_may_handle("agent", ME, ME)
    assert not member_may_handle("agent", COLLEAGUE, ME)
    assert not member_may_handle("agent", None, ME)
    assert not member_may_handle("agent", None, None)


def test_members_and_strangers_handle_nothing() -> None:
    assert not member_may_handle("member", ME, ME)
    assert not member_may_handle(None, ME, ME)
