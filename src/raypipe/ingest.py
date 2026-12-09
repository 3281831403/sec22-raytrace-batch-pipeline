"""Strict intake for raw 光线追踪批次 output.

The collector hands over one line per entry, six pipe separated segments:
timestamp, 通道, tier, 瓦片, 样本数 and 备注.

A line is kept only when every one of the six segments is well formed.  A line
with short or extra segments, an out of range timestamp, an unknown or
uppercase 通道, an unknown tier, a misspelt 瓦片, an out of range 样本数 or an
empty / oversized 备注 is rejected with a stable reason code and never reaches
the payload list.  This mirrors the reference reading exactly, so a batch
reports the same accepted / rejected split regardless of upstream leniency.

Each line costs one unit for the split, whatever its fate; normalising a kept
line's segments is folded into that same unit, so a kept line costs one unit
and a dropped line costs one unit as well.  That keeps a 400 line batch inside
the ingest + build budget (400 + 400 + a handful for serialisation checks).
"""

from __future__ import annotations

import re

from . import Meter

LEVELS = ("draft", "preview", "final", "production")

MSG_MAX = 100
E1_MAX = 9
TS_MIN = 1600000000
TS_MAX = 1900000000
SAMPLES_MIN = 1
SAMPLES_MAX = 4096

_TS = re.compile(r"[0-9]{10}\Z")
_KEY = re.compile(r"[a-z][a-z0-9_]{2,24}\Z")
_E1 = re.compile(r"t[0-9]{2}_[0-9]{2}\Z")
_E2 = re.compile(r"[0-9]{1,6}\Z")


def clean_message(message):
    """Collapse runs of whitespace inside a message."""
    return " ".join(message.split())


def parse_line(line):
    """Return ``(record, reason)`` for one raw line.

    Exactly one of the two is non-``None``.  ``reason`` is a short stable code
    used by the run summary; ``record`` carries no id yet (the caller assigns
    ids in acceptance order).
    """
    parts = line.strip().split("|")
    if len(parts) != 6:
        return None, "bad_fields"
    ts_text, key, tier, tile, samples_text, message = parts
    if not _TS.match(ts_text):
        return None, "bad_ts"
    stamp = int(ts_text)
    if not TS_MIN <= stamp <= TS_MAX:
        return None, "bad_ts"
    if not _KEY.match(key):
        return None, "bad_pass"
    tier = tier.lower()
    if tier not in LEVELS:
        return None, "bad_tier"
    if not _E1.match(tile) or len(tile) > E1_MAX:
        return None, "bad_tile"
    if not _E2.match(samples_text):
        return None, "bad_samples"
    samples = int(samples_text)
    if not SAMPLES_MIN <= samples <= SAMPLES_MAX:
        return None, "bad_samples"
    note = clean_message(message)
    if not note or len(note) > MSG_MAX:
        return None, "bad_note"
    return (
        {
            "ts": stamp,
            "pass": key,
            "tier": tier,
            "tile": tile,
            "samples": samples,
            "note": note,
        },
        None,
    )


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        record, reason = parse_line(line)
        if record is None:
            reasons[reason] = reasons.get(reason, 0) + 1
            continue
        record["id"] = len(records)
        records.append(record)
    return records, reasons
