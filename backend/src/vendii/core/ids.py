"""Identifiers: UUIDv7 (matches core.uuid_v7() in the database) and human-facing codes."""

from __future__ import annotations

import os
import secrets
import time
import uuid

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def uuid7(now_ns: int | None = None) -> uuid.UUID:
    """RFC 9562 UUIDv7 with 12 bits of sub-millisecond precision (method 3).

    Same layout as core.uuid_v7() in migration 0003, so ids generated in the app and in the
    database interleave in time order.
    """
    ns = time.time_ns() if now_ns is None else now_ns
    ms, rem_ns = divmod(ns, 1_000_000)
    sub = rem_ns * 4096 // 1_000_000  # 0..4095
    rand = int.from_bytes(os.urandom(8), "big")
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76
    value |= sub << 64
    value |= 0b10 << 62
    value |= rand & ((1 << 62) - 1)
    return uuid.UUID(int=value)


def uuid7_time_ms(u: uuid.UUID) -> int:
    return u.int >> 80


def random_code(length: int = 8) -> str:
    """Crockford base32 code with no ambiguous letters, e.g. 'RE8K2QXM'."""
    return "".join(secrets.choice(CROCKFORD) for _ in range(length))


def normalize_code(raw: str) -> str:
    """Accept what people type: lower case, O for 0, I/L for 1, hyphens and spaces."""
    table = str.maketrans({"O": "0", "I": "1", "L": "1"})
    return raw.strip().upper().replace("-", "").replace(" ", "").translate(table)
