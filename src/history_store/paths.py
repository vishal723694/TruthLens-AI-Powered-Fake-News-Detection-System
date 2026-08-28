"""Filesystem locations used by the shared history store.

Both historical writers (``src.utils.save_prediction`` and
``src.services.history_service.HistoryService``) persisted prediction
history to ``<repo>/history/predictions.json``.  That location is kept
here so every caller resolves the same absolute path regardless of the
process working directory.
"""

from __future__ import annotations

from pathlib import Path

# ``paths.py`` lives at ``<repo>/src/history_store/paths.py`` so the
# repository root is three parents up.
BASE_DIR = Path(__file__).resolve().parents[2]

# The directory that holds prediction history.  It is intentionally the
# same folder the project has always used and is listed in ``.gitignore``.
HISTORY_DIR = BASE_DIR / "history"

# The canonical history file shared by every writer.
HISTORY_FILE = HISTORY_DIR / "predictions.json"


def default_history_file() -> Path:
    """Return the canonical history file path as a :class:`~pathlib.Path`."""

    return HISTORY_FILE


def ensure_history_dir(path: Path) -> None:
    """Make sure the parent directory of ``path`` exists.

    The store never assumes the ``history`` directory is present; a fresh
    checkout does not contain it because the folder is gitignored.
    """

    parent = Path(path).expanduser().resolve().parent
    parent.mkdir(parents=True, exist_ok=True)
