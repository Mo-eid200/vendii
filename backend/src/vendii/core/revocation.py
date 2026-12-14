"""Instant sign-out for suspended or deleted users.

Refresh tokens are revoked in the database, but access tokens are stateless and would keep working until
they expire (minutes). A suspension writes `revoked:user:{id}` = the time of revocation into Redis for one
access-token lifetime; every request rejects tokens issued before it. Open sockets are closed at once.
"""

from __future__ import annotations

import time
import uuid

from vendii.core.logging import log


async def revoke_user(user_id: uuid.UUID | str, account_ids: list[str], ttl_s: int, *, keep_new: bool = False) -> None:
    """keep_new: the caller issues a fresh session right after (password reset), so only tokens from before this
    second are cut off — tokens carry whole seconds and the new one is issued in the same second. No sign-out
    message goes to open tabs then: a tab in the same browser would answer it by logging out with the shared
    refresh cookie, which by then holds the new session. Old tokens stop at their next request instead, and
    open sockets close at their next check."""
    from vendii.core.redis import redis
    from vendii.modules.notify.service import push_realtime

    try:
        at = int(time.time()) - (1 if keep_new else 0)
        await redis().set(f"revoked:user:{user_id}", str(at), ex=ttl_s + 60)
        if not keep_new:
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
