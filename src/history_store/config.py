"""Retention limits for the shared history store.

Two independent limits are applied to ``history/predictions.json`` on
every write:

``MAX_HISTORY_RECORDS``
    The largest number of records the file may contain.  Default ``500``.

``MAX_HISTORY_AGE_DAYS``
    Records strictly older than this many days (measured from the moment
    of the write) are discarded.  Default ``90``.

Each limit can be overridden with an environment variable of the same
name.  The environment is consulted on *every* write so a long-running
process picks up changes without a restart.  An override that is unset,
blank, not a base-10 integer, or not strictly positive is ignored and the
built-in default is used instead.
"""

from __future__ import annotations

import os

# Built-in defaults.  These names are part of the module's public surface;
# callers may import them directly to learn the fallback values.
MAX_HISTORY_RECORDS = 500
MAX_HISTORY_AGE_DAYS = 90

# Environment variable names, kept identical to the constants above.
MAX_HISTORY_RECORDS_ENV = "MAX_HISTORY_RECORDS"
MAX_HISTORY_AGE_DAYS_ENV = "MAX_HISTORY_AGE_DAYS"


def _positive_int_from_env(name: str, default: int) -> int:
    """Return a strictly positive integer from ``os.environ[name]``.

    Any problem with the value - missing, blank, non-numeric, zero or
    negative - results in ``default`` being returned.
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

    if value <= 0:
        return default

    return value


def get_max_history_records() -> int:
    """Resolve the active record cap (environment override or default)."""

    return _positive_int_from_env(MAX_HISTORY_RECORDS_ENV, MAX_HISTORY_RECORDS)


def get_max_history_age_days() -> int:
    """Resolve the active age cap in days (environment override or default)."""

    return _positive_int_from_env(MAX_HISTORY_AGE_DAYS_ENV, MAX_HISTORY_AGE_DAYS)
