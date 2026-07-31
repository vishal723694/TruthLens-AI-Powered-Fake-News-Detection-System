"""Model evaluation module for fake news detection metrics and reports."""

from __future__ import annotations

import logging
from collections import OrderedDict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class ConfusionMatrix:
    true_negative: int
    false_positive: int
    false_negative: int
    true_positive: int

    @property
    def as_dict(self) -> Dict[str, int]:
        return {
            "tn": self.true_negative,
            "fp": self.false_positive,
            "fn": self.false_negative,
            "tp": self.true_positive,
        }


@dataclass(frozen=True)
class EvaluationReport:
    accuracy: float
    precision: float
    recall: float
    f1_score: float
    confusion_matrix: ConfusionMatrix
    support: int

    def as_dict(self) -> Dict[str, object]:
        return {
            "accuracy": self.accuracy,
            "precision": self.precision,
            "recall": self.recall,
            "f1_score": self.f1_score,
            "support": self.support,
            "confusion_matrix": self.confusion_matrix.as_dict,
        }


class ModelEvaluator:
    """Compute standard binary classification metrics and structured reports."""

    def __init__(self, positive_label: int = 1, logger: Optional[logging.Logger] = None) -> None:
        self.positive_label = positive_label
        self.logger = logger or logging.getLogger(__name__)

    def _validate_inputs(self, y_true: Sequence[int], y_pred: Sequence[int]) -> None:
        if len(y_true) != len(y_pred):
            raise ValueError("y_true and y_pred must have the same length")
        if not y_true:
            raise ValueError("y_true and y_pred cannot be empty")

    def accuracy(self, y_true: Sequence[int], y_pred: Sequence[int]) -> float:
        """Return the proportion of correct predictions."""
        self._validate_inputs(y_true, y_pred)
        correct = sum(1 for t, p in zip(y_true, y_pred) if int(t) == int(p))
        return round(correct / len(y_true), 4)

    def precision(self, y_true: Sequence[int], y_pred: Sequence[int], positive_label: Optional[int] = None) -> float:
        """Return positive predictive value."""
        positive_label = self.positive_label if positive_label is None else positive_label
        tp = sum(1 for t, p in zip(y_true, y_pred) if int(t) == int(positive_label) and int(p) == int(positive_label))
        fp = sum(1 for t, p in zip(y_true, y_pred) if int(t) != int(positive_label) and int(p) == int(positive_label))
        denominator = tp + fp
        return 0.0 if denominator == 0 else round(tp / denominator, 4)

    def recall(self, y_true: Sequence[int], y_pred: Sequence[int], positive_label: Optional[int] = None) -> float:
        """Return sensitivity or true positive rate."""
        positive_label = self.positive_label if positive_label is None else positive_label
        tp = sum(1 for t, p in zip(y_true, y_pred) if int(t) == int(positive_label) and int(p) == int(positive_label))
        fn = sum(1 for t, p in zip(y_true, y_pred) if int(t) == int(positive_label) and int(p) != int(positive_label))
        denominator = tp + fn
        return 0.0 if denominator == 0 else round(tp / denominator, 4)

    def f1_score(self, y_true: Sequence[int], y_pred: Sequence[int], positive_label: Optional[int] = None) -> float:
        """Return the F1 score for the positive class."""
        p = self.precision(y_true, y_pred, positive_label=positive_label)
        r = self.recall(y_true, y_pred, positive_label=positive_label)
        denominator = p + r
        return 0.0 if denominator == 0 else round((2 * p * r) / denominator, 4)

    def confusion_matrix(self, y_true: Sequence[int], y_pred: Sequence[int], positive_label: Optional[int] = None) -> ConfusionMatrix:
        """Return the confusion matrix object for binary classification."""
        positive_label = self.positive_label if positive_label is None else positive_label
        tn = sum(1 for t, p in zip(y_true, y_pred) if int(t) != int(positive_label) and int(p) != int(positive_label))
        fp = sum(1 for t, p in zip(y_true, y_pred) if int(t) != int(positive_label) and int(p) == int(positive_label))
        fn = sum(1 for t, p in zip(y_true, y_pred) if int(t) == int(positive_label) and int(p) != int(positive_label))
        tp = sum(1 for t, p in zip(y_true, y_pred) if int(t) == int(positive_label) and int(p) == int(positive_label))
        return ConfusionMatrix(tn, fp, fn, tp)

    def evaluate(self, y_true: Sequence[int], y_pred: Sequence[int], positive_label: Optional[int] = None) -> EvaluationReport:
        """Evaluate model performance and return a structured report."""
        self._validate_inputs(y_true, y_pred)
        positive_label = self.positive_label if positive_label is None else positive_label
        matrix = self.confusion_matrix(y_true, y_pred, positive_label=positive_label)
        report = EvaluationReport(
            accuracy=self.accuracy(y_true, y_pred),
            precision=self.precision(y_true, y_pred, positive_label=positive_label),
            recall=self.recall(y_true, y_pred, positive_label=positive_label),
            f1_score=self.f1_score(y_true, y_pred, positive_label=positive_label),
            confusion_matrix=matrix,
            support=len(y_true),
        )
        self.logger.info("Model evaluation complete: %s", report.as_dict())
        return report

    def summarize_report(self, y_true: Sequence[int], y_pred: Sequence[int], positive_label: Optional[int] = None) -> Dict[str, object]:
        """Return an API-friendly report dictionary."""
        report = self.evaluate(y_true, y_pred, positive_label=positive_label)
        return OrderedDict(
            [
                ("accuracy", report.accuracy),
                ("precision", report.precision),
                ("recall", report.recall),
                ("f1_score", report.f1_score),
                ("support", report.support),
                ("confusion_matrix", report.confusion_matrix.as_dict),
            ]
        )
