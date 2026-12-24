from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.clang_nodes import Unit
from leanc.rules.evaluation_order import STORED_BY_MEMBER, UNFIXED_ORDER, expressions_cbmc_may_order_differently

__all__ = ["EVALUATION_ORDER_DETAIL", "EVALUATION_ORDER_RULE_ID", "OpenOrder", "open_order"]

EVALUATION_ORDER_DETAIL = "evaluation_order"
EVALUATION_ORDER_RULE_ID = "evaluation-order"


@dataclass(frozen=True)
class OpenPlace:
    location: Location
    rule: str
    clash: str = ""

    @property
    def problem(self) -> str:
        return f"it {self.clash}: {self.rule}" if self.clash else self.rule


@dataclass(frozen=True)
class OpenOrder:
    places: tuple[OpenPlace, ...]

    def listed(self) -> list[str]:
        return [place.location.short() for place in self.places]

    def gap_reasons(self) -> list[str]:
        by_rule = ([place for place in self.places if place.rule == rule] for rule in (UNFIXED_ORDER, STORED_BY_MEMBER))
        return [_summary(places) for places in by_rule if places]

    def diagnostics(self) -> list[Diagnostic]:
        return [
            Diagnostic(tool=TOOL, rule_id=EVALUATION_ORDER_RULE_ID, severity="warning", message=place.problem, location=place.location)
            for place in self.places
        ]


def _summary(places: list[OpenPlace]) -> str:
    shown = ", ".join(place.location.short() + (f" ({place.clash})" if place.clash else "") for place in places[:MAX_LISTED_ITEMS])
    more = f" (+{len(places) - MAX_LISTED_ITEMS} more)" if len(places) > MAX_LISTED_ITEMS else ""
    return f"{shown}{more}: {places[0].rule}"


def open_order(trees: Sequence[Unit]) -> OpenOrder:
    found = expressions_cbmc_may_order_differently(list(trees))
    unfixed = [OpenPlace(Location(file=file, line=line), UNFIXED_ORDER, clash) for (file, line), clash in sorted(found.unfixed.items())]
    stored = [OpenPlace(Location(file=file, line=line), STORED_BY_MEMBER) for file, line in sorted(found.stored_by_member)]
    return OpenOrder((*unfixed, *stored))
