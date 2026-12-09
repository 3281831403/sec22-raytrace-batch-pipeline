"""Key index over accepted records.

The index keeps the hit payloads next to the key postings so a lookup can
materialise a hit without a second pass over the source.  Tier floors are
answered from per-rank buckets, which are carved out of a single newest-first
ordering per 通道 at build time; a query then only touches the rows it will
return.

Serialisation is a compact, deterministic payload: no wall clock, interning
vocabularies and timestamp deltas keep a 400 record index well under the byte
budget, and building the same batch twice yields byte-identical output.
"""

from __future__ import annotations

import json

from . import Meter

LEVELS = ("draft", "preview", "final", "production")

_RANK = {"draft": 0, "preview": 1, "final": 2, "production": 3}

_MAGIC = "RA21"


def tier_rank(tier):
    """Numeric rank for a tier name; unknown names sort with the lowest."""
    return _RANK.get(tier, 0)


def _newest_first(record):
    return (-record["ts"], record["id"])


def _structure(records, postings):
    """Assemble the index, including one sorted floor list per 通道 and rank."""
    floors = {}
    for key, ids in postings.items():
        ordered = sorted((records[i] for i in ids), key=_newest_first)
        floors[key] = [[r for r in ordered if _RANK[r["tier"]] >= rank]
                       for rank in range(len(LEVELS))]
    return {
        "records": records,
        "postings": postings,
        "vocab": sorted(postings),
        "floors": floors,
    }


def build(records, meter=None):
    """Build the index; one unit is charged per record filed."""
    meter = meter if meter is not None else Meter()
    postings = {}
    for record in records:
        meter.charge(1)
        postings.setdefault(record["pass"], []).append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as deterministic bytes."""
    records = index["records"]
    passes = index["vocab"]
    tiers = list(LEVELS)
    tiles = sorted({record["tile"] for record in records})
    pass_at = {name: position for position, name in enumerate(passes)}
    tier_at = {name: position for position, name in enumerate(tiers)}
    tile_at = {name: position for position, name in enumerate(tiles)}

    base = records[0]["ts"] if records else 0
    deltas = []
    previous = base
    for record in records:
        deltas.append(record["ts"] - previous)
        previous = record["ts"]

    payload = [
        _MAGIC,
        base,
        passes,
        tiers,
        tiles,
        deltas,
        [pass_at[record["pass"]] for record in records],
        [tier_at[record["tier"]] for record in records],
        [tile_at[record["tile"]] for record in records],
    ]
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload[0] != _MAGIC:
        raise ValueError("unknown index payload")
    _, base, passes, tiers, tiles, deltas, pass_idx, tier_idx, tile_idx = payload
    records = []
    stamp = base
    for position, (delta, p, t, l) in enumerate(zip(deltas, pass_idx, tier_idx, tile_idx)):
        stamp += delta
        records.append(
            {
                "id": position,
                "ts": stamp,
                "pass": passes[p],
                "tier": tiers[t],
                "tile": tiles[l],
            }
        )
    postings = {}
    for record in records:
        postings.setdefault(record["pass"], []).append(record["id"])
    return _structure(records, postings)
