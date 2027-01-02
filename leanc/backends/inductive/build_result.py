from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from leanc.backends.cbmc.evaluation_order import OpenOrder
from leanc.backends.cbmc.library_models import RefusedCall
from leanc.backends.cbmc.symbol_table import SymbolTable
from leanc.backends.cbmc.text_agreement import ClangView
from leanc.backends.cbmc.vacuity_divergence import ReachSite
from leanc.backends.inductive.harness_calls import CallSite, ReturnKind
from leanc.backends.inductive.loop_state import LOOP_STATE_DETAIL
from leanc.backends.inductive.problems import BuildProblem
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.models import ToolInvocation
from leanc.foundation.runner import Limits
from leanc.rules.clang_nodes import Unit
from leanc.rules.loop_names import LoopNames
from leanc.rules.loop_sites import FunctionEntry, MatchedLoop

__all__ = ["BuiltProgram", "InductiveBuild"]


@dataclass(frozen=True)
class BuiltProgram:
    mode: BuildMode
    linked: Path
    instrumented: Path


@dataclass
class InductiveBuild:
    problem: BuildProblem | None = None
    invocations: list[ToolInvocation] = field(default_factory=list)
    argv: dict[str, list[str]] = field(default_factory=dict)
    contracts: tuple[MatchedLoop, ...] = ()
    claimed_calls: tuple[CallSite, ...] = ()
    entries: tuple[FunctionEntry, ...] = ()
    harness_assumptions: tuple[str, ...] = ()
    editable_assumptions: dict[str, list[str]] = field(default_factory=dict)
    harness_unit: str = ""
    returns: Mapping[str, ReturnKind] = field(default_factory=dict)
    function_probes: tuple[str, ...] = ()
    loop_probes: tuple[str, ...] = ()
    return_probes: tuple[str, ...] = ()
    reach_sites: tuple[ReachSite, ...] = ()
    verify: BuiltProgram | None = None
    vacuity: BuiltProgram | None = None
    bodiless: tuple[str, ...] = ()
    unchecked_loop_state: tuple[str, ...] = ()
    cprover: str = ""
    harness_text: str = ""
    trees: tuple[Unit, ...] = ()
    names: LoopNames = field(default_factory=LoopNames)
    order: OpenOrder = OpenOrder(())
    library: tuple[str, ...] = ()
    limits: Limits | None = None
    harness_view: ClangView | None = None
    with_blocks_of_bytes: Callable[[ToolSteps], BuildProblem | None] | None = None
    tables: tuple[SymbolTable, ...] = ()

    @property
    def refused_calls(self) -> tuple[RefusedCall, ...]:
        return () if self.problem is None else self.problem.refused_calls

    @property
    def built(self) -> bool:
        return self.problem is None and self.verify is not None and self.vacuity is not None

    def details(self) -> dict[str, Any]:
        return {
            "cprover": self.cprover,
            "argv": dict(self.argv),
            "harness_text": self.harness_text,
            "library_models": {"own": list(self.library), "refused": [call.detail() for call in self.refused_calls]},
            "contracts": [item.contract.location for item in self.contracts],
            "claimed_calls": [{"function": call.function, "location": call.where} for call in self.claimed_calls],
            "probes": {
                "function": list(self.function_probes),
                "loop": list(self.loop_probes),
                "return": list(self.return_probes),
            },
            "unmodelled_bodiless_after_dfcc": list(self.bodiless),
            LOOP_STATE_DETAIL: list(self.unchecked_loop_state),
        }
