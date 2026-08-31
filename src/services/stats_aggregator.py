"""Aggregate and time-bucket prediction history for the dashboard.

This module is the single place where raw history rows are turned into
the numbers the ``/history/stats`` and ``/history/stats/trend`` endpoints
return. It deliberately *reuses* three helpers that already existed in
the code base but were previously dead code, imported nowhere:

* ``src.analytics.prediction_summary`` builds the
  ``{"total", "fake", "real"}`` shape from a fake/real count pair. Every
  fake/real count this module reports - overall and per trend bucket -
  is produced by that helper, so it is genuinely load-bearing.
* ``src.stats.average`` computes every ``average_confidence`` value
  (overall and per bucket) from a list of numeric confidences, including
  its documented "empty list -> 0" behaviour.
* ``src.stats.maximum`` computes the internal ``peak_confidence`` figure
  exposed on :class:`OverallStats` (used by callers and tests that want
  the high-water mark; the HTTP contract keeps only the four documented
  keys).

Nothing here mutates history. All input arrives as the plain list
returned by ``HistoryService.load()``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.analytics import prediction_summary
from src.stats import average, maximum

from .stats_errors import InvalidBucketError, VALID_TREND_BUCKETS
from .stats_filters import StatsFilter, apply_filter
from .stats_grouping import StatGroup, group_records
from .stats_records import (
    StatRecord,
    build_records,
    count_fake,
    count_real,
    numeric_confidences,
)
from .stats_time_buckets import (
    bucket_start_for,
    format_bucket_start,
    iter_bucket_starts,
)

# Number of decimal places every reported mean confidence is rounded to.
# ``round`` uses banker's rounding (round-half-to-even), which is the
# documented behaviour of the endpoints.
CONFIDENCE_DECIMALS = 4


def _mean_confidence(confidences: Sequence[float]) -> float:
    """Mean of ``confidences`` via ``src.stats.average``, rounded.

    ``average`` returns the integer ``0`` for an empty sequence; it is
    coerced to ``float`` here so the value is always a JSON number with a
    fractional part available and never surprises a strict ``is``/type
    check in a caller.
    """

    return round(float(average(list(confidences))), CONFIDENCE_DECIMALS)


def _peak_confidence(confidences: Sequence[float]) -> float:
    """High-water mark of ``confidences`` via ``src.stats.maximum``."""

    return round(float(maximum(list(confidences))), CONFIDENCE_DECIMALS)


@dataclass(frozen=True)
class OverallStats:
    """Corpus-wide totals for ``GET /history/stats``.

    ``total`` is the number of rows returned by ``HistoryService.load()``.
    ``classified_count`` is ``fake_count + real_count`` as computed by
    ``prediction_summary`` (rows whose prediction is neither FAKE nor REAL
    are in ``total`` but not in ``classified_count``). ``peak_confidence``
    is internal - the HTTP response projects only the first four fields.
    """

    total: int
    fake_count: int
    real_count: int
    average_confidence: float
    classified_count: int
    peak_confidence: float

    def to_contract_dict(self) -> Dict[str, Any]:
        """Return exactly the four keys the HTTP contract promises."""

        return {
            "total": self.total,
            "fake_count": self.fake_count,
            "real_count": self.real_count,
            "average_confidence": self.average_confidence,
        }


@dataclass(frozen=True)
class TrendBucket:
    """One calendar bucket for ``GET /history/stats/trend``."""

    bucket_start: str
    fake_count: int
    real_count: int
    average_confidence: float

    def to_contract_dict(self) -> Dict[str, Any]:
        return {
            "bucket_start": self.bucket_start,
            "fake_count": self.fake_count,
            "real_count": self.real_count,
            "average_confidence": self.average_confidence,
        }


def _summarise(records: Sequence[StatRecord]) -> Dict[str, int]:
    """Fake/real/total counts for ``records`` via ``prediction_summary``.

    This is the one funnel through which every fake/real number in this
    module is produced.
    """

    return prediction_summary(count_fake(records), count_real(records))


def aggregate_overall(
    rows: Iterable[Any], flt: Optional[StatsFilter] = None
) -> OverallStats:
    """Build corpus-wide statistics from ``HistoryService.load()`` output.

    When ``flt`` is given the counts and mean are computed over just the
    records that satisfy it. Empty history (or a filter that matches
    nothing) yields all-zero counts and ``average_confidence`` /
    ``peak_confidence`` of ``0.0`` - never an error.
    """

    records = apply_filter(build_records(rows), flt)
    summary = _summarise(records)
    confidences = numeric_confidences(records)
    return OverallStats(
        total=len(records),
        fake_count=summary["fake"],
        real_count=summary["real"],
        average_confidence=_mean_confidence(confidences),
        classified_count=summary["total"],
        peak_confidence=_peak_confidence(confidences),
    )


def aggregate_grouped(
    rows: Iterable[Any], group_by: Any, flt: Optional[StatsFilter] = None
) -> Tuple[int, List[StatGroup]]:
    """Return ``(filtered_total, ordered_groups)`` for ``group_by``.

    ``filtered_total`` is the number of records left after ``flt``;
    ``ordered_groups`` follows the contract order (count descending, then
    key ascending, ``"unknown"`` last). An unknown ``group_by`` raises
    :class:`~src.services.stats_errors.InvalidGroupByError`.
    """

    records = apply_filter(build_records(rows), flt)
    return len(records), group_records(records, group_by)


def _validate_bucket(bucket: Any) -> str:
    if bucket not in VALID_TREND_BUCKETS:
        raise InvalidBucketError(bucket)
    return bucket


def _empty_bucket(key: str) -> TrendBucket:
    return TrendBucket(
        bucket_start=key, fake_count=0, real_count=0, average_confidence=0.0
    )


def aggregate_trend(
    rows: Iterable[Any], bucket: Any, fill_gaps: bool = False
) -> List[TrendBucket]:
    """Group history into ``day`` or ``week`` buckets, oldest first.

    Records whose ``timestamp`` is missing or unparseable are skipped
    entirely (they cannot be placed on a calendar). Buckets are returned
    sorted by ``bucket_start`` ascending. An unknown ``bucket`` value
    (including ``None``) raises :class:`InvalidBucketError` before any
    work is done.

    When ``fill_gaps`` is true, the result also contains an all-zero
    bucket for every calendar day (or Monday, stepping seven days) that
    falls between the earliest and latest populated bucket, so the series
    is contiguous. With no usable records the result is ``[]`` either way.
    """

    granularity = _validate_bucket(bucket)
    records = build_records(rows)

    grouped: Dict[date, List[StatRecord]] = {}
    for record in records:
        if record.timestamp is None:
            continue
        start = bucket_start_for(record.timestamp, granularity)
        grouped.setdefault(start, []).append(record)

    if not grouped:
        return []

    populated: Dict[str, TrendBucket] = {}
    for start, members in grouped.items():
        summary = _summarise(members)
        key = format_bucket_start(start)
        populated[key] = TrendBucket(
            bucket_start=key,
            fake_count=summary["fake"],
            real_count=summary["real"],
            average_confidence=_mean_confidence(numeric_confidences(members)),
        )

    if fill_gaps:
        span = list(iter_bucket_starts(min(grouped), max(grouped), granularity))
        keys = [format_bucket_start(d) for d in span]
    else:
        keys = sorted(populated)

    return [populated.get(key) or _empty_bucket(key) for key in keys]


def overall_stats_dict(
    rows: Iterable[Any], flt: Optional[StatsFilter] = None
) -> Dict[str, Any]:
    """Convenience: :func:`aggregate_overall` projected to the HTTP contract."""

    return aggregate_overall(rows, flt).to_contract_dict()


def grouped_stats_dict(
    rows: Iterable[Any], group_by: Any, flt: Optional[StatsFilter] = None
) -> Dict[str, Any]:
    """Convenience: :func:`aggregate_grouped` projected to the HTTP contract."""

    total, groups = aggregate_grouped(rows, group_by, flt)
    return {"total": total, "groups": [g.to_contract_dict() for g in groups]}


def trend_dicts(
    rows: Iterable[Any], bucket: Any, fill_gaps: bool = False
) -> List[Dict[str, Any]]:
    """Convenience: :func:`aggregate_trend` projected to the HTTP contract."""

    return [b.to_contract_dict() for b in aggregate_trend(rows, bucket, fill_gaps)]
