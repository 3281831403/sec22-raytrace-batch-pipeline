"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: counters plus the busiest 瓦片.  It carries exactly eleven fixed columns
and no wall clock reading, which keeps two builds of the same batch rendering
to the same bytes.
"""

from __future__ import annotations

import json

TOP_TILES = 3


def _top_tiles(records):
    counts = {}
    for record in records:
        tile = record["tile"]
        counts[tile] = counts.get(tile, 0) + 1
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [
        {"tile": tile, "count": count}
        for tile, count in ordered[:TOP_TILES]
    ]


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache = state["cache"]
    records = state["records"]
    return {
        "accepted": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "records": len(records),
        "passes": len(state["index"]["vocab"]),
        "requests": int(stats.get("requests", 0)),
        "hits": int(stats.get("hits", 0)),
        "cache_hits": int(cache.hits),
        "cache_misses": int(cache.misses),
        "top_tiles": _top_tiles(records),
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)
