"""Deep immutable JSON-shaped values for request and read-model boundaries.

Frozen containers retain dict/list compatibility for existing domain validators while
preventing mutation through nested references.
"""
from collections.abc import Mapping


def _immutable(*args, **kwargs):
    raise TypeError("value is immutable")


class FrozenDict(dict):
    __setitem__ = _immutable
    __delitem__ = _immutable
    clear = _immutable
    pop = _immutable
    popitem = _immutable
    setdefault = _immutable
    update = _immutable
    __ior__ = _immutable

    def __init__(self, values=(), **kwargs):
        data = dict(values, **kwargs)
        dict.__init__(self, {key: freeze_value(value) for key, value in data.items()})


class FrozenList(list):
    __setitem__ = _immutable
    __delitem__ = _immutable
    append = _immutable
    clear = _immutable
    extend = _immutable
    insert = _immutable
    pop = _immutable
    remove = _immutable
    reverse = _immutable
    sort = _immutable
    __iadd__ = _immutable
    __imul__ = _immutable

    def __init__(self, values=()):
        list.__init__(self, (freeze_value(value) for value in values))


def freeze_value(value):
    """Recursively detach and freeze JSON-shaped mappings and sequences."""
    if isinstance(value, FrozenDict | FrozenList):
        return value
    if isinstance(value, Mapping):
        return FrozenDict(value)
    if isinstance(value, list):
        return FrozenList(value)
    if isinstance(value, tuple):
        return tuple(freeze_value(item) for item in value)
    if isinstance(value, set):
        return frozenset(freeze_value(item) for item in value)
    if isinstance(value, frozenset):
        return frozenset(freeze_value(item) for item in value)
    return value
