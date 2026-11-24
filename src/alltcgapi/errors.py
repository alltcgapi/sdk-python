"""The error hierarchy.

Subclasses rather than one type with a ``code`` field, for a practical reason: whoever integrates
writes ``except RateLimitedError:``, and with a single type they would have to compare strings, which
means rewriting by hand the taxonomy we already know, getting the names wrong.

Three errors look alike and are handled in opposite ways:

- ``RateLimitedError`` (429 ``RATE_LIMITED``, ``CONCURRENCY_LIMIT``) passes by waiting ``Retry-After``:
  the client retries it on its own.
- ``QuotaExceededError`` (429 ``QUOTA_EXCEEDED``) does not pass by waiting a few seconds: its
  ``Retry-After`` points to midnight UTC or to the renewal. The client never retries it.
- ``TrialExpiredError`` (403 ``TRIAL_EXPIRED``) never passes: trial credits do not come back, a plan is
  needed. The client never retries it.
"""

from __future__ import annotations

import sys
from typing import Any, TypedDict

if sys.version_info >= (3, 11):
    from typing import NotRequired
else:  # pragma: no cover
    from typing_extensions import NotRequired


class ApiErrorBody(TypedDict):
    code: str
    message: str
    details: NotRequired[dict[str, Any]]
    request_id: NotRequired[str]


class AllTcgApiError(Exception):
    """Base of every error the API answered with. Carries the stable ``code`` and the ``request_id``."""

    def __init__(self, status: int, body: ApiErrorBody) -> None:
        super().__init__(f"{body['code']}: {body['message']}")
        #: Stable code of the taxonomy, e.g. ``CARD_NOT_FOUND``. Branch on this, not on the message.
        self.code: str = body["code"]
        self.status: int = status
        self.message: str = body["message"]
        #: Set whenever the response came from the API: the one thing support can look up in the logs.
        self.request_id: str | None = body.get("request_id")
        self.details: dict[str, Any] | None = body.get("details")

    @property
    def param(self) -> str | None:
        """``details.param``: the parameter the API refused, when it names one."""
        value = (self.details or {}).get("param")
        return value if isinstance(value, str) else None


class AuthenticationError(AllTcgApiError):
    """401: the key is missing, malformed, revoked or expired."""


class PermissionDeniedError(AllTcgApiError):
    """403: the key is valid but may not do this (``INSUFFICIENT_SCOPE``)."""


class TrialExpiredError(PermissionDeniedError):
    """403 ``TRIAL_EXPIRED``: the 800 trial credits are used up and do not renew. Waiting and retrying do
    not help; a plan does (``client.plans()``, or ``details["plans"]``)."""


class NotFoundError(AllTcgApiError):
    """404, or any code ending in ``_NOT_FOUND``. Not a network error: never retried."""


class InvalidRequestError(AllTcgApiError):
    """400: the request is wrong: an unknown parameter, a repeated one, a value outside its vocabulary."""


class RateLimitedError(AllTcgApiError):
    """429 ``RATE_LIMITED`` or ``CONCURRENCY_LIMIT``: passes by waiting."""

    def __init__(self, status: int, body: ApiErrorBody, retry_after: int | None = None) -> None:
        super().__init__(status, body)
        #: Seconds to wait, from the ``Retry-After`` header, when there was one.
        self.retry_after = retry_after


class QuotaExceededError(AllTcgApiError):
    """429 ``QUOTA_EXCEEDED``: daily cap reached or period credits used up. Never retried."""


class ServerError(AllTcgApiError):
    """5xx, including 503 ``METER_UNAVAILABLE``, which is transient and retried."""


class ApiConnectionError(Exception):
    """The request got no answer: DNS, TLS, socket."""

    def __init__(self, message: str, cause: BaseException | None = None) -> None:
        super().__init__(message)
        self.cause = cause


class ApiTimeoutError(ApiConnectionError):
    """The request was abandoned by the client after ``timeout`` seconds."""

    def __init__(self, timeout: float, cause: BaseException | None = None) -> None:
        super().__init__(f"Request timed out after {timeout}s", cause)
        self.timeout = timeout


def to_api_error(status: int, body: ApiErrorBody, retry_after: int | None = None) -> AllTcgApiError:
    """From the error body to the right class.

    The ``code`` is checked BEFORE the status: the status says the family, the code says the case,
    and the case that matters most (rate versus quota) shares the same status.
    """
    code = body["code"]
    if code == "QUOTA_EXCEEDED":
        return QuotaExceededError(status, body)
    if code == "TRIAL_EXPIRED":
        return TrialExpiredError(status, body)
    if status == 429:
        return RateLimitedError(status, body, retry_after)
    if status == 401:
        return AuthenticationError(status, body)
    if status == 403:
        return PermissionDeniedError(status, body)
    if status == 404 or code.endswith("_NOT_FOUND"):
        return NotFoundError(status, body)
    if status >= 500:
        return ServerError(status, body)
    if status >= 400:
        return InvalidRequestError(status, body)
    return AllTcgApiError(status, body)
