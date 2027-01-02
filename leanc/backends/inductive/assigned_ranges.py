from __future__ import annotations

from collections.abc import Iterable, Iterator

from leanc.backends.cbmc.library_models import ASSIGNED_RANGE_HOOK
from leanc.backends.inductive.findings import Finding
from leanc.foundation.reasons import Reason
from leanc.lang.c_expr import ObjectUpto
from leanc.rules.loop_contracts import LoopContract
from leanc.rules.loop_sites import MatchedLoop

__all__ = ["COMPLETENESS_CHECK", "has_assigned_ranges", "incomplete_ranges"]

COMPLETENESS_CHECK = f"{ASSIGNED_RANGE_HOOK}.assertion.1"
INCOMPLETE = (
    "CBMC cannot make every byte of a range in an assigns clause arbitrary, so its proof of the loop would cover too few states; "
    "name the array itself instead of the range (s->buf, m[row]), or the whole object. Ranges: "
)


def _ranges(contracts: Iterable[MatchedLoop]) -> Iterator[tuple[LoopContract, ObjectUpto]]:
    for item in contracts:
        yield from ((item.contract, target) for target in item.contract.assigns if isinstance(target, ObjectUpto))


def has_assigned_ranges(contracts: Iterable[MatchedLoop]) -> bool:
    return any(_ranges(contracts))


def incomplete_ranges(failed: Iterable[dict], contracts: Iterable[MatchedLoop]) -> list[Finding]:
    if all(result.get("property") != COMPLETENESS_CHECK for result in failed):
        return []
    listed = ", ".join(f"{contract.location}: {target.render()}" for contract, target in _ranges(contracts))
    return [Finding(Reason.CONTRACT_REJECTED, INCOMPLETE + listed, rule_id="assigned-range")]
