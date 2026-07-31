LABELS = {
    0: "FAKE",
    1: "REAL"
}


def get_label(index):
    return LABELS.get(index, "UNKNOWN")
