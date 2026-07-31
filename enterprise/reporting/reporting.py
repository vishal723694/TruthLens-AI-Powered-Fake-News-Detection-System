"""Reporting services for generating JSON and PDF analysis reports."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


class ReportingSystem:
    """Generate structured prediction reports, summaries, and explanations."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

    def generate_prediction_summary(self, prediction: Dict[str, Any]) -> str:
        """Return a concise summary string for a prediction result."""
        label = prediction.get("label", "UNKNOWN")
        confidence = float(prediction.get("confidence", 0.0))
        credibility = float(prediction.get("credibility_score", 0.0))
        sentiment = float(prediction.get("sentiment_score", 0.0))
        bias = float(prediction.get("bias_score", 0.0))
        return (
            f"Prediction: {label}\n"
            f"Confidence: {confidence:.2f}\n"
            f"Credibility Score: {credibility:.2f}\n"
            f"Sentiment Score: {sentiment:.2f}\n"
            f"Bias Score: {bias:.2f}"
        )

    def generate_credibility_explanation(self, prediction: Dict[str, Any]) -> str:
        """Explain the rationale behind the credibility score."""
        source = prediction.get("source_verification", {})
        source_score = float(source.get("trust_score", 0.0))
        confidence = float(prediction.get("confidence", 0.0))
        sentiment = float(prediction.get("sentiment_score", 0.0))
        bias = float(prediction.get("bias_score", 0.0))
        credibility = float(prediction.get("credibility_score", 0.0))

        explanation = [
            f"Source trust score: {source_score:.2f}",
            f"Model confidence: {confidence:.2f}",
            f"Sentiment signal: {sentiment:.2f}",
            f"Bias signal: {bias:.2f}",
            f"Composite credibility score: {credibility:.2f}",
        ]
        return "\n".join(explanation)

    def generate_json_report(self, prediction: Dict[str, Any], output_path: str | Path) -> Path:
        """Write a JSON report for an analysis result."""
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary": self.generate_prediction_summary(prediction),
            "credibility_explanation": self.generate_credibility_explanation(prediction),
            "prediction": prediction,
        }
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return output

    def generate_pdf_report(self, prediction: Dict[str, Any], output_path: str | Path) -> Path:
        """Generate a PDF report if reportlab is available."""
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
        except ImportError as exc:  # pragma: no cover - dependency guard
            raise RuntimeError("reportlab is required to generate PDF reports.") from exc

        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        c = canvas.Canvas(str(output), pagesize=letter)
        c.setTitle("TruthLens Prediction Report")
        c.setFont("Helvetica-Bold", 18)
        c.drawString(72, 750, "TruthLens Prediction Report")

        lines = [
            f"Generated At: {datetime.now(timezone.utc).isoformat()}",
            f"Label: {prediction.get('label', 'UNKNOWN')}",
            f"Confidence: {float(prediction.get('confidence', 0.0)):.2f}",
            f"Credibility Score: {float(prediction.get('credibility_score', 0.0)):.2f}",
            f"Sentiment Score: {float(prediction.get('sentiment_score', 0.0)):.2f}",
            f"Bias Score: {float(prediction.get('bias_score', 0.0)):.2f}",
            "",
            "Credibility Explanation:",
            self.generate_credibility_explanation(prediction),
        ]

        c.setFont("Helvetica", 11)
        y = 720
        for line in lines:
            if y < 60:
                c.showPage()
                y = 760
            c.drawString(72, y, line[:110])
            y -= 18

        c.save()
        return output

    def generate_report_bundle(self, prediction: Dict[str, Any], directory: str | Path) -> Dict[str, Path]:
        """Generate both JSON and PDF analysis artifacts in a target directory."""
        output_dir = Path(directory)
        output_dir.mkdir(parents=True, exist_ok=True)
        json_path = self.generate_json_report(prediction, output_dir / "truthlens_report.json")
        pdf_path = self.generate_pdf_report(prediction, output_dir / "truthlens_report.pdf")
        return {"json": json_path, "pdf": pdf_path}

    def generate_batch_summary(self, predictions: List[Dict[str, Any]]) -> List[str]:
        """Return one summary string per prediction for batch reporting."""
        return [self.generate_prediction_summary(item) for item in predictions]
