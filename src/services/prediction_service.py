from typing import Dict

from src.data_preprocessing import clean_text
from src.utils import decode_label


class PredictionService:
    """
    Service responsible for running predictions
    using loaded machine learning models.
    """

    def __init__(self, model, vectorizer):
        self.model = model
        self.vectorizer = vectorizer

    def preprocess(self, text: str) -> str:
        return clean_text(text)

    def predict(self, text: str) -> Dict:
        cleaned = self.preprocess(text)

        vector = self.vectorizer.transform([cleaned])

        prediction = self.model.predict(vector)[0]

        probabilities = self.model.predict_proba(vector)[0]

        return {
            "prediction": decode_label(prediction),
            "probabilities": probabilities.tolist(),
            "confidence": float(max(probabilities)),
            "clean_text": cleaned,
        }

    def predict_batch(self, texts):
        results = []

        for text in texts:
            results.append(self.predict(text))

        return results
