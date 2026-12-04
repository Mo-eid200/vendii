"""Instant sign-out for suspended or deleted users.

Refresh tokens are revoked in the database, but access tokens are stateless and would keep working until
they expire (minutes). A suspension writes `revoked:user:{id}` = the time of revocation into Redis for one
access-token lifetime; every request rejects tokens issued before it. Open sockets are closed at once.
"""

from __future__ import annotations

import time
import uuid

from vendii.core.logging import log


async def revoke_user(user_id: uuid.UUID | str, account_ids: list[str], ttl_s: int) -> None:
    from vendii.core.redis import redis
    from vendii.modules.notify.service import push_realtime

    try:
        await redis().set(f"revoked:user:{user_id}", str(int(time.time())), ex=ttl_s + 60)
        for acc in account_ids:
            await push_realtime(acc, {"type": "session.revoked"})
    except Exception as exc:  # the refresh tokens are already revoked; this only shortens the window
        log.warning(f"revocation_push_failed user_id={user_id} error={exc}")


async def is_revoked(user_id: uuid.UUID, expires_at: int, ttl_s: int) -> bool:
    """True when this token was issued before the user's latest revocation."""
    from vendii.core.redis import redis

    try:
        at = await redis().get(f"revoked:user:{user_id}")
    except Exception:  # Redis down: refresh tokens still stop new sessions; don't take the site down
        return False
    return at is not None and expires_at - ttl_s <= int(at)
