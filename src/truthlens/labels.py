"""Class labels shared by every model in TruthLens."""

from __future__ import annotations

FAKE = "FAKE"
REAL = "REAL"

LABELS: dict[int, str] = {0: FAKE, 1: REAL}
LABEL_COLORS: dict[str, str] = {FAKE: "#ef4444", REAL: "#22c55e"}


def decode_label(index: int) -> str:
    """Map a model class index to its label name."""
    try:
        return LABELS[int(index)]
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError(f"Unknown class index: {index!r}") from exc


def label_color(label: str) -> str:
    """Hex color used by the UI for a label."""
    return LABEL_COLORS.get(label, "#9ca3af")
