"""Error types for the prediction-summary dashboard-stats surface.

These live in their own module so that both the aggregation layer
(``src.services.stats_aggregator``) and the HTTP layer
(``src.api.stats_routes``) can depend on them without importing each
other. Every error raised by the aggregation layer is a subclass of
``ValueError`` so that callers which only know the standard library can
still catch it, while the HTTP layer catches the narrower
``StatsError`` base to translate it into an HTTP 400 response.
"""

from __future__ import annotations

from typing import Optional

# The only bucket granularities the trend endpoint understands. Kept as a
# tuple (not a set) so the order is stable when it is interpolated into an
# error message or the OpenAPI description.
VALID_TREND_BUCKETS = ("day", "week")

# The only fields ``/history/stats`` can group by.
VALID_GROUP_BY = ("prediction", "model")

# Exact human-readable messages the endpoints return in the ``detail``
# field of a 400 response body. Defined once, here, so the route handlers
# and the tests agree on a single literal per failure.
INVALID_BUCKET_MESSAGE = "bucket must be 'day' or 'week'"
INVALID_GROUP_BY_MESSAGE = "group_by must be 'prediction' or 'model'"
INVALID_PREDICTION_MESSAGE = "prediction must be 'FAKE' or 'REAL'"
INVALID_FILL_GAPS_MESSAGE = "fill_gaps must be 'true' or 'false'"


class StatsError(ValueError):
    """Base class for every dashboard-stats input error.

    Subclasses ``ValueError`` on purpose: the aggregation helpers are
    plain functions that should be usable without importing anything from
    this package, and ``ValueError`` is the idiomatic "bad argument"
    signal. The HTTP layer catches this class specifically and maps it to
    ``400 Bad Request``.
    """


class InvalidBucketError(StatsError):
    """Raised when the trend ``bucket`` argument is not ``day`` or ``week``.

    The offending value (which may be ``None`` when the query parameter
    was omitted entirely) is preserved on ``value`` for logging and
    tests; the string form of the exception is always
    :data:`INVALID_BUCKET_MESSAGE` so the HTTP response body is stable.
    """

    def __init__(self, value: object) -> None:
        self.value = value
        super().__init__(INVALID_BUCKET_MESSAGE)


class InvalidGroupByError(StatsError):
    """Raised when ``group_by`` is present but not ``prediction`` / ``model``."""

    def __init__(self, value: object) -> None:
        self.value = value
        super().__init__(INVALID_GROUP_BY_MESSAGE)


class InvalidFillGapsError(StatsError):
    """Raised when ``fill_gaps`` is present but not ``true`` / ``false``."""

    def __init__(self, value: object) -> None:
        self.value = value
        super().__init__(INVALID_FILL_GAPS_MESSAGE)


class InvalidFilterError(StatsError):
    """Raised when a ``/history/stats`` filter argument is malformed.

    ``field`` names the offending query parameter (``start``, ``end``,
    ``prediction``, ``min_confidence`` or ``max_confidence``); the string
    form carries the exact message the HTTP layer echoes back.
    """

    def __init__(self, message: str, *, field: Optional[str] = None) -> None:
        self.field = field
        super().__init__(message)
