import os


def get_env(name, default=None):
    return os.getenv(name, default)


def has_env(name):
    return name in os.environ
