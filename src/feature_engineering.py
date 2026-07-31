def extract_features(text):
    words = text.split()
    return {
        "word_count": len(words),
        "char_count": len(text),
        "avg_word_length": (
            sum(len(w) for w in words) / len(words)
            if words else 0
        ),
    }
