"""The clock the rate limiter reads "now" from.

Rate limiting is entirely about elapsed time, so the tests need a way to
move time forward by an exact amount without sleeping.  Rather than let
callers monkeypatch an internal, the limiter always asks this module for
the current time and exposes one public hook to replace it.

The real clock is :func:`time.monotonic`: it never goes backwards and is
immune to system clock adjustments, which is what a fixed-window counter
wants.  A test installs its own callable through :func:`set_time_source`
and restores the real clock by passing ``None``.
"""

from __future__ import annotations

import time
from typing import Callable, Optional

# ``None`` means "use the real monotonic clock".
_time_source: Optional[Callable[[], float]] = None


def set_time_source(func: Optional[Callable[[], float]]) -> None:
    """Install the callable used as "now" by the rate limiter.

    ``func`` takes no arguments and returns the current time as a float
    number of seconds on an arbitrary but non-decreasing timeline.  Pass
    ``None`` to go back to the real clock.  This is the only supported
    way to control the limiter's sense of time.
    """

    global _time_source
    _time_source = func


def now() -> float:
    """Return the current time in seconds from the installed source."""

    if _time_source is not None:
        return float(_time_source())
    return time.monotonic()
