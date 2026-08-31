"""Parse and apply the ``/history/stats`` filter query parameters.

``GET /history/stats`` accepts optional ``start`` / ``end`` (ISO-8601
datetime bounds on a record's timestamp), ``prediction`` (FAKE / REAL),
``model`` (exact match) and ``min_confidence`` / ``max_confidence``
(numeric bounds in ``[0.0, 1.0]``). All supplied filters combine with
AND. This module turns the raw parameter strings into a validated
:class:`StatsFilter` (raising :class:`InvalidFilterError` for anything
malformed) and applies it to a list of :class:`StatRecord`.

Two "exclude the unknowable" rules matter and are relied on by callers:

* When ``start`` or ``end`` is given, a record whose timestamp is
  missing or unparseable cannot satisfy a time bound and is dropped.
* When ``min_confidence`` or ``max_confidence`` is given, a record with
  no numeric confidence is dropped.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, List, Optional

from .stats_errors import INVALID_PREDICTION_MESSAGE, InvalidFilterError
from .stats_records import LABEL_FAKE, LABEL_REAL, StatRecord, normalize_prediction
from .stats_time_buckets import parse_timestamp

_CONFIDENCE_FLOOR = 0.0
_CONFIDENCE_CEIL = 1.0


@dataclass(frozen=True)
class StatsFilter:
    """A validated set of ``/history/stats`` filters.

    Every field is ``None`` when its query parameter was absent. The two
    ``constrains_*`` properties report whether a whole category of filter
    is active, which is what drives the "exclude the unknowable" rules.
    """

    start: Optional[datetime] = None
    end: Optional[datetime] = None
    prediction: Optional[str] = None
    model: Optional[str] = None
    min_confidence: Optional[float] = None
    max_confidence: Optional[float] = None

    @property
    def constrains_time(self) -> bool:
        return self.start is not None or self.end is not None

    @property
    def constrains_confidence(self) -> bool:
        return self.min_confidence is not None or self.max_confidence is not None

    @property
    def is_empty(self) -> bool:
        return not any(
            v is not None
            for v in (
                self.start,
                self.end,
                self.prediction,
                self.model,
                self.min_confidence,
                self.max_confidence,
            )
        )


def _parse_bound(value: Optional[str], field: str) -> Optional[datetime]:
    if value is None:
        return None
    parsed = parse_timestamp(value)
    if parsed is None:
        raise InvalidFilterError(
            f"{field} must be an ISO-8601 datetime", field=field
        )
    return parsed


def _parse_confidence(value: Optional[str], field: str) -> Optional[float]:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise InvalidFilterError(
            f"{field} must be a number between 0.0 and 1.0", field=field
        )
    if number < _CONFIDENCE_FLOOR or number > _CONFIDENCE_CEIL:
        raise InvalidFilterError(
            f"{field} must be between 0.0 and 1.0", field=field
        )
    return number


def _normalise_prediction_filter(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    label = normalize_prediction(value)
    if label not in (LABEL_FAKE, LABEL_REAL):
        raise InvalidFilterError(INVALID_PREDICTION_MESSAGE, field="prediction")
    return label


def build_filter(
    *,
    start: Optional[str] = None,
    end: Optional[str] = None,
    prediction: Optional[str] = None,
    model: Optional[str] = None,
    min_confidence: Optional[str] = None,
    max_confidence: Optional[str] = None,
) -> StatsFilter:
    """Validate raw query parameters into a :class:`StatsFilter`.

    Every bound is received as a raw string and parsed here, so a
    non-numeric confidence or a non-ISO date is a client error, not a
    framework 422. Raises :class:`InvalidFilterError` for an unparseable
    date or confidence, an out-of-range confidence bound, an inverted
    range (``start`` after ``end`` or ``min_confidence`` above
    ``max_confidence``) or a ``prediction`` that is neither FAKE nor REAL.
    """

    parsed_start = _parse_bound(start, "start")
    parsed_end = _parse_bound(end, "end")
    if parsed_start is not None and parsed_end is not None and parsed_start > parsed_end:
        raise InvalidFilterError("start must not be after end", field="start")

    lo = _parse_confidence(min_confidence, "min_confidence")
    hi = _parse_confidence(max_confidence, "max_confidence")
    if lo is not None and hi is not None and lo > hi:
        raise InvalidFilterError(
            "min_confidence must not exceed max_confidence", field="min_confidence"
        )

    return StatsFilter(
        start=parsed_start,
        end=parsed_end,
        prediction=_normalise_prediction_filter(prediction),
        model=model,
        min_confidence=lo,
        max_confidence=hi,
    )


def _matches(record: StatRecord, flt: StatsFilter) -> bool:
    if flt.constrains_time:
        if record.timestamp is None:
            return False
        if flt.start is not None and record.timestamp < flt.start:
            return False
        if flt.end is not None and record.timestamp > flt.end:
            return False

    if flt.prediction is not None and record.prediction != flt.prediction:
        return False

    if flt.model is not None and str(record.raw.get("model")) != flt.model:
        return False

    if flt.constrains_confidence:
        if record.confidence is None:
            return False
        if flt.min_confidence is not None and record.confidence < flt.min_confidence:
            return False
        if flt.max_confidence is not None and record.confidence > flt.max_confidence:
            return False

    return True


def apply_filter(
    records: Iterable[StatRecord], flt: Optional[StatsFilter]
) -> List[StatRecord]:
    """Return the records that satisfy every active filter (AND)."""

    if flt is None or flt.is_empty:
        return list(records)
    return [record for record in records if _matches(record, flt)]
