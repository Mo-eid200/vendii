"""Two handlers on the same method and path: only the first one registered ever runs. This happened once (/agent for
both the negotiation agent and the colleague handling a listing), so every route of every module is checked."""

from __future__ import annotations

import importlib
import pkgutil
from collections import Counter

from fastapi import APIRouter
from fastapi.routing import APIRoute

import vendii.modules


def _routes() -> list[tuple[str, str, str]]:
    out = []
    for mod in pkgutil.walk_packages(vendii.modules.__path__, "vendii.modules."):
        if not mod.name.endswith((".router", ".pricing")):
            continue
        router = getattr(importlib.import_module(mod.name), "router", None)
        if isinstance(router, APIRouter):
            out += [(m, r.path, mod.name) for r in router.routes if isinstance(r, APIRoute) for m in r.methods]
    return out


def test_no_two_handlers_share_a_method_and_path():
    seen = Counter((m, p) for m, p, _ in _routes())
    assert [k for k, n in seen.items() if n > 1] == []


def test_assignee_and_negotiation_agent_are_apart():
    owner = {(m, p): mod for m, p, mod in _routes()}
    assert owner[("PUT", "/v1/listings/{listing_id}/agent")] == "vendii.modules.negotiation.router"
    assert owner[("PUT", "/v1/listings/{listing_id}/assignee")] == "vendii.modules.listing.router"
