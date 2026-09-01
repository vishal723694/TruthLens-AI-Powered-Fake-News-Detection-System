"""The sliding-window primitive the whole limiter is built on.

A :class:`SlidingWindow` is just an ascending list of the timestamps at
which requests were *accepted*.  It is deliberately dumb and lock-free -
:mod:`src.api.rate_limit.store` owns the locking and decides when to
mutate one.

The window truly slides.  A request accepted at time ``t`` still counts
against a later check at ``now`` for exactly as long as::

    t > now - window

so a request landing exactly ``window`` seconds after an earlier one no
longer sees that earlier one - the trailing edge is open, not inclusive.
As older timestamps cross that edge they drop out one by one and their
slots come back mid-window; the count therefore depends on the full
recent history for that key, not on a single fixed-boundary reading.
"""

from __future__ import annotations

import math
from typing import List


class SlidingWindow:
    """An ascending log of accepted-request timestamps for one key."""

    __slots__ = ("_stamps",)

    def __init__(self) -> None:
        self._stamps: List[float] = []

    def prune(self, now: float, window: float) -> None:
        """Drop every timestamp that has aged past ``now - window``.

        The edge is exclusive: a timestamp equal to ``now - window`` is
        already outside the window and is removed.
        """

        cutoff = now - window
        stamps = self._stamps
        # Timestamps are ascending, so find the first survivor and slice.
        keep_from = 0
        for stamp in stamps:
            if stamp > cutoff:
                break
            keep_from += 1
        if keep_from:
            del stamps[:keep_from]

    def count(self) -> int:
        """Number of timestamps currently in the window (call :meth:`prune` first)."""

        return len(self._stamps)

    def oldest(self) -> float:
        """The earliest timestamp still in the window.

        Raises :class:`IndexError` when the window is empty, so callers
        must check :meth:`count` first.
        """

        return self._stamps[0]

    def add(self, now: float) -> None:
        """Record one accepted request at ``now``."""

        self._stamps.append(now)

    def reset_after(self, now: float, window: float) -> int:
        """Whole seconds until the oldest live timestamp ages out.

        Rounded up, never below one.  Returns ``1`` for an empty window
        (a slot is already free, but the contract still promises at least
        one second).
        """

        if not self._stamps:
            return 1
        return max(1, int(math.ceil(self._stamps[0] + window - now)))
