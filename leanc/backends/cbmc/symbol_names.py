from __future__ import annotations

from collections.abc import Sequence

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.clang_nodes import Unit
from leanc.rules.symbol_names import names_cbmc_may_misread

__all__ = ["SYMBOL_NAME_RULE_ID", "misread_names"]

SYMBOL_NAME_RULE_ID = "symbol-name"


def _summary(found: Sequence[tuple[Location, str]], problem: str) -> str:
    shown = ", ".join(f"{place.short()} {name}" for place, name in found[:MAX_LISTED_ITEMS])
    more = f" (+{len(found) - MAX_LISTED_ITEMS} more)" if len(found) > MAX_LISTED_ITEMS else ""
    return f"{shown}{more}: {problem}"


def misread_names(trees: Sequence[Unit]) -> dict[str, list[Diagnostic]]:
    reasons: dict[str, list[Diagnostic]] = {}
    for problem, places in names_cbmc_may_misread(trees).items():
        found = [(Location(file=file, line=line), name) for (file, line), name in sorted(places.items())]
        if found:
            reasons[_summary(found, problem)] = [
                Diagnostic(tool=TOOL, rule_id=SYMBOL_NAME_RULE_ID, severity="warning", message=f"{name}: {problem}", location=place)
                for place, name in found
            ]
    return reasons
