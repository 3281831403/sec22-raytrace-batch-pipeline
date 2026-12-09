"""Key index over accepted records.

The index keeps the record payloads next to the key postings so a lookup can
materialise a hit without a second pass over the source.  Tier floors are
answered from per-rank buckets, which is why every record is filed under a
numeric rank at build time.

Serialisation writes the whole structure as JSON with one space of indentation:
easy to inspect by hand, which matters while the field names are still moving.
"""

from __future__ import annotations

import json
import time

from . import Meter

LEVELS = ("draft", "preview", "final", "production")

_RANK = {"draft": 0, "final": 2, "production": 3}

_MAGIC = "RA21"


def tier_rank(tier):
    """Numeric rank for a tier name; unknown names sort with the lowest."""
    return _RANK.get(tier, 0)


def _structure(records, postings):
    ranks = [tier_rank(record["tier"]) for record in records]
    by_sev = {rank: [] for rank in range(len(LEVELS))}
    for record, rank in zip(records, ranks):
        by_sev[rank].append(record["id"])
    return {
        "records": list(records),
        "ranks": ranks,
        "by_sev": by_sev,
        "postings": postings,
        "vocab": sorted(postings),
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
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "built_at": round(time.time(), 6),
        "records": index["records"],
        "postings": {key: sorted(ids) for key, ids in index["postings"].items()},
    }
    return json.dumps(payload, indent=1, sort_keys=True).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    records = payload["records"]
    postings = {key: list(ids) for key, ids in payload["postings"].items()}
    return _structure(records, postings)
