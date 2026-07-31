class TruthLensError(Exception):
    """Base exception."""


class ModelNotFoundError(TruthLensError):
    """Raised when model is missing."""


class InvalidInputError(TruthLensError):
    """Raised for invalid input."""
