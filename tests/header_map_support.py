from __future__ import annotations

import struct

HEADER_MAP_MAGIC = 0x686D6170
EMPTY_KEY = 0
HASH_FACTOR = 13
HASH_MASK = 0xFFFFFFFF
HEADER_SIZE = 24
BUCKET_SIZE = 12
HEADER_MAP_VERSION = 1


def _hash_key(key: str) -> int:
    return sum(ord(c.lower()) * HASH_FACTOR for c in key) & HASH_MASK


def header_map(entries: dict[str, str]) -> bytes:
    buckets = 1
    while buckets < 2 * len(entries):
        buckets *= 2
    strings = bytearray(b"\0")
    offsets: dict[str, int] = {}

    def intern(text: str) -> int:
        if text not in offsets:
            offsets[text] = len(strings)
            strings.extend(text.encode() + b"\0")
        return offsets[text]

    table = [(EMPTY_KEY, 0, 0)] * buckets
    longest = 0
    for key, value in entries.items():
        prefix, _, suffix = value.rpartition("/")
        slot = _hash_key(key) & (buckets - 1)
        while table[slot][0] != EMPTY_KEY:
            slot = (slot + 1) & (buckets - 1)
        table[slot] = (intern(key), intern(prefix + "/"), intern(suffix))
        longest = max(longest, len(value))
    strings_offset = HEADER_SIZE + BUCKET_SIZE * buckets
    out = struct.pack("<IHHIIII", HEADER_MAP_MAGIC, HEADER_MAP_VERSION, 0, strings_offset, len(entries), buckets, longest)
    for bucket in table:
        out += struct.pack("<III", *bucket)
    return out + bytes(strings)
