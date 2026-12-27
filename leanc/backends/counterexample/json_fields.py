from __future__ import annotations

from typing import Any

UNNAMED_MEMBER = "$anon"


def as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def named_member(member: Any) -> dict:
    found = as_dict(member)
    while str(found.get("name")).startswith(UNNAMED_MEMBER) and (inside := as_dict(as_dict(found.get("value")).get("member"))):
        found = inside
    return found
