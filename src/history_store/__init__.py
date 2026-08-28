"""Shared, retention-aware persistence for TruthLens prediction history.

Before this package existed the project had two unrelated history
writers - ``src.utils.save_prediction`` and
``src.services.history_service.HistoryService`` - and neither one bounded
``history/predictions.json`` in any way, so the file grew forever.

Everything now flows through :class:`HistoryStore`, which applies a single
retention policy on every write:

* keep at most :data:`~src.history_store.config.MAX_HISTORY_RECORDS`
  records (default 500), evicting the oldest first once the cap is
  exceeded, and
* additionally drop any record strictly older than
  :data:`~src.history_store.config.MAX_HISTORY_AGE_DAYS` days (default
  90), measured from the moment of the write.

Both limits are overridable through environment variables of the same
name and are re-read on every write.
"""

from __future__ import annotations

from .config import (
    MAX_HISTORY_AGE_DAYS,
    MAX_HISTORY_RECORDS,
    get_max_history_age_days,
    get_max_history_records,
)
from .paths import HISTORY_DIR, HISTORY_FILE, default_history_file
from .retention import prune_records, would_evict
from .store import HistoryStore
from .timeutils import set_time_source

__all__ = [
    "HistoryStore",
    "prune_records",
    "would_evict",
    "set_time_source",
    "MAX_HISTORY_RECORDS",
    "MAX_HISTORY_AGE_DAYS",
    "get_max_history_records",
    "get_max_history_age_days",
    "HISTORY_FILE",
    "HISTORY_DIR",
    "default_history_file",
]
