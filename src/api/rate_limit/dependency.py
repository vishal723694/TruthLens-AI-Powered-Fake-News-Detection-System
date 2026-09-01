"""Glue between the limiter and FastAPI.

:func:`user_rate_limit` builds a dependency bound to one route group.  It
resolves in the same chain as the existing authentication dependency -
reusing ``get_current_user_id`` - so it only ever fires for a request
that has already presented a valid access token; an anonymous or
bad-token request fails auth first and is never counted.  On an allowed
request the dependency stashes the returned
:class:`~src.api.rate_limit.limiter.RateLimitStatus` on ``request.state``
for :func:`src.api.rate_limit.middleware.rate_limit_headers_middleware`
to turn into the ``X-RateLimit-*`` headers.

:func:`rate_limit_exception_handler` renders
:class:`RateLimitExceeded` as the 429.  Its body has exactly these keys -
``detail``, ``limit``, ``window_seconds``, ``retry_after``, ``scope`` -
``retry_after`` is echoed in the ``Retry-After`` header, and the same
``X-RateLimit-*`` headers an allowed call would carry are attached with
``X-RateLimit-Remaining`` pinned at zero.
"""

from __future__ import annotations

from typing import Callable

from fastapi import Depends, Request
from fastapi.responses import JSONResponse

from src.auth.deps import get_current_user_id

from .config import GROUPS
from .errors import RateLimitExceeded
from .limiter import check_rate_limit
from .middleware import LIMIT_HEADER, REMAINING_HEADER, RESET_HEADER, STATE_ATTR

RATE_LIMIT_DETAIL = "API rate limit exceeded"


def user_rate_limit(group: str) -> Callable[..., None]:
    """Return a dependency that meters the caller against ``group``.

    ``group`` is one of ``"read"``, ``"write"`` or ``"sensitive"``.  Each
    group has its own sub-limit, and every group also draws on the single
    per-user global ceiling, so heavy use of one group eats the headroom
    the others share.
    """

    if group not in GROUPS:
        raise ValueError("unknown rate-limit group: %r" % (group,))

    def _dependency(request: Request, user_id: str = Depends(get_current_user_id)) -> None:
        status = check_rate_limit(user_id, group)
        setattr(request.state, STATE_ATTR, status)

    return _dependency


async def rate_limit_exception_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Render :class:`RateLimitExceeded` as an HTTP 429 response."""

    return JSONResponse(
        status_code=429,
        content={
            "detail": RATE_LIMIT_DETAIL,
            "limit": exc.limit,
            "window_seconds": exc.window_seconds,
            "retry_after": exc.retry_after,
            "scope": exc.scope,
        },
        headers={
            "Retry-After": str(exc.retry_after),
            LIMIT_HEADER: str(exc.limit),
            REMAINING_HEADER: "0",
            RESET_HEADER: str(exc.retry_after),
        },
    )
