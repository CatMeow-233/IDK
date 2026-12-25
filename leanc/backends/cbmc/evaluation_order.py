from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import Wrap
from leanc.rules.evaluation_order import STORED_BY_MEMBER, UNFIXED_ORDER, OrderCheck, expressions_cbmc_may_order_differently
from leanc.rules.inserted_checks import OPEN_ORDER, REPLACED_MEMBER

__all__ = ["EVALUATION_ORDER_DETAIL", "EVALUATION_ORDER_RULE_ID", "RULE_OF_A_FAILURE", "OpenOrder", "open_order"]

EVALUATION_ORDER_DETAIL = "evaluation_order"
EVALUATION_ORDER_RULE_ID = "evaluation-order"
RULE_OF_A_FAILURE = {OPEN_ORDER: UNFIXED_ORDER, REPLACED_MEMBER: STORED_BY_MEMBER}


@dataclass(frozen=True)
class OpenPlace:
    location: Location
    rule: str
    clash: str = ""

    @property
    def problem(self) -> str:
        return f"it {self.clash}: {self.rule}" if self.clash else self.rule


def _open_places(checks: Iterable[OrderCheck]) -> list[OpenPlace]:
    found = dict.fromkeys((*check.place, RULE_OF_A_FAILURE[check.failure], check.clash if check.failure == OPEN_ORDER else "") for check in checks)
    return [OpenPlace(Location(file=file, line=line), rule, clash) for file, line, rule, clash in found]


@dataclass(frozen=True)
class OpenOrder:
    places: tuple[OpenPlace, ...]
    checks: tuple[OrderCheck, ...] = field(default=(), repr=False)

    def checks_in(self, unit: str) -> tuple[Wrap, ...]:
        return tuple(check.wrap for check in self.checks if check.unit == unit)

    @property
    def inserted(self) -> frozenset[str]:
        return frozenset(check.key for check in self.checks)

    def without_a_check(self, inserted: Collection[str], unit_with_checks: str) -> OpenOrder:
        missing = [check for check in self.checks if check.unit != unit_with_checks and check.key not in inserted]
        return OpenOrder((*self.places, *_open_places(missing)), self.checks)

    def failed(self, results: Iterable[dict]) -> OpenOrder:
        places: list[OpenPlace] = []
        for result in results:
            location, failure = location_from_cbmc(result.get("sourceLocation")) or Location(), result["description"]
            found = [check for check in self.checks if check.place == (location.file, location.line) and check.failure == failure]
            places += _open_places(found) if found else [OpenPlace(location, RULE_OF_A_FAILURE[failure])]
        return OpenOrder(tuple(place for at, place in enumerate(places) if place not in places[:at]))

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
    return OpenOrder((*unfixed, *stored), found.checks)
