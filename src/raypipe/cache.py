"""Bounded store for assembled result lists.

The store is keyed by an opaque value the caller builds.  When the store is at
capacity the least recently used resident is dropped, so a burst of distinct
conditions cannot grow it without bound and a replay of the same conditions
evicts exactly the same victims every time.  Values are handed back exactly as
they were stored, so a cache hit and a cold recomputation always agree.
"""

from __future__ import annotations


class Cache:
    """A small key/value store with bounded resident count (LRU)."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = {}
        self.hits = 0
        self.misses = 0

    def get(self, key):
        if key in self._data:
            self.hits += 1
            self._data[key] = self._data.pop(key)  # refresh recency
            return self._data[key]
        self.misses += 1
        return None

    def put(self, key, value):
        if self.capacity <= 0:
            # No resident space: answer the caller, retain nothing.
            return
        if key in self._data:
            self._data.pop(key)
        elif len(self._data) >= self.capacity:
            self._data.pop(next(iter(self._data)))
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data)
