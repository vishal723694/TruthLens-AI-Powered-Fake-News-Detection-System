from .utils import load_history

def count_predictions():
    return len(load_history())
