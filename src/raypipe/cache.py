"""Bounded store for assembled result lists.

The store is keyed by an opaque hashable the caller builds.  When the store is
full one resident is dropped so a burst of distinct conditions cannot grow it
without bound.  Eviction is deterministic least recently used: the same
sequence of requests always drops the same resident, which keeps replays
reproducible.

A non-positive capacity holds nothing: every put is dropped and every get is a
miss, so a zero-residence configuration never retains an answer.

Values are handed back exactly as they were stored.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key):
        if self.capacity <= 0 or key not in self._data:
            self.misses += 1
            return None
        self._data.move_to_end(key)
        self.hits += 1
        return self._data[key]

    def put(self, key, value):
        if self.capacity <= 0:
            return
        if key in self._data:
            self._data.move_to_end(key)
            self._data[key] = value
            return
        if len(self._data) >= self.capacity:
            self._data.popitem(last=False)
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data)
