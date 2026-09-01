"""HTTP middleware that advertises each caller's rate-limit standing.

The metering decision is made in the route dependency
(:func:`src.api.rate_limit.dependency.user_rate_limit`).  When a request
is allowed the dependency leaves a
:class:`~src.api.rate_limit.limiter.RateLimitStatus` on ``request.state``;
this middleware runs after the route and, if that value is present,
copies the *binding* constraint onto the outgoing response as three
headers:

``X-RateLimit-Limit``
    the binding ceiling (per-group sub-limit or global, whichever bound),
``X-RateLimit-Remaining``
    requests still available under it this window (never negative),
``X-RateLimit-Reset``
    whole seconds until that constraint's oldest counted request ages out.

Responses that were never metered - the public routes, anything that
failed authentication - carry none of these headers.  The 429 response
is built with its own copy of the headers by the exception handler,
because a rejected request never reaches ``request.state``.
"""

from __future__ import annotations

from starlette.requests import Request

LIMIT_HEADER = "X-RateLimit-Limit"
REMAINING_HEADER = "X-RateLimit-Remaining"
RESET_HEADER = "X-RateLimit-Reset"

STATE_ATTR = "rate_limit"


async def rate_limit_headers_middleware(request: Request, call_next):
    """Attach the ``X-RateLimit-*`` headers to any metered response."""

    response = await call_next(request)
    status = getattr(request.state, STATE_ATTR, None)
    if status is not None:
        response.headers[LIMIT_HEADER] = str(status.limit)
        response.headers[REMAINING_HEADER] = str(status.remaining)
        response.headers[RESET_HEADER] = str(status.reset_after)
    return response
