"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: counters plus the busiest 瓦片.  It has exactly eleven fields and no wall
clock reading, so replaying the same batch produces byte-identical text.
"""

from __future__ import annotations

import json


def _top_tiles(records, limit=3):
    counts = {}
    for record in records:
        tile = record["tile"]
        counts[tile] = counts.get(tile, 0) + 1
    # Busiest first, ties broken by name so the list is deterministic.
    ordered = sorted(counts, key=lambda tile: (-counts[tile], tile))
    return ordered[:limit]


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache_stats = state["cache"].stats()
    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    return {
        "accepted": accepted,
        "rejected": rejected,
        "reject_reasons": dict(sorted(stats.get("reject_reasons", {}).items())),
        "records": accepted,
        "passes": len(state["index"]["vocab"]),
        "requests": int(stats.get("requests", 0)),
        "hits": int(stats.get("hits", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_tiles": _top_tiles(state["records"]),
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False)
