from __future__ import annotations

from vendii.core.context import Actor
from vendii.modules.site.flags import enabled


def test_flag_rules():
    assert not enabled("x", False, {}, country="AL", account_id=None)
    assert enabled("x", True, {}, country="AL", account_id=None)
    assert not enabled("x", True, {"countries": ["XK"]}, country="AL", account_id=None)
    assert enabled("x", True, {"countries": ["XK"], "account_ids": ["a1"]}, country="AL", account_id="a1")
    assert not enabled("x", True, {"percent": 50}, country="AL", account_id=None)  # anonymous: no stable bucket
    share = sum(enabled("x", True, {"percent": 30}, country="AL", account_id=f"acc-{i}") for i in range(2000)) / 2000
    assert 0.25 < share < 0.35
    # growing the percentage never turns a user off
    for i in range(200):
        if enabled("x", True, {"percent": 10}, country="AL", account_id=f"u{i}"):
            assert enabled("x", True, {"percent": 60}, country="AL", account_id=f"u{i}")


def test_permission_model():
    owner = Actor(kind="staff", staff_permissions=frozenset({"*"}))
    editor = Actor(kind="staff", staff_permissions=frozenset({"catalog.write", "trust.*"}))
    user = Actor(kind="user")
    assert owner.has_staff("anything.write") and owner.is_staff
    assert editor.has_staff("catalog.read") and editor.has_staff("catalog.write")
    assert editor.has_staff("trust.write") and editor.has_staff("trust.read")
    assert not editor.has_staff("finance.read") and not editor.has_staff("catalog.delete")
    assert not user.is_staff and not user.has_staff("catalog.read")
