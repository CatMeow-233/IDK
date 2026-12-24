from __future__ import annotations

from collections.abc import Iterable, Iterator

from leanc.backends.cbmc.symbol_table import CPROVER_PREFIX
from leanc.backends.inductive.findings import Finding
from leanc.foundation.reasons import Reason
from leanc.lang.c_expr import ObjectUpto
from leanc.rules.loop_contracts import LoopContract
from leanc.rules.loop_sites import MatchedLoop
from leanc.toolchain.context import leanc_runtime_dir

__all__ = ["COMPLETENESS_CHECK", "SLICE_HAVOC", "incomplete_ranges", "slice_havoc"]

SLICE_HAVOC = f"{CPROVER_PREFIX}contracts_write_set_havoc_slice"
SLICE_HAVOC_FILE = "slice_havoc.c"
COMPLETENESS_CHECK = f"{SLICE_HAVOC}.assertion.1"
INCOMPLETE = (
    "CBMC cannot make every byte of a range in an assigns clause arbitrary, so its proof of the loop would cover too few states; "
    "name the array itself instead of the range (s->buf, m[row]), or the whole object. Ranges: "
)


def _ranges(contracts: Iterable[MatchedLoop]) -> Iterator[tuple[LoopContract, ObjectUpto]]:
    for item in contracts:
        yield from ((item.contract, target) for target in item.contract.assigns if isinstance(target, ObjectUpto))


def slice_havoc(contracts: Iterable[MatchedLoop]) -> str:
    if not any(_ranges(contracts)):
        return ""
    return (leanc_runtime_dir() / SLICE_HAVOC_FILE).read_text(encoding="utf-8")


def incomplete_ranges(failed: Iterable[dict], contracts: Iterable[MatchedLoop]) -> list[Finding]:
    if all(result.get("property") != COMPLETENESS_CHECK for result in failed):
        return []
    listed = ", ".join(f"{contract.location}: {target.render()}" for contract, target in _ranges(contracts))
    return [Finding(Reason.CONTRACT_REJECTED, INCOMPLETE + listed)]
