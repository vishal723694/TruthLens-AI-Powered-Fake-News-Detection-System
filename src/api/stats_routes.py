"""HTTP routes for the prediction-summary dashboard-stats surface.

Two read-only endpoints on a self-contained router:

* ``GET /history/stats`` - aggregate counts over the prediction history,
  optionally narrowed by ``start`` / ``end`` / ``prediction`` / ``model``
  / ``min_confidence`` / ``max_confidence`` and optionally split into
  per-key blocks with ``group_by``.
* ``GET /history/stats/trend?bucket=day|week`` - the same counts grouped
  into calendar-day or calendar-week buckets, oldest first, optionally
  gap-filled with all-zero buckets.

Both read history through ``HistoryService.load()`` and defer every
calculation to ``src.services.stats_aggregator``; the handlers only parse
query parameters and translate results and errors into HTTP terms.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from src.services.history_service import HistoryService
from src.services.stats_aggregator import (
    aggregate_overall,
    aggregate_trend,
    grouped_stats_dict,
)
from src.services.stats_errors import InvalidFillGapsError, StatsError
from src.services.stats_filters import build_filter
from src.api.stats_dependencies import get_history_service
from src.api.stats_schemas import TrendBucketResponse

router = APIRouter(tags=["dashboard-stats"])


@router.get("/history/stats")
def read_history_stats(
    start: Optional[str] = Query(None, description="Inclusive ISO-8601 lower bound on a record's timestamp."),
    end: Optional[str] = Query(None, description="Inclusive ISO-8601 upper bound on a record's timestamp."),
    prediction: Optional[str] = Query(None, description="Keep only 'FAKE' or 'REAL' records (case-insensitive)."),
    model: Optional[str] = Query(None, description="Keep only records whose model equals this exactly."),
    min_confidence: Optional[str] = Query(None, description="Inclusive lower bound on numeric confidence, a number in 0.0-1.0."),
    max_confidence: Optional[str] = Query(None, description="Inclusive upper bound on numeric confidence, a number in 0.0-1.0."),
    group_by: Optional[str] = Query(None, description="Split the result by 'prediction' or 'model'."),
    service: HistoryService = Depends(get_history_service),
) -> Dict[str, Any]:
    """Return aggregate prediction statistics over the (optionally filtered) history.

    Without ``group_by`` the body is
    ``{total, fake_count, real_count, average_confidence}``. With
    ``group_by`` it is ``{total, groups: [...]}``. A malformed filter or
    an unknown ``group_by`` yields HTTP 400 with body
    ``{"detail": "<reason>"}``. Empty or fully-filtered history is 200
    with all-zero values, never an error.
    """

    try:
        stats_filter = build_filter(
            start=start,
            end=end,
            prediction=prediction,
            model=model,
            min_confidence=min_confidence,
            max_confidence=max_confidence,
        )
        if group_by is not None:
            return grouped_stats_dict(service.load(), group_by, stats_filter)
        return aggregate_overall(service.load(), stats_filter).to_contract_dict()
    except StatsError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _parse_fill_gaps(value: Optional[str]) -> bool:
    if value is None or value == "false":
        return False
    if value == "true":
        return True
    raise InvalidFillGapsError(value)


@router.get("/history/stats/trend", response_model=List[TrendBucketResponse])
def read_history_stats_trend(
    bucket: Optional[str] = Query(
        default=None, description="Bucket granularity: 'day' or 'week'. Required."
    ),
    fill_gaps: Optional[str] = Query(
        default=None,
        description="'true' to insert all-zero buckets for empty days/weeks in the span; default 'false'.",
    ),
    service: HistoryService = Depends(get_history_service),
) -> List[TrendBucketResponse]:
    """Return per-bucket aggregates, oldest bucket first.

    ``bucket`` must be exactly ``day`` or ``week`` and ``fill_gaps`` (when
    present) exactly ``true`` or ``false``; any other value yields HTTP
    400 with body ``{"detail": "<reason>"}``. Records with an unparseable
    timestamp are omitted. When no bucket can be formed the response is an
    empty array with HTTP 200.
    """

    try:
        gaps = _parse_fill_gaps(fill_gaps)
        buckets = aggregate_trend(service.load(), bucket, gaps)
    except StatsError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return [TrendBucketResponse(**b.to_contract_dict()) for b in buckets]
