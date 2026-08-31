"""Pydantic response models for the dashboard-stats endpoints.

The rest of ``src/api`` keeps its request/response contracts in
``schemas.py`` as ``pydantic.BaseModel`` subclasses; this module follows
that convention for the new stats surface rather than returning bare
dicts, so the shapes show up in the generated OpenAPI schema.
"""

from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field


class OverallStatsResponse(BaseModel):
    """Body of ``GET /history/stats`` when ``group_by`` is not given.

    Exactly these four keys, always present, even for empty or
    fully-filtered history.
    """

    total: int = Field(..., description="Records left after filtering.", ge=0)
    fake_count: int = Field(..., description="Records classified FAKE.", ge=0)
    real_count: int = Field(..., description="Records classified REAL.", ge=0)
    average_confidence: float = Field(
        ...,
        description="Mean confidence over records with a numeric confidence, "
        "rounded to 4 decimal places; 0.0 when there are none.",
    )


class StatGroupResponse(OverallStatsResponse):
    """One element of the ``groups`` array: the ungrouped shape plus its key."""

    key: str = Field(
        ...,
        description="The prediction label or model string this block covers; "
        "'unknown' collects records with no usable key.",
    )


class GroupedStatsResponse(BaseModel):
    """Body of ``GET /history/stats`` when ``group_by`` is given."""

    total: int = Field(..., description="Records left after filtering.", ge=0)
    groups: List[StatGroupResponse] = Field(
        ...,
        description="One block per key, ordered by total descending then key "
        "ascending, with 'unknown' always last.",
    )


class TrendBucketResponse(BaseModel):
    """One element of the ``GET /history/stats/trend`` response array."""

    bucket_start: str = Field(
        ...,
        description="Calendar date the bucket starts on, formatted YYYY-MM-DD. "
        "For week buckets this is the Monday of the week.",
    )
    fake_count: int = Field(..., description="FAKE records in this bucket.", ge=0)
    real_count: int = Field(..., description="REAL records in this bucket.", ge=0)
    average_confidence: float = Field(
        ...,
        description="Mean confidence within the bucket, rounded to 4 decimal "
        "places; 0.0 when the bucket has no numeric confidence.",
    )


# The trend endpoint returns a JSON array of TrendBucketResponse objects,
# oldest bucket first. Aliased here so the route can name it directly.
TrendResponse = List[TrendBucketResponse]
