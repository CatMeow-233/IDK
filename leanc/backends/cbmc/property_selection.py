from __future__ import annotations

from collections.abc import Iterable, Sequence

from leanc.backends.cbmc.output import only_message_value

__all__ = ["SHOW_PROPERTIES_FLAG", "property_list", "selection_args", "unanswered_properties"]

SHOW_PROPERTIES_FLAG = "--show-properties"
PROPERTY_FLAG = "--property"
PROPERTIES_KEY = "properties"


def property_list(stdout: str) -> list[dict] | str:
    listed = only_message_value(stdout, PROPERTIES_KEY, list, "the property list")
    if isinstance(listed, str):
        return listed
    if not all(isinstance(entry, dict) and isinstance(entry.get("name"), str) for entry in listed):
        return "a listed property has no name"
    return listed


def selection_args(names: Iterable[str]) -> list[str]:
    return [part for name in names for part in (PROPERTY_FLAG, name)]


def unanswered_properties(results: Sequence[dict], selected: Sequence[str]) -> list[str]:
    return sorted(set(selected) - {str(result.get("property")) for result in results})
