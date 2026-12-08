"""Domain errors. Services raise these; the API layer maps them to RFC 9457 problem responses."""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    status: int = 400
    code: str = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}

    def to_problem(self, instance: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {
            "type": f"https://errors.vendii.net/{self.code}",
            "title": self.message,
            "status": self.status,
            "code": self.code,
        }
        if instance:
            body["instance"] = instance
        if self.details:
            body["details"] = self.details
        return body


class ValidationFailed(DomainError):
    status, code = 422, "validation_failed"


class NotFound(DomainError):
    status, code = 404, "not_found"


class Unauthenticated(DomainError):
    status, code = 401, "unauthenticated"


class Forbidden(DomainError):
    status, code = 403, "forbidden"


class Conflict(DomainError):
    status, code = 409, "conflict"


class RateLimited(DomainError):
    status, code = 429, "rate_limited"


class InvalidTransition(Conflict):
    code = "invalid_transition"


class NotAvailable(DomainError):
    """A capability that is switched off or not configured in this deployment."""
    status, code = 501, "not_available"


class UpstreamFailed(DomainError):
    status, code = 502, "upstream_failed"


class QuotaExceeded(DomainError):
    """The plan's monthly allowance for this is used up; the client offers an upgrade."""
    status, code = 402, "quota_exceeded"
