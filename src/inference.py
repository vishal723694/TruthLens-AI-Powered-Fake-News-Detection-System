from .prediction import prepare_prediction


def run_inference(text):
    """Prepare text before model inference."""
    return prepare_prediction(text)
