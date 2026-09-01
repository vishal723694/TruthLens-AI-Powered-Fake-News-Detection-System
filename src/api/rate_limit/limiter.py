"""Public entry point: apply the active policy to one request.

:func:`check_rate_limit` is the single call every consumer uses - the
FastAPI dependency, and any test.  It reads the quotas from
:mod:`src.api.rate_limit.config` (so an environment change is picked up
on the very next request), reads "now" from
:mod:`src.api.rate_limit.clock` (so tests drive the window with a fake
clock instead of sleeping), and hands the work to the process-wide
thread-safe :class:`~src.api.rate_limit.store.RateLimitStore`.

An allowed request returns a :class:`RateLimitStatus` describing the
binding constraint.  A blocked request raises
:class:`~src.api.rate_limit.errors.RateLimitExceeded`.
"""

from __future__ import annotations

from .clock import now as _now
from .config import (
    GROUPS,
    get_global_max_requests,
    get_group_max_requests,
    get_window_seconds,
)
from .errors import RateLimitExceeded
from .store import RateLimitStore

DEFAULT_GROUP = "read"


class RateLimitStatus:
    """Where a caller stands after an accepted request.

    Every field describes the *binding* constraint - whichever of the
    caller's per-group sub-limit and their global ceiling has the least
    room left right now (ties go to the global ceiling):

    ``scope``
        ``"group"`` or ``"global"``.
    ``limit``
        that constraint's ceiling.
    ``remaining``
        requests still available under it this window, floored at zero.
    ``reset_after``
        whole seconds until that constraint's oldest counted request ages
        out and a slot frees (between one and ``window_seconds``).
    """

    __slots__ = ("scope", "limit", "remaining", "reset_after", "window_seconds")

    def __init__(
        self, *, scope: str, limit: int, remaining: int, reset_after: int, window_seconds: int
    ) -> None:
        self.scope = str(scope)
        self.limit = int(limit)
        self.remaining = max(0, int(remaining))
        self.reset_after = int(reset_after)
        self.window_seconds = int(window_seconds)


# One store for the whole process.
_store = RateLimitStore()


def check_rate_limit(user_id: str, group: str = DEFAULT_GROUP) -> RateLimitStatus:
    """Register one request from ``user_id`` against ``group``.

    Raises :class:`RateLimitExceeded` when the per-group sub-limit or the
    global per-user ceiling is already full for this window; otherwise
    records the request against both windows and returns a
    :class:`RateLimitStatus`.
    """

    if group not in GROUPS:
        raise ValueError("unknown rate-limit group: %r" % (group,))

    decision = _store.evaluate(
        user_id,
        group,
        group_limit=get_group_max_requests(group),
        global_limit=get_global_max_requests(),
        window=get_window_seconds(),
        clock=_now,
    )

    if not decision.allowed:
        raise RateLimitExceeded(
            retry_after=decision.retry_after,
            limit=decision.limit,
            window_seconds=decision.window_seconds,
            scope=decision.scope,
        )

    return RateLimitStatus(
        scope=decision.scope,
        limit=decision.limit,
        remaining=decision.remaining,
        reset_after=decision.reset_after,
        window_seconds=decision.window_seconds,
    )


def reset_rate_limit_state() -> None:
    """Clear every user's windows and locks (used to isolate tests)."""

    _store.reset()
