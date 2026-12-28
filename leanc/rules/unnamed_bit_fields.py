from __future__ import annotations

import re
from collections import Counter

from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, ENUM_WORD, FIELD_DECL, INT, INTEGERS, UNSIGNED_INT, Wrap, constant_of, end_offset, nodes, source_offset, spelled_type,
)
from leanc.rules.inserted_checks import instead_of

__all__ = ["unnamed_bit_fields"]

_TYPE_RE, _END_RE = re.compile(rb"[\w\s$]+(?=:)"), re.compile(rb"\s*;")


def _unsigned_type(field: dict) -> str | None:
    spelled = spelled_type(field["type"])
    if spelled.startswith(f"{ENUM_WORD} "):
        return UNSIGNED_INT.name
    kind = INTEGERS.get(spelled)
    if kind is None or not kind.signed or constant_of(field) != 0:
        return None
    return UNSIGNED_INT.name if kind == INT else f"unsigned {kind.name.removeprefix('signed ')}"


def unnamed_bit_fields(root: dict, text: str) -> tuple[Wrap, ...]:
    data = text.encode("utf-8")
    fields = [node for node in nodes(root) if node["kind"] == FIELD_DECL and node.get(BIT_FIELD_MARK)]
    declared_at = Counter(map(source_offset, fields))
    found = []
    for field in (field for field in fields if "name" not in field):
        begin, unsigned = source_offset(field), _unsigned_type(field)
        spelled, stands_alone = _TYPE_RE.match(data, begin), declared_at[begin] == 1 and _END_RE.match(data, end_offset(field))
        if unsigned is not None and spelled is not None and stands_alone:
            found.append(instead_of(begin, spelled.end(), f"{unsigned} "))
    return tuple(found)
