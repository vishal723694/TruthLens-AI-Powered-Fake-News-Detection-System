from .data_preprocessing import clean_text


def prepare_prediction(text):
    return clean_text(text)
