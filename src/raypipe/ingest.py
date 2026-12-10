"""Intake for raw 光线追踪批次 output.

The collector hands over one text line per entry, six pipe separated segments:
timestamp, 通道, tier, 瓦片, 样本数 and 备注.  Intake is strict: a line is
accepted only when all six segments are present and well formed, otherwise it
is rejected under a short reason code and never reaches the payload list.

Each processed line is charged one unit, whether it is accepted or rejected.

Repeated string values (通道, tier, 瓦片, 备注) are interned while parsing, so a
large batch keeps one shared copy of each distinct value instead of one copy
per line; this keeps the peak footprint flat when the collector replays a busy
hour.
"""

from __future__ import annotations

import re

from . import Meter

LEVELS = ("draft", "preview", "final", "production")
RANK = {name: position for position, name in enumerate(LEVELS)}

TS_MIN = 1600000000
TS_MAX = 1900000000
SAMPLES_MIN = 1
SAMPLES_MAX = 4096
MSG_MAX = 100

_TS = re.compile(r"[0-9]{10}\Z")
_KEY = re.compile(r"[a-z][a-z0-9_]{2,24}\Z")
_E1 = re.compile(r"t[0-9]{2}_[0-9]{2}\Z")
_E2 = re.compile(r"[0-9]{1,6}\Z")


def clean_message(message):
    """Collapse runs of whitespace inside a message."""
    return " ".join(message.split())


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the
    number of lines dropped for it; ids are assigned in acceptance order
    starting at 0.  Every processed line, kept or dropped, costs one unit.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    interned = {}

    def share(value):
        seen = interned.get(value)
        if seen is None:
            interned[value] = value
            return value
        return seen

    def reject(code):
        reasons[code] = reasons.get(code, 0) + 1

    for line in lines:
        meter.charge(1)
        parts = line.strip().split("|")
        if len(parts) != 6:
            reject("bad_fields")
            continue
        ts_text, key, tier, tile, samples_text, message = parts

        if not _TS.match(ts_text):
            reject("bad_ts")
            continue
        stamp = int(ts_text)
        if not TS_MIN <= stamp <= TS_MAX:
            reject("bad_ts")
            continue

        if not _KEY.match(key):
            reject("bad_pass")
            continue

        tier = tier.lower()
        if tier not in RANK:
            reject("bad_tier")
            continue

        if not _E1.match(tile):
            reject("bad_tile")
            continue

        if not _E2.match(samples_text):
            reject("bad_samples")
            continue
        samples = int(samples_text)
        if not SAMPLES_MIN <= samples <= SAMPLES_MAX:
            reject("bad_samples")
            continue

        note = clean_message(message)
        if not note or len(note) > MSG_MAX:
            reject("bad_note")
            continue

        records.append(
            {
                "id": len(records),
                "ts": stamp,
                "pass": share(key),
                "tier": share(tier),
                "tile": share(tile),
                "samples": samples,
                "note": share(note),
            }
        )
    return records, reasons
