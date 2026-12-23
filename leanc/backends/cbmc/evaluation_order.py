from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.clang_nodes import Unit
from leanc.rules.evaluation_order import UNFIXED_ORDER, expressions_cbmc_may_order_differently

__all__ = ["EVALUATION_ORDER_DETAIL", "OpenOrder", "open_order"]

EVALUATION_ORDER_DETAIL = "evaluation_order"
EVALUATION_ORDER_RULE_ID = "evaluation-order"


@dataclass(frozen=True)
class OpenOrder:
    places: tuple[Location, ...]

    def listed(self) -> list[str]:
        return [place.short() for place in self.places]

    def gap_reasons(self) -> list[str]:
        if not self.places:
            return []
        shown = ", ".join(self.listed()[:MAX_LISTED_ITEMS])
        more = f" (+{len(self.places) - MAX_LISTED_ITEMS} more)" if len(self.places) > MAX_LISTED_ITEMS else ""
        return [f"{shown}{more}: {UNFIXED_ORDER}"]

    def diagnostics(self) -> list[Diagnostic]:
        return [
            Diagnostic(tool=TOOL, rule_id=EVALUATION_ORDER_RULE_ID, severity="warning", message=UNFIXED_ORDER, location=place)
            for place in self.places
        ]


def open_order(trees: Sequence[Unit]) -> OpenOrder:
    places = sorted(set(expressions_cbmc_may_order_differently(list(trees))))
    return OpenOrder(tuple(Location(file=file, line=line) for file, line in places))
