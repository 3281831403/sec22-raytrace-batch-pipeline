"""Condition validation and hit assembly.

A condition is ``{"pass", "min_tier", "limit"}`` with exactly those three
fields.  Validation is strict: a malformed 通道, an unknown tier, a non
integer or out of range limit, a missing or surplus field, or a condition that
is not a dict at all is refused with ``{"ok": False, "reason": ...}`` and never
touches the meter, the cache or the run counters.

Assembly reads the per-通道 posting list, which is already ordered newest
first.  Records below the tier floor are skipped and the walk stops once
``limit`` hits are assembled, so the floor narrows the result before trimming
rather than after.  One unit is charged per posting entry examined on a cache
miss; a cache hit is free.
"""

from __future__ import annotations

import re

from . import Meter

LEVELS = ("draft", "preview", "final", "production")
RANK = {name: position for position, name in enumerate(LEVELS)}
LIMIT_MAX = 50
_SPEC_FIELDS = frozenset(("pass", "min_tier", "limit"))
_KEY = re.compile(r"[a-z][a-z0-9_]{2,24}\Z")


def validate(spec):
    """Return ``(ok, reason)`` for a condition."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != _SPEC_FIELDS:
        return False, "bad_fields"
    key = spec.get("pass")
    if not isinstance(key, str) or not _KEY.match(key):
        return False, "bad_pass"
    tier = spec.get("min_tier")
    if not isinstance(tier, str) or tier not in RANK:
        return False, "bad_tier"
    limit = spec.get("limit")
    if isinstance(limit, bool) or not isinstance(limit, int):
        return False, "bad_limit"
    if limit < 1 or limit > LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(record):
    return {
        "id": record["id"],
        "ts": record["ts"],
        "pass": record["pass"],
        "tier": record["tier"],
        "tile": record["tile"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for an already validated condition."""
    meter = meter if meter is not None else Meter()
    key = spec["pass"]
    limit = spec["limit"]
    floor = RANK[spec["min_tier"]]
    cache_key = (key, spec["min_tier"], limit)

    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    records = index["records"]
    hits = []
    for record_id in index["postings"].get(key, ()):
        meter.charge(1)
        record = records[record_id]
        if index["ranks"][record_id] < floor:
            continue
        hits.append(_hit(record))
        if len(hits) == limit:
            break
    cache.put(cache_key, hits)
    return hits
