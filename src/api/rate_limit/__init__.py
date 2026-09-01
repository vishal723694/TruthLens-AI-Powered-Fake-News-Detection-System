"""Per-user, per-group sliding-window rate limiting for the authenticated API.

The token-protected ``/auth`` endpoints had no abuse protection: one
access token could call them as fast as the network allowed.  This
package adds a true sliding-window limiter in front of them.

* The window slides - each check prunes a per-user timestamp log to
  ``(now - window, now]``, so headroom returns gradually as old requests
  age out rather than snapping back on a fixed boundary.
* Requests are sorted into three groups - ``read``, ``write`` and
  ``sensitive`` - each with its own sub-limit, and every group also draws
  on one per-user global ceiling.  A request is refused when either its
  group window or the global window is full.
* Per-user state is mutated under a per-user lock, so concurrent requests
  for the same user can never both pass a limit with room for one.
* Every metered response (allowed or 429) carries ``X-RateLimit-Limit``,
  ``X-RateLimit-Remaining`` and ``X-RateLimit-Reset`` for the binding
  constraint; a 429 also carries ``Retry-After``.

Everything is keyed by the token subject, never the client address, and
all state is in memory.
"""

from __future__ import annotations

from .clock import now, set_time_source
from .config import (
    GROUP_READ,
    GROUP_SENSITIVE,
    GROUP_WRITE,
    GROUPS,
    RATE_LIMIT_GLOBAL_MAX_REQUESTS,
    RATE_LIMIT_GLOBAL_MAX_REQUESTS_ENV,
    RATE_LIMIT_GROUP_MAX_REQUESTS,
    RATE_LIMIT_WINDOW_SECONDS,
    RATE_LIMIT_WINDOW_SECONDS_ENV,
    get_global_max_requests,
    get_group_max_requests,
    get_window_seconds,
    group_max_requests_env,
)
from .dependency import (
    RATE_LIMIT_DETAIL,
    rate_limit_exception_handler,
    user_rate_limit,
)
from .errors import RateLimitExceeded
from .limiter import (
    DEFAULT_GROUP,
    RateLimitStatus,
    check_rate_limit,
    reset_rate_limit_state,
)
from .middleware import (
    LIMIT_HEADER,
    REMAINING_HEADER,
    RESET_HEADER,
    rate_limit_headers_middleware,
)
from .store import SCOPE_GLOBAL, SCOPE_GROUP
from .window import SlidingWindow

__all__ = [
    "now",
    "set_time_source",
    "GROUPS",
    "GROUP_READ",
    "GROUP_WRITE",
    "GROUP_SENSITIVE",
    "DEFAULT_GROUP",
    "RATE_LIMIT_WINDOW_SECONDS",
    "RATE_LIMIT_WINDOW_SECONDS_ENV",
    "RATE_LIMIT_GLOBAL_MAX_REQUESTS",
    "RATE_LIMIT_GLOBAL_MAX_REQUESTS_ENV",
    "RATE_LIMIT_GROUP_MAX_REQUESTS",
    "group_max_requests_env",
    "get_window_seconds",
    "get_global_max_requests",
    "get_group_max_requests",
    "check_rate_limit",
    "reset_rate_limit_state",
    "RateLimitStatus",
    "RateLimitExceeded",
    "SCOPE_GROUP",
    "SCOPE_GLOBAL",
    "SlidingWindow",
    "user_rate_limit",
    "rate_limit_exception_handler",
    "rate_limit_headers_middleware",
    "RATE_LIMIT_DETAIL",
    "LIMIT_HEADER",
    "REMAINING_HEADER",
    "RESET_HEADER",
]
