"""Who is acting, on whose behalf, and under which trace. Passed explicitly into services."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Literal

ActorKind = Literal["user", "agent", "system", "staff"]


@dataclass(frozen=True, slots=True)
class Actor:
    kind: ActorKind
    user_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None          # the marketplace account acting
    on_behalf_of_account_id: uuid.UUID | None = None
    staff_permissions: frozenset[str] = field(default_factory=frozenset)
    staff_countries: frozenset[str] | None = None   # None = every country; else the staff member's scope
    mfa: bool = False                                # session passed a second factor
    locale: str = "en"

    @classmethod
    def system(cls) -> Actor:
        return cls(kind="system")

    def has_staff(self, permission: str) -> bool:
        """'*' = everything; '<area>.*' = all of an area; '<area>.write' implies '<area>.read'."""
        p = self.staff_permissions
        if "*" in p or permission in p:
            return True
        area, _, verb = permission.partition(".")
        return f"{area}.*" in p or (verb == "read" and f"{area}.write" in p)

    @property
    def is_staff(self) -> bool:
        return bool(self.staff_permissions)

    def require_user(self) -> uuid.UUID:
        from vendii.core.errors import Unauthenticated

        if self.user_id is None:
            raise Unauthenticated("sign in to do this")
        return self.user_id

    def require_account(self) -> uuid.UUID:
        from vendii.core.errors import Unauthenticated

        if self.account_id is None:
            raise Unauthenticated("sign in to do this")
        return self.account_id


@dataclass(frozen=True, slots=True)
class RequestContext:
    actor: Actor
    trace_id: str
    ip_hash: str | None = None
    user_agent: str | None = None
    country: str = "AL"          # resolved per request: ?country= > X-Country header > default
