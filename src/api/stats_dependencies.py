"""FastAPI dependencies for the dashboard-stats routes.

Kept separate from the route handlers so the provider can be swapped in
tests (via ``app.dependency_overrides``) and reused by any future route
without importing the router module.
"""

from __future__ import annotations

from src.services.history_service import HistoryService


def get_history_service() -> HistoryService:
    """Return the reader used to load persisted prediction history.

    A plain function so FastAPI treats it as an overridable dependency;
    it constructs a ``HistoryService`` bound to its default on-disk file.
    """

    return HistoryService()
