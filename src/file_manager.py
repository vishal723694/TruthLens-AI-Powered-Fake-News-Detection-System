from pathlib import Path


def file_exists(path):
    return Path(path).exists()


def create_folder(path):
    Path(path).mkdir(parents=True, exist_ok=True)
