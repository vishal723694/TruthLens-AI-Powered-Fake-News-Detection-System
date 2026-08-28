"""The single object every history writer now goes through.

``HistoryStore`` owns all reads and writes of a prediction-history JSON
file.  ``src.utils`` and ``src.services.history_service`` both delegate to
it, so retention is enforced in exactly one place instead of being
duplicated (or, as before, missing entirely).

Public surface:

``HistoryStore(path)``
    Bind the store to a file.  ``path`` may be a string or ``Path``.
``read()``
    Return the current list of records, or ``[]`` when the file is
    absent, empty or corrupt.  No pruning happens on read.
``append(record)``
    Add one record, apply retention to the whole file, and persist the
    result atomically.
``write(records)``
    Apply retention to ``records`` and persist atomically.
``clear()``
    Replace the file contents with an empty list.

The retention limits come from :mod:`src.history_store.config` (and the
environment); "now" for the age rule comes from
:func:`src.history_store.timeutils._now`.  Neither is an argument to the
public methods.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .atomic import atomic_write_json
from .paths import default_history_file
from .retention import prune_records
from .timeutils import _now, ensure_timestamp


class HistoryStore:
    """Retention-aware persistence for a single history file."""

    def __init__(self, path: Optional[Any] = None) -> None:
        if path is None:
            path = default_history_file()
        self.path = Path(path)

    # -- reading -----------------------------------------------------------

    def read(self) -> List[Any]:
        """Return the stored records, tolerating a missing/broken file."""

        if not self.path.exists():
            return []
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return data

    # -- writing ---------------------------------------------------------

    def write(self, records: List[Any]) -> List[Any]:
        """Prune ``records`` and persist the survivors atomically."""

        pruned = prune_records(records, now=_now())
        atomic_write_json(self.path, pruned)
        return pruned

    def append(self, record: Dict[str, Any]) -> List[Any]:
        """Read, add ``record``, prune, and write - the full cycle."""

        record = ensure_timestamp(record, now=_now())

        history = self.read()
        history.append(record)

        return self.write(history)

    def clear(self) -> None:
        """Reset the file to an empty list."""

        atomic_write_json(self.path, [])

    # -- convenience -----------------------------------------------------

    def __len__(self) -> int:
        return len(self.read())

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return "HistoryStore(path={!r})".format(str(self.path))
