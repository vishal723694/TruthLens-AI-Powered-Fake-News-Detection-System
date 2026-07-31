from .text_utils import word_count, char_count

def analyze(text):
    return {
        "words": word_count(text),
        "characters": char_count(text),
    }
