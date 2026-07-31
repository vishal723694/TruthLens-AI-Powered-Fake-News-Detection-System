from .cleaning import remove_extra_spaces
from .data_preprocessing import clean_text


def preprocess(text):
    text = remove_extra_spaces(text)
    return clean_text(text)
