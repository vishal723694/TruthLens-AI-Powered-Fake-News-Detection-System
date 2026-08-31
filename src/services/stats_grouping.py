"""Group filtered history records for ``GET /history/stats?group_by=...``.

When ``group_by`` is ``prediction`` or ``model``, the endpoint reports
one aggregate block per distinct key instead of a single corpus-wide
block. A record that has no usable key - a blank/absent model, or a
prediction that is neither FAKE nor REAL - is collected under the key
``"unknown"``.

Ordering is part of the contract: groups sort by ``total`` descending,
then by ``key`` ascending, and ``"unknown"`` is always last regardless
of how many records it holds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence

from src.analytics import prediction_summary
from src.stats import average

from .stats_errors import VALID_GROUP_BY, InvalidGroupByError
from .stats_records import (
    LABEL_FAKE,
    LABEL_REAL,
    StatRecord,
    count_fake,
    count_real,
    numeric_confidences,
)

UNKNOWN_KEY = "unknown"

# Kept in sync with stats_aggregator.CONFIDENCE_DECIMALS on purpose; both
# layers round every reported mean the same way.
_CONFIDENCE_DECIMALS = 4


@dataclass(frozen=True)
class StatGroup:
    """One ``group_by`` block: the same shape as the ungrouped stats plus a key."""

    key: str
    total: int
    fake_count: int
    real_count: int
    average_confidence: float

    def to_contract_dict(self) -> Dict[str, object]:
        return {
            "key": self.key,
            "total": self.total,
            "fake_count": self.fake_count,
            "real_count": self.real_count,
            "average_confidence": self.average_confidence,
        }


def _key_for(record: StatRecord, group_by: str) -> str:
    if group_by == "prediction":
        # Only the two recognised classes are usable keys; a blank or an
        # unrecognised label (e.g. "UNSURE") has no usable key.
        if record.prediction in (LABEL_FAKE, LABEL_REAL):
            return record.prediction
        return UNKNOWN_KEY
    model = record.raw.get("model")
    if isinstance(model, str) and model.strip():
        return model
    return UNKNOWN_KEY


def _block(key: str, members: Sequence[StatRecord]) -> StatGroup:
    summary = prediction_summary(count_fake(members), count_real(members))
    mean = round(
        float(average(list(numeric_confidences(members)))), _CONFIDENCE_DECIMALS
    )
    return StatGroup(
        key=key,
        total=len(members),
        fake_count=summary["fake"],
        real_count=summary["real"],
        average_confidence=mean,
    )


def validate_group_by(value: object) -> str:
    """Return ``value`` if it is a legal ``group_by``, else raise."""

    if value not in VALID_GROUP_BY:
        raise InvalidGroupByError(value)
    return value  # type: ignore[return-value]


def group_records(records: Sequence[StatRecord], group_by: object) -> List[StatGroup]:
    """Bucket ``records`` by ``group_by`` and return the ordered group list."""

    field = validate_group_by(group_by)

    buckets: Dict[str, List[StatRecord]] = {}
    for record in records:
        buckets.setdefault(_key_for(record, field), []).append(record)

    groups = [_block(key, members) for key, members in buckets.items()]
    groups.sort(key=lambda g: (g.key == UNKNOWN_KEY, -g.total, g.key))
    return groups
