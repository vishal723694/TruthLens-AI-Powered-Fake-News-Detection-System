"""Normalisation of raw history rows into typed stat records.

``HistoryService.load()`` returns a list of loosely-shaped ``dict``
objects that were written at various times by
``HistoryService.save()``. Before any counting or bucketing can happen
those rows have to be coerced into a predictable shape:

* ``prediction`` compared as a stripped, upper-cased string,
* ``confidence`` treated as a number only when it really is one,
* ``timestamp`` parsed into a naive :class:`datetime.datetime` (or
  dropped when it cannot be parsed).

Keeping this logic in its own module means the aggregation layer never
touches raw dictionaries directly, and the rules are unit-testable in
isolation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, List, Optional

from .stats_time_buckets import parse_timestamp

# Canonical spellings of the two prediction classes the dashboard counts.
LABEL_FAKE = "FAKE"
LABEL_REAL = "REAL"


@dataclass(frozen=True)
class StatRecord:
    """A single history row reduced to the fields the dashboard needs.

    ``index`` is the record's position in the original ``load()`` list; it
    is kept so that callers can apply a stable tie-breaker when two
    records share a timestamp.
    """

    index: int
    prediction: Optional[str]
    confidence: Optional[float]
    timestamp: Optional[datetime]
    raw: dict

    @property
    def is_fake(self) -> bool:
        return self.prediction == LABEL_FAKE

    @property
    def is_real(self) -> bool:
        return self.prediction == LABEL_REAL

    @property
    def has_numeric_confidence(self) -> bool:
        return self.confidence is not None


def normalize_prediction(value: Any) -> Optional[str]:
    """Return ``value`` as a stripped upper-case label, or ``None``.

    Anything that is not a non-empty string (after stripping) is treated
    as "no usable label" and returns ``None`` so it is counted as neither
    fake nor real.
    """

    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return stripped.upper()


def coerce_confidence(value: Any) -> Optional[float]:
    """Return ``value`` as a ``float`` when it is genuinely numeric.

    ``bool`` is rejected explicitly (``True`` is an ``int`` subclass in
    Python and must not be read as ``1.0``). Strings, ``None`` and
    anything else that is not an ``int``/``float`` return ``None`` and are
    excluded from every average.
    """

    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def build_record(index: int, row: Any) -> StatRecord:
    """Coerce a single raw row into a :class:`StatRecord`."""

    if not isinstance(row, dict):
        return StatRecord(
            index=index,
            prediction=None,
            confidence=None,
            timestamp=None,
            raw={},
        )
    return StatRecord(
        index=index,
        prediction=normalize_prediction(row.get("prediction")),
        confidence=coerce_confidence(row.get("confidence")),
        timestamp=parse_timestamp(row.get("timestamp")),
        raw=row,
    )


def build_records(rows: Iterable[Any]) -> List[StatRecord]:
    """Coerce every row from ``HistoryService.load()`` into a record list.

    Order is preserved and each record keeps its original index.
    """

    return [build_record(index, row) for index, row in enumerate(rows)]


def numeric_confidences(records: Iterable[StatRecord]) -> List[float]:
    """Return the confidence values of ``records`` that are real numbers."""

    return [r.confidence for r in records if r.confidence is not None]


def count_fake(records: Iterable[StatRecord]) -> int:
    return sum(1 for r in records if r.is_fake)


def count_real(records: Iterable[StatRecord]) -> int:
    return sum(1 for r in records if r.is_real)
