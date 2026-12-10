"""Key index over accepted records.

The index keeps the record payloads next to the key postings so a lookup only
touches the postings of one 通道 instead of scanning every record.  Every
record is filed under a numeric tier rank at build time, and each posting list
is ordered newest first (timestamp descending, id ascending on a tie) so a
query walks its candidates in final order and can stop at the limit.

Serialisation uses a compact, deterministic binary layout with interned string
tables; it contains no wall clock readings, so the same batch always produces
identical bytes.
"""

from __future__ import annotations

import struct

from . import Meter

LEVELS = ("draft", "preview", "final", "production")

_RANK = {name: position for position, name in enumerate(LEVELS)}

_MAGIC = b"RA21"
_VERSION = 2
# flag bits in the header flags byte
_FLAG_WIDE_TS = 1
_FLAG_WIDE_NOTE = 2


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
    for ids in postings.values():
        ids.sort(key=lambda rid: (-records[rid]["ts"], rid))
    return _structure(records, postings)


def _encode_table(values):
    chunks = []
    for value in sorted(values):
        raw = value.encode("utf-8")
        chunks.append(struct.pack("<H", len(raw)))
        chunks.append(raw)
    return b"".join(chunks)


def serialize(index):
    """Write the index out as deterministic compact bytes."""
    records = index["records"]
    pass_table = sorted({record["pass"] for record in records})
    tile_table = sorted({record["tile"] for record in records})
    note_table = sorted({record["note"] for record in records})
    pass_id = {value: position for position, value in enumerate(pass_table)}
    tile_id = {value: position for position, value in enumerate(tile_table)}
    note_id = {value: position for position, value in enumerate(note_table)}

    flags = 0
    if len(note_table) > 255:
        flags |= _FLAG_WIDE_NOTE

    timestamps = [record["ts"] for record in records]
    base_ts = timestamps[0] if timestamps else 0
    deltas = [stamp - base_ts for stamp in timestamps]
    if any(delta < 0 or delta > 65535 for delta in deltas):
        flags |= _FLAG_WIDE_TS

    out = [
        _MAGIC,
        struct.pack("<BBHHHH", _VERSION, flags, len(records),
                    len(pass_table), len(tile_table), len(note_table)),
    ]
    if not (flags & _FLAG_WIDE_TS):
        out.append(struct.pack("<I", base_ts))
    out.append(_encode_table(pass_table))
    out.append(_encode_table(tile_table))
    out.append(_encode_table(note_table))

    note_pack = "<H" if flags & _FLAG_WIDE_NOTE else "<B"
    for record, delta in zip(records, deltas):
        if flags & _FLAG_WIDE_TS:
            ts_blob = struct.pack("<I", record["ts"])
        else:
            ts_blob = struct.pack("<H", delta)
        out.append(
            ts_blob
            + struct.pack(
                "<HBBB",
                record["samples"],
                tier_rank(record["tier"]),
                pass_id[record["pass"]],
                tile_id[record["tile"]],
            )
            + struct.pack(note_pack, note_id[record["note"]])
        )

    # postings are derivable from the records on load, so they are not stored
    return b"".join(out)


def _decode_table(blob, offset, count):
    values = []
    for _ in range(count):
        (length,) = struct.unpack_from("<H", blob, offset)
        offset += 2
        values.append(blob[offset:offset + length].decode("utf-8"))
        offset += length
    return values, offset


def deserialize(data):
    """Rebuild an index from :func:`serialize` output.

    Any malformed or truncated payload raises :class:`ValueError`.
    """
    try:
        return _deserialize(data)
    except (struct.error, IndexError, UnicodeDecodeError) as exc:
        raise ValueError("malformed index payload") from exc


def _deserialize(data):
    if data[:4] != _MAGIC:
        raise ValueError("unknown index payload")
    if len(data) < 4 + struct.calcsize("<BBHHHH"):
        raise ValueError("truncated index payload")
    version, flags, n_records, n_pass, n_tile, n_note = struct.unpack_from(
        "<BBHHHH", data, 4
    )
    if version != _VERSION:
        raise ValueError("unsupported index version")
    offset = 4 + struct.calcsize("<BBHHHH")

    if not (flags & _FLAG_WIDE_TS):
        (base_ts,) = struct.unpack_from("<I", data, offset)
        offset += 4
    else:
        base_ts = 0

    pass_table, offset = _decode_table(data, offset, n_pass)
    tile_table, offset = _decode_table(data, offset, n_tile)
    note_table, offset = _decode_table(data, offset, n_note)

    note_size = 2 if flags & _FLAG_WIDE_NOTE else 1
    record_size = (4 if flags & _FLAG_WIDE_TS else 2) + 5 + note_size
    rank_tier = {position: name for position, name in enumerate(LEVELS)}

    records = []
    for position in range(n_records):
        start = offset + position * record_size
        if flags & _FLAG_WIDE_TS:
            (stamp,) = struct.unpack_from("<I", data, start)
            cursor = start + 4
        else:
            (delta,) = struct.unpack_from("<H", data, start)
            stamp = base_ts + delta
            cursor = start + 2
        samples, rank, pass_idx, tile_idx = struct.unpack_from("<HBBB", data, cursor)
        cursor += 5
        if note_size == 2:
            (note_idx,) = struct.unpack_from("<H", data, cursor)
        else:
            (note_idx,) = struct.unpack_from("<B", data, cursor)
        records.append(
            {
                "id": position,
                "ts": stamp,
                "pass": pass_table[pass_idx],
                "tier": rank_tier[rank],
                "tile": tile_table[tile_idx],
                "samples": samples,
                "note": note_table[note_idx],
            }
        )

    postings = {}
    for record in records:
        postings.setdefault(record["pass"], []).append(record["id"])
    for ids in postings.values():
        ids.sort(key=lambda rid: (-records[rid]["ts"], rid))
    return _structure(records, postings)
