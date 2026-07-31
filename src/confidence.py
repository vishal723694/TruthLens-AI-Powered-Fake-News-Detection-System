def is_high(confidence):
    return confidence >= 0.8


def is_medium(confidence):
    return 0.5 <= confidence < 0.8


def is_low(confidence):
    return confidence < 0.5
