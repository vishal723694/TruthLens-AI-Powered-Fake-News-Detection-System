"""The retention algorithm shared by every history writer.

``prune_records`` is a pure function: given the full list of records that
would otherwise be persisted, it returns the list that should actually be
written.  It performs no I/O so it can be unit tested in isolation and
reused from anywhere.

Algorithm, applied on every append (never as a background job):

1. Compute a single reference time ``now`` (passed in, or the wall clock).
2. Give every record an effective time via
   :func:`src.history_store.timeutils.record_timestamp`; a missing or
   unparseable ``timestamp`` counts as ``now``, and the record is
   returned with a ``timestamp`` of ``now`` in ISO-8601 form so the
   persisted file never contains an entry without a usable timestamp.
3. Age rule - drop every record whose effective time is *strictly* more
   than ``max_age_days`` days before ``now``.  A record exactly
   ``max_age_days`` days old is kept.
4. Order the survivors by effective time ascending.  The sort is stable,
   so records sharing a timestamp keep their original relative order.
5. Count rule - while more than ``max_records`` remain, drop the record
   at the front (the oldest).
6. Return the result, oldest first.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, List, Optional, Sequence

from .config import get_max_history_age_days, get_max_history_records
from .timeutils import TIMESTAMP_KEY, _now, parse_timestamp, record_timestamp


def _resolve_limit(value: Optional[int], resolver) -> int:
    if value is None:
        return resolver()
    value = int(value)
    if value <= 0:
        return resolver()
    return value


def prune_records(
    records: Sequence[Any],
    max_records: Optional[int] = None,
    max_age_days: Optional[int] = None,
    now: Optional[datetime] = None,
) -> List[Any]:
    """Return the records that should remain after retention is applied.

    Parameters
    ----------
    records:
        The candidate records (existing history plus any freshly appended
        entry).  Not mutated.
    max_records:
        Count cap.  ``None`` (the default) resolves the active value from
        :mod:`src.history_store.config`, honouring the environment.
    max_age_days:
        Age cap in days.  ``None`` resolves it the same way.
    now:
        Reference time for the age comparison and for records with no
        usable timestamp.  Defaults to ``datetime.now()``.
    """

    if now is None:
        now = _now()

    max_records = _resolve_limit(max_records, get_max_history_records)
    max_age_days = _resolve_limit(max_age_days, get_max_history_age_days)

    materialised = list(records)
    now_iso = now.isoformat()

    cutoff = now - timedelta(days=max_age_days)

    # Step 2 + 3: attach effective times, backfill any missing/unusable
    # timestamp with ``now``, and apply the age rule.
    dated: List[tuple] = []
    for index, record in enumerate(materialised):
        effective = record_timestamp(record, fallback=now)
        if isinstance(record, dict):
            raw = record.get(TIMESTAMP_KEY)
            usable = parse_timestamp(raw, fallback=None) is not None
            if not usable:
                record = dict(record)
                record[TIMESTAMP_KEY] = now_iso
                effective = now
        if effective < cutoff:
            # Strictly older than the age cap - evicted.
            continue
        dated.append((effective, index, record))

    # Step 4: stable ascending order by effective time.  ``index`` is the
    # tie-breaker and preserves the original relative order.
    dated.sort(key=lambda item: (item[0], item[1]))

    # Step 5: enforce the count cap from the oldest end.
    if len(dated) > max_records:
        dated = dated[len(dated) - max_records:]

    # Step 6.
    return [record for _effective, _index, record in dated]


def would_evict(
    records: Sequence[Any],
    max_records: Optional[int] = None,
    max_age_days: Optional[int] = None,
    now: Optional[datetime] = None,
) -> int:
    """Return how many records :func:`prune_records` would remove."""

    return len(list(records)) - len(
        prune_records(records, max_records, max_age_days, now)
    )
