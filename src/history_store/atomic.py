"""Atomic JSON persistence for the history file.

Rewriting ``predictions.json`` in place is unsafe: a crash or a
concurrent reader can observe a truncated file.  Instead the new content
is written to a uniquely named temporary file in the *same* directory and
then moved into place with :func:`os.replace`, which is atomic on both
POSIX and Windows when source and destination share a filesystem.

Windows additionally denies ``os.replace`` with ``PermissionError`` while
another process holds a handle to the destination (a virus scanner, a
different writer, an editor preview).  A short bounded retry with a small
back-off absorbs those transient collisions without hanging.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

# Tuned for transient Windows file locks; long enough to ride out a
# scanner, short enough that a genuine lock still fails fast.
_REPLACE_ATTEMPTS = 5
_REPLACE_BACKOFF_SECONDS = 0.1


def atomic_write_json(path: Path, data: Any) -> None:
    """Serialise ``data`` as JSON to ``path`` atomically."""

    path = Path(path)
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(data, indent=2, ensure_ascii=False)

    # ``os.getpid`` + a monotonic counter keep temp names unique even when
    # several writes race inside one process.
    tmp_name = "{stem}.{pid}.{tick}.tmp".format(
        stem=path.name,
        pid=os.getpid(),
        tick=time.perf_counter_ns(),
    )
    tmp_path = directory / tmp_name

    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())

        _replace_with_retry(tmp_path, path)
    finally:
        # If the replace succeeded the temp file is already gone; this is
        # only cleanup for the failure path.  No leftover ``*.tmp`` files.
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _replace_with_retry(source: Path, destination: Path) -> None:
    last_error: OSError | None = None
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(source, destination)
            return
        except PermissionError as exc:  # pragma: no cover - platform timing
            last_error = exc
            time.sleep(_REPLACE_BACKOFF_SECONDS * (attempt + 1))
    if last_error is not None:
        raise last_error
