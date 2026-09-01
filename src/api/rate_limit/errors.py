"""The signal raised when a user has spent a request budget."""

from __future__ import annotations


class RateLimitExceeded(Exception):
    """Raised by the limiter when a user is over a limit.

    It carries everything the HTTP layer needs to build the 429 response:
    ``retry_after`` (whole seconds until the binding window frees a slot,
    never below one), the ``limit`` and ``window_seconds`` that were in
    force, and ``scope`` - ``"group"`` when a per-group sub-limit was the
    binding constraint, ``"global"`` when the per-user ceiling was.
    """

    def __init__(
        self, *, retry_after: int, limit: int, window_seconds: int, scope: str
    ) -> None:
        self.retry_after = int(retry_after)
        self.limit = int(limit)
        self.window_seconds = int(window_seconds)
        self.scope = str(scope)
        super().__init__(
            "%s rate limit of %d requests per %d s exceeded; retry after %d s"
            % (self.scope, self.limit, self.window_seconds, self.retry_after)
        )
