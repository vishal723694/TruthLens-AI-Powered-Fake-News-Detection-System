"""Thread-safe per-user, per-group state for the rate limiter.

Every authenticated user gets their own :class:`threading.Lock`.  A
rate-limit decision for that user - read "now", prune the windows, read
the counts, decide admit or reject, and on admit append the new
timestamp to both the group window and the global window - happens
entirely while that one lock is held, so two requests racing for the
same user can never both slip past a limit that only had room for one,
and no accepted request is ever lost.  "Now" is read from the injected
clock *inside* the lock so the timestamp a slot is stamped with is the
instant the slot is actually taken, not the instant the request queued.
Different users take different locks and never wait on each other.

State is two dictionaries of :class:`~src.api.rate_limit.window.SlidingWindow`
keyed by ``(user_id, scope)`` where ``scope`` is a group name or the
sentinel global scope.  Nothing is persisted; a process restart starts
everyone from empty.
"""

from __future__ import annotations

import threading
from typing import Callable, Dict, Tuple

from .window import SlidingWindow

GLOBAL_SCOPE = "__global__"

# 429 body / header ``scope`` values.
SCOPE_GROUP = "group"
SCOPE_GLOBAL = "global"


class Decision:
    """The outcome of one rate-limit check.

    ``limit`` / ``remaining`` / ``reset_after`` describe the *binding*
    constraint at that instant - whichever of the per-group sub-limit and
    the global ceiling leaves the caller with the least headroom (ties go
    to the global ceiling).  ``retry_after`` is zero on an allowed
    request and, on a rejected one, the whole number of seconds until the
    binding window frees a slot.
    """

    __slots__ = (
        "allowed",
        "scope",
        "limit",
        "remaining",
        "reset_after",
        "retry_after",
        "window_seconds",
    )

    def __init__(
        self,
        *,
        allowed: bool,
        scope: str,
        limit: int,
        remaining: int,
        reset_after: int,
        retry_after: int,
        window_seconds: int,
    ) -> None:
        self.allowed = bool(allowed)
        self.scope = scope
        self.limit = int(limit)
        self.remaining = max(0, int(remaining))
        self.reset_after = int(reset_after)
        self.retry_after = int(retry_after)
        self.window_seconds = int(window_seconds)


_Key = Tuple[str, str]


class RateLimitStore:
    """Holds every user's sliding windows behind per-user locks."""

    def __init__(self) -> None:
        self._registry_lock = threading.Lock()
        self._user_locks: Dict[str, threading.Lock] = {}
        self._windows: Dict[_Key, SlidingWindow] = {}

    # -- structure helpers (registry lock only) --------------------------

    def _user_lock(self, user_id: str) -> threading.Lock:
        with self._registry_lock:
            lock = self._user_locks.get(user_id)
            if lock is None:
                lock = threading.Lock()
                self._user_locks[user_id] = lock
            return lock

    def _window(self, user_id: str, scope: str) -> SlidingWindow:
        key = (user_id, scope)
        with self._registry_lock:
            win = self._windows.get(key)
            if win is None:
                win = SlidingWindow()
                self._windows[key] = win
            return win

    # -- the one decision entry point ----------------------------------

    def evaluate(
        self,
        user_id: str,
        group: str,
        *,
        group_limit: int,
        global_limit: int,
        window: float,
        clock: Callable[[], float],
    ) -> Decision:
        """Read the clock, prune, decide, and (only on admit) record - all
        under the user lock."""

        user_id = str(user_id)
        group = str(group)
        with self._user_lock(user_id):
            now = float(clock())
            group_win = self._window(user_id, group)
            global_win = self._window(user_id, GLOBAL_SCOPE)

            group_win.prune(now, window)
            global_win.prune(now, window)

            group_full = group_win.count() >= group_limit
            global_full = global_win.count() >= global_limit

            if group_full or global_full:
                # The binding constraint is the global ceiling whenever it
                # is full (ties included), otherwise the per-group
                # sub-limit; retry_after counts from that one window's
                # oldest request, not from whichever window frees later.
                scope = SCOPE_GLOBAL if global_full else SCOPE_GROUP
                limit = global_limit if global_full else group_limit
                binding_win = global_win if global_full else group_win
                reset_after = binding_win.reset_after(now, window)
                return Decision(
                    allowed=False,
                    scope=scope,
                    limit=limit,
                    remaining=0,
                    reset_after=reset_after,
                    retry_after=reset_after,
                    window_seconds=int(window),
                )

            # Stamp the granted slot with a fresh reading, so under
            # contention the recorded time is when the request was
            # actually admitted (after any wait on the user lock), not
            # when it first entered the check.
            stamp = float(clock())
            group_win.add(stamp)
            global_win.add(stamp)

            group_remaining = group_limit - group_win.count()
            global_remaining = global_limit - global_win.count()

            if global_remaining <= group_remaining:
                scope, limit, remaining, chosen = (
                    SCOPE_GLOBAL,
                    global_limit,
                    global_remaining,
                    global_win,
                )
            else:
                scope, limit, remaining, chosen = (
                    SCOPE_GROUP,
                    group_limit,
                    group_remaining,
                    group_win,
                )

            return Decision(
                allowed=True,
                scope=scope,
                limit=limit,
                remaining=remaining,
                reset_after=chosen.reset_after(now, window),
                retry_after=0,
                window_seconds=int(window),
            )

    def reset(self) -> None:
        """Forget every window and every per-user lock."""

        with self._registry_lock:
            self._windows.clear()
            self._user_locks.clear()
