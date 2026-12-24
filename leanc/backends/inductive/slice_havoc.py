from __future__ import annotations

from collections.abc import Iterable

from leanc.backends.cbmc.symbol_table import CPROVER_PREFIX
from leanc.lang.c_expr import ObjectUpto
from leanc.rules.loop_sites import MatchedLoop
from leanc.toolchain.context import leanc_runtime_dir

__all__ = ["SLICE_HAVOC", "slice_havoc"]

SLICE_HAVOC = f"{CPROVER_PREFIX}contracts_write_set_havoc_slice"
SLICE_HAVOC_FILE = "slice_havoc.c"


def slice_havoc(contracts: Iterable[MatchedLoop]) -> str:
    if not any(isinstance(target, ObjectUpto) for item in contracts for target in item.contract.assigns):
        return ""
    return (leanc_runtime_dir() / SLICE_HAVOC_FILE).read_text(encoding="utf-8")
