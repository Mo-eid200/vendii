"""Q-pip single sign-on tokens: single use (jti), bound to one workspace (aud), short-lived."""

from __future__ import annotations

import uuid

import jwt
import pytest

from vendii.modules.integrations import qpip

SECRET = "s" * 48
UID = uuid.UUID("11111111-2222-3333-4444-555555555555")


def _token(**kw: object) -> str:
    args: dict[str, object] = {"user_id": UID, "name": "Arta", "email": "arta@example.com", "role": "admin", "lang": "sq"}
    args.update(kw)
    return qpip.sso_token(SECRET, **args)  # type: ignore[arg-type]


def test_every_token_has_its_own_jti() -> None:
    a = jwt.decode(_token(), SECRET, algorithms=["HS256"], options={"verify_aud": False})
    b = jwt.decode(_token(), SECRET, algorithms=["HS256"], options={"verify_aud": False})
    assert a["jti"] and b["jti"] and a["jti"] != b["jti"]


def test_token_is_bound_to_the_workspace() -> None:
    tok = _token(tenant_id="t_abc")
    claims = jwt.decode(tok, SECRET, algorithms=["HS256"], audience="t_abc")
    assert claims["sub"] == f"user:{UID}"
    assert claims["exp"] - claims["iat"] == qpip.SSO_TTL_S
    with pytest.raises(jwt.InvalidAudienceError):
        jwt.decode(tok, SECRET, algorithms=["HS256"], audience="t_other")


def test_without_a_tenant_no_audience_is_set() -> None:
    claims = jwt.decode(_token(), SECRET, algorithms=["HS256"], options={"verify_aud": False})
    assert "aud" not in claims
