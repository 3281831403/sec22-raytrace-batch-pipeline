"""Condition validation and hit assembly.

A condition is ``{"pass", "min_tier", "limit"}`` and nothing else: any other
shape — a non-dict, a missing field, an extra field, a 通道 that is not a
canonical lower case name, a tier outside the ladder, a boolean or out of range
limit — is rejected before a lookup is attempted.  ``run`` itself re-checks the
condition so a rejected request never mutates counters, cache or payload.

Assembly reads the per-通道 floor list built by the index, which is already
ordered newest first and already narrowed to the tier floor, so a query costs
units proportional to the rows it returns rather than to the batch size.  The
cache key carries the floor as well as the 通道 and limit, so two conditions
that differ only in ``min_tier`` never collide.
"""

from __future__ import annotations

from . import Meter
from . import ingest as ingest_mod

LEVELS = ingest_mod.LEVELS
LIMIT_MAX = 50

_RANK = {"draft": 0, "preview": 1, "final": 2, "production": 3}
_KEY_FIELDS = frozenset(("pass", "min_tier", "limit"))


def validate(spec):
    """Return ``(ok, reason)`` for a condition."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != _KEY_FIELDS:
        return False, "bad_spec"
    key = spec["pass"]
    if not isinstance(key, str) or not ingest_mod._KEY.match(key):
        return False, "bad_pass"
    tier = spec["min_tier"]
    if not isinstance(tier, str) or tier not in _RANK:
        return False, "bad_tier"
    limit = spec["limit"]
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
    ok, _ = validate(spec)
    if not ok:
        return None
    meter = meter if meter is not None else Meter()
    key = spec["pass"]
    limit = spec["limit"]
    rank = _RANK[spec["min_tier"]]
    cache_key = (key, rank, limit)

    hits = cache.get(cache_key)
    if hits is not None:
        return list(hits)

    floor = index["floors"].get(key)
    if floor is None:
        assembled = []
    else:
        assembled = [_hit(record) for record in floor[rank][:limit]]
    meter.charge(len(assembled))
    cache.put(cache_key, assembled)
    return list(assembled)
