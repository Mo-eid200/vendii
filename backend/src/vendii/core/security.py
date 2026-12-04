"""Passwords (Argon2id), access tokens (JWT), opaque refresh tokens, OTPs, HMAC identifiers,
and sealing of negotiation reservation prices (AES-256-GCM)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any

import jwt

ACCESS_AUDIENCE = "vendii-api"


# --- passwords ----------------------------------------------------------------------------------

def _hasher() -> Any:
    from argon2 import PasswordHasher  # imported lazily: optional in pure unit tests

    # OWASP 2024 baseline for Argon2id: m=19 MiB, t=2, p=1.
    return PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)


def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    return str(_hasher().hash(password))


def verify_password(stored_hash: str | None, password: str) -> tuple[bool, str | None]:
    """Returns (ok, new_hash_if_rehash_needed). Constant-ish time even when no hash exists."""
    from argon2.exceptions import InvalidHashError, VerificationError

    ph = _hasher()
    if not stored_hash:
        # Burn comparable CPU so response time does not reveal whether the account exists.
        ph.hash(password)
        return False, None
    try:
        ph.verify(stored_hash, password)
    except (VerificationError, InvalidHashError):
        return False, None
    return True, (ph.hash(password) if ph.check_needs_rehash(stored_hash) else None)


# --- access tokens --------------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: uuid.UUID
    account_id: uuid.UUID
    session_family: uuid.UUID
    staff: tuple[str, ...]
    expires_at: int
    mfa: bool = False


def issue_access_token(
    *,
    secret: str,
    issuer: str,
    ttl_s: int,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    session_family: uuid.UUID,
    staff: tuple[str, ...] = (),
    now: int | None = None,
    mfa: bool = False,
) -> str:
    iat = int(time.time()) if now is None else now
    payload = {
        "iss": issuer,
        "aud": ACCESS_AUDIENCE,
        "sub": str(user_id),
        "acc": str(account_id),
        "sfm": str(session_family),
        "stf": list(staff),
        "mfa": mfa,
        "iat": iat,
        "nbf": iat - 5,
        "exp": iat + ttl_s,
        "jti": secrets.token_urlsafe(8),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_access_token(token: str, *, secret: str, issuer: str, leeway_s: int = 10) -> AccessClaims:
    data = jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        audience=ACCESS_AUDIENCE,
        issuer=issuer,
        leeway=leeway_s,
        options={"require": ["exp", "iat", "sub", "acc", "sfm"]},
    )
    return AccessClaims(
        user_id=uuid.UUID(data["sub"]),
        account_id=uuid.UUID(data["acc"]),
        session_family=uuid.UUID(data["sfm"]),
        staff=tuple(data.get("stf") or ()),
        expires_at=int(data["exp"]),
        mfa=bool(data.get("mfa", False)),
    )


# --- opaque tokens (refresh, iCal export, invites) ------------------------------------------------

def new_opaque_token(nbytes: int = 32) -> tuple[str, str]:
    """Returns (token for the client, sha256 hex for the database)."""
    token = secrets.token_urlsafe(nbytes)
    return token, sha256_hex(token)


def sha256_hex(value: str | bytes) -> str:
    data = value.encode() if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


# --- one-time codes ---------------------------------------------------------------------------------

def new_otp(digits: int = 6) -> str:
    return f"{secrets.randbelow(10**digits):0{digits}d}"


def otp_hash(key: str, challenge_id: uuid.UUID, code: str) -> str:
    """Bound to the challenge id so a leaked table row cannot be replayed on another challenge."""
    return hmac.new(key.encode(), f"{challenge_id}:{code}".encode(), hashlib.sha256).hexdigest()


def otp_matches(key: str, challenge_id: uuid.UUID, code: str, stored: str) -> bool:
    return hmac.compare_digest(otp_hash(key, challenge_id, code), stored)


# --- identifiers for the trust graph ----------------------------------------------------------------

def hmac_id(key: str, value: str) -> str:
    """Stable, non-reversible id for phones, emails, IPs, device fingerprints."""
    return hmac.new(key.encode(), value.strip().lower().encode(), hashlib.sha256).hexdigest()


# --- sealed values (negotiation reservation prices) ------------------------------------------------

def _aesgcm(key_b64: str) -> Any:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = base64.urlsafe_b64decode(key_b64 + "=" * (-len(key_b64) % 4))
    if len(key) != 32:
        raise ValueError("negotiation key must be 32 bytes (urlsafe base64)")
    return AESGCM(key)


SEAL_VERSION = b"\x01"


def seal_amount(key_b64: str, amount: int, *, context: str) -> bytes:
    """Encrypt an integer; `context` (e.g. the mandate id) is authenticated, not stored."""
    nonce = os.urandom(12)
    ct: bytes = _aesgcm(key_b64).encrypt(nonce, str(amount).encode(), context.encode())
    return SEAL_VERSION + nonce + ct


def open_amount(key_b64: str, sealed: bytes, *, context: str) -> int:
    if sealed[:1] != SEAL_VERSION:
        raise ValueError("unknown seal version")
    nonce, ct = sealed[1:13], sealed[13:]
    return int(_aesgcm(key_b64).decrypt(nonce, ct, context.encode()).decode())


def seal_bytes(key_b64: str, data: bytes, *, context: str) -> bytes:
    nonce = os.urandom(12)
    sealed: bytes = SEAL_VERSION + nonce + _aesgcm(key_b64).encrypt(nonce, data, context.encode())
    return sealed


def open_bytes(key_b64: str, sealed: bytes, *, context: str) -> bytes:
    if sealed[:1] != SEAL_VERSION:
        raise ValueError("unknown seal version")
    return bytes(_aesgcm(key_b64).decrypt(sealed[1:13], sealed[13:], context.encode()))


# --- TOTP (RFC 6238) for staff two-factor sign-in ---------------------------------------------------

def new_totp_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode().rstrip("=")


def totp(secret_b32: str, step: int, digits: int = 6) -> str:
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)
    digest = hmac.new(key, step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF) % 10**digits
    return f"{code:0{digits}d}"


def verify_totp(secret_b32: str, code: str, *, now: float | None = None, last_step: int | None = None,
                window: int = 1, period: int = 30) -> int | None:
    """Returns the matched time step, or None. Rejects reuse of a step already accepted (replay)."""
    code = code.strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return None
    current = int((time.time() if now is None else now) // period)
    for step in range(current - window, current + window + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(totp(secret_b32, step), code):
            return step
    return None


def otpauth_uri(secret_b32: str, account: str, issuer: str = "VENDII") -> str:
    from urllib.parse import quote

    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret_b32}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits=6&period=30")


def new_recovery_codes(n: int = 10) -> list[str]:
    alphabet = "23456789abcdefghjkmnpqrstuvwxyz"
    return ["-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(2)) for _ in range(n)]
