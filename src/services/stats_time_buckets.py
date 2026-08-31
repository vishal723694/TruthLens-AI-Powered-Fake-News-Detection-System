"""Timestamp parsing and calendar bucketing for the trend endpoint.

The trend endpoint groups history records into either calendar-day or
calendar-week buckets. Every record carries a ``timestamp`` string that
``HistoryService.save()`` produced with ``datetime.now().isoformat()`` -
that is, a *naive* local-time ISO-8601 string with no offset. This
module owns three concerns:

1. turning that string back into a :class:`datetime.datetime`
   (:func:`parse_timestamp`),
2. deciding which calendar day / week a datetime falls in
   (:func:`day_bucket_start`, :func:`week_bucket_start`), and
3. formatting a bucket key for the JSON response
   (:func:`format_bucket_start`).

Boundary rule, stated once and relied on everywhere:

* A **day** bucket spans ``[00:00:00, 24:00:00)`` of a single calendar
  date. ``2026-03-01T23:59:59`` and ``2026-03-02T00:00:00`` are in
  different day buckets.
* A **week** bucket starts on **Monday** (ISO weekday 1) and runs
  through the following Sunday. Its key is the Monday date. A Sunday and
  the Monday immediately after it are in different week buckets.
* All comparisons use the datetime's wall-clock fields as-is. A
  timezone-aware timestamp (should one ever appear) has its offset
  dropped, not converted, so the wall-clock date is preserved.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterator, Optional

# Re-exported so callers can ``from stats_time_buckets import VALID_TREND_BUCKETS``
# without also importing the errors module.
from .stats_errors import VALID_TREND_BUCKETS  # noqa: F401

BUCKET_DAY = "day"
BUCKET_WEEK = "week"

# ``date.isoformat()`` already yields exactly this; the constant documents
# the contract for readers and tests.
BUCKET_START_FORMAT = "%Y-%m-%d"


def parse_timestamp(value: Any) -> Optional[datetime]:
    """Parse an ISO-8601 ``value`` into a naive datetime, or ``None``.

    Returns ``None`` when ``value`` is missing, not a string, or not a
    valid ISO-8601 datetime. A parsed value that carries a UTC offset is
    made naive by dropping ``tzinfo`` (the wall-clock reading is kept
    unchanged), because record timestamps are defined to be naive
    local-time and the bucketing must not shift a record across a day
    boundary.
    """

    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.replace(tzinfo=None)
    return parsed


def day_bucket_start(moment: datetime) -> date:
    """Return the calendar date ``moment`` falls on."""

    return moment.date()


def week_bucket_start(moment: datetime) -> date:
    """Return the Monday date of the ISO week ``moment`` falls in."""

    day = moment.date()
    return day - timedelta(days=day.weekday())


def bucket_start_for(moment: datetime, bucket: str) -> date:
    """Dispatch to the day or week rule.

    ``bucket`` is assumed to already be one of :data:`VALID_TREND_BUCKETS`;
    validation is the caller's job (see
    ``stats_aggregator.aggregate_trend``).
    """

    if bucket == BUCKET_WEEK:
        return week_bucket_start(moment)
    return day_bucket_start(moment)


def format_bucket_start(day: date) -> str:
    """Render a bucket key as a ``YYYY-MM-DD`` string."""

    return day.isoformat()


def next_bucket_start(day: date, bucket: str) -> date:
    """The bucket key immediately after ``day`` at this granularity.

    One calendar day later for ``day``; seven days later (the next
    Monday) for ``week``.
    """

    return day + timedelta(days=7 if bucket == BUCKET_WEEK else 1)


def iter_bucket_starts(first: date, last: date, bucket: str) -> Iterator[date]:
    """Yield every bucket key from ``first`` through ``last`` inclusive.

    ``first`` and ``last`` are assumed to already be aligned bucket keys
    (a plain date for ``day``; a Monday for ``week``). Used to
    materialise empty buckets for the gap-filled trend response.
    """

    current = first
    while current <= last:
        yield current
        current = next_bucket_start(current, bucket)
