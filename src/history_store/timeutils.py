"""Timestamp helpers for retention.

History records are dictionaries produced by two different writers.  Both
currently store an ISO-8601 ``timestamp`` string created with
``datetime.now().isoformat()``, but the store must not assume the field
is present or well formed - older files, hand-edited files and records
from future writers all have to be tolerated.

The rule implemented here is deliberately forgiving: a record whose
timestamp is missing or cannot be parsed is treated as if it were written
*now*.  That keeps such a record out of the age-based eviction path and
places it at the newest end of the ordering, so ambiguous data is never
silently deleted by the age rule.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

TIMESTAMP_KEY = "timestamp"

# The clock the whole retention layer reads "now" from.  ``None`` means
# "use the system clock"; a caller can install a fixed clock through the
# public :func:`set_time_source` hook.
_time_source = None


def set_time_source(func):
    """Install the callable used as "now" for age-based retention.

    ``func`` is a zero-argument callable returning a :class:`datetime`.
    Pass ``None`` to restore the real system clock.  This is the one
    supported way to make age pruning deterministic; how an
    implementation wires it internally is up to it.
    """

    global _time_source
    _time_source = func


def _now() -> datetime:
    """Return "now" - the installed time source, or the system clock."""

    if _time_source is not None:
        return _time_source()
    return datetime.now()


def parse_timestamp(value: Any, *, fallback: datetime) -> datetime:
    """Best-effort conversion of ``value`` to a naive :class:`datetime`.

    ``value`` may already be a :class:`datetime`, an ISO-8601 string, or
    something unusable.  ``fallback`` (typically "now") is returned for
    anything that cannot be interpreted.
    """

    if isinstance(value, datetime):
        return _strip_tzinfo(value)

    if isinstance(value, str):
        text = value.strip()
        if text:
            # ``datetime.fromisoformat`` handles the output of
            # ``datetime.now().isoformat()`` on every supported Python.
            try:
                return _strip_tzinfo(datetime.fromisoformat(text))
            except ValueError:
                # Trailing ``Z`` is common in data from other tools.
                if text.endswith("Z"):
                    try:
                        return _strip_tzinfo(
                            datetime.fromisoformat(text[:-1] + "+00:00")
                        )
                    except ValueError:
                        pass

    return fallback


def _strip_tzinfo(moment: datetime) -> datetime:
    """Drop timezone information so all comparisons stay naive.

    The project's writers emit naive local timestamps; normalising any
    aware value to naive keeps subtraction well defined.
    """

    if moment.tzinfo is not None:
        return moment.replace(tzinfo=None)
    return moment


def record_timestamp(record: Mapping[str, Any], *, fallback: datetime) -> datetime:
    """Return the effective timestamp for a single history ``record``."""

    if not isinstance(record, Mapping):
        return fallback
    return parse_timestamp(record.get(TIMESTAMP_KEY), fallback=fallback)


def ensure_timestamp(record: dict, *, now: datetime) -> dict:
    """Return ``record`` guaranteed to carry a usable ``timestamp``.

    If the caller already supplied a timestamp it is left untouched, even
    if it is unparseable; only a missing or empty field is filled in, and
    the value written is ``now`` in ISO-8601 form.  The input dictionary
    is not mutated - a shallow copy is returned when a change is needed.
    """

    if not isinstance(record, dict):
        return record

    current = record.get(TIMESTAMP_KEY)
    if isinstance(current, str) and current.strip():
        return record
    if isinstance(current, datetime):
        return record

    filled = dict(record)
    filled[TIMESTAMP_KEY] = now.isoformat()
    return filled
