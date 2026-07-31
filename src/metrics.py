def accuracy(correct, total):
    if total == 0:
        return 0
    return correct / total


def percentage(value):
    return value * 100
