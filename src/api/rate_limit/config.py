"""Tunable quotas for the per-user API rate limiter.

The policy has three moving parts, each with a built-in default that an
environment variable of the same shape can override:

``RATE_LIMIT_WINDOW_SECONDS``
    Length of the rolling window every counter measures against, in
    seconds.  Default ``60``.

``RATE_LIMIT_GLOBAL_MAX_REQUESTS``
    How many requests one authenticated user may make across *all*
    rate-limited routes combined inside a single window.  Default ``40``.

``RATE_LIMIT_<GROUP>_MAX_REQUESTS``
    A per-group sub-limit.  ``<GROUP>`` is one of ``READ``, ``WRITE`` or
    ``SENSITIVE``.  Defaults ``30`` / ``10`` / ``3``.

The environment is read on every request so a long-running process picks
up a change without a restart.  An override is honoured only when it is a
base-10 integer greater than or equal to one; anything else - a missing
variable, an empty or blank string, ``0``, a negative number, a float
literal, plain text - is ignored and the built-in default applies.
"""

from __future__ import annotations

import os
from typing import Dict

# Built-in defaults.  Public: a caller may import them to discover the
# fallback numbers without touching the environment.
RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_GLOBAL_MAX_REQUESTS = 40

# The three route groups and their default sub-limits.
GROUP_READ = "read"
GROUP_WRITE = "write"
GROUP_SENSITIVE = "sensitive"
GROUPS = (GROUP_READ, GROUP_WRITE, GROUP_SENSITIVE)

RATE_LIMIT_GROUP_MAX_REQUESTS: Dict[str, int] = {
    GROUP_READ: 30,
    GROUP_WRITE: 10,
    GROUP_SENSITIVE: 3,
}

# Environment variable names.
RATE_LIMIT_WINDOW_SECONDS_ENV = "RATE_LIMIT_WINDOW_SECONDS"
RATE_LIMIT_GLOBAL_MAX_REQUESTS_ENV = "RATE_LIMIT_GLOBAL_MAX_REQUESTS"


def group_max_requests_env(group: str) -> str:
    """The env var name that overrides ``group``'s sub-limit."""

    return "RATE_LIMIT_%s_MAX_REQUESTS" % group.upper()


def _positive_int_from_env(name: str, default: int) -> int:
    """Return a whole number of at least one from ``os.environ[name]``.

    Every failure mode - unset, blank, non-numeric, a float string, zero
    or negative - collapses to ``default``.
    """

    raw = os.environ.get(name)
    if raw is None:
        return default

    raw = raw.strip()
    if not raw:
        return default

    try:
        value = int(raw, 10)
    except (TypeError, ValueError):
        return default

    if value < 1:
        return default

    return value


def get_window_seconds() -> int:
    """Resolve the active window length in seconds (override or default)."""

    return _positive_int_from_env(RATE_LIMIT_WINDOW_SECONDS_ENV, RATE_LIMIT_WINDOW_SECONDS)


def get_global_max_requests() -> int:
    """Resolve the active per-user global ceiling (override or default)."""

    return _positive_int_from_env(
        RATE_LIMIT_GLOBAL_MAX_REQUESTS_ENV, RATE_LIMIT_GLOBAL_MAX_REQUESTS
    )


def get_group_max_requests(group: str) -> int:
    """Resolve the active sub-limit for ``group`` (override or default)."""

    try:
        default = RATE_LIMIT_GROUP_MAX_REQUESTS[group]
    except KeyError:
        raise ValueError("unknown rate-limit group: %r" % (group,))
    return _positive_int_from_env(group_max_requests_env(group), default)
