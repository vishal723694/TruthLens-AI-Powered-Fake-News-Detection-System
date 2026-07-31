_cache = {}


def set_item(key, value):
    _cache[key] = value


def get_item(key):
    return _cache.get(key)


def clear():
    _cache.clear()
