from __future__ import annotations

import os
from dataclasses import dataclass

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL, ToolProblem
from leanc.backends.cbmc.harness_view import harness_view_argv
from leanc.backends.cbmc.operand_conversions import MAX_DUMP_BYTES, ClangRunner
from leanc.backends.clang import preprocess_argv
from leanc.backends.native_definitions import SAVE_TEMPS_PREFIXES
from leanc.backends.syntax_trees import AST_DUMP_FLAGS, MissingTree, unit_declarations
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.rules.clang_nodes import Unit
from leanc.rules.evaluation_order import UNFIXED_ORDER, expressions_cbmc_may_order_differently
from leanc.toolchain.context import BackendContext

__all__ = ["EVALUATION_ORDER_DETAIL", "NO_FIXED_ORDER_SHOWN", "OpenOrder", "check_evaluation_order"]

EVALUATION_ORDER_DETAIL = "evaluation_order"
EVALUATION_ORDER_RULE_ID = "evaluation-order"
NO_WARNINGS = "-Wno-everything"
NO_FIXED_ORDER_SHOWN = (
    "CBMC evaluates the parts of an expression in one order, C leaves most orders open, and Lean C could not show that no "
    "result depends on it, so this gate cannot pass"
)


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


def _tree_argv(preprocessing: list[str]) -> list[str]:
    *options, _, source = preprocessing
    return [*(option for option in options if not option.startswith(SAVE_TEMPS_PREFIXES)), NO_WARNINGS, *AST_DUMP_FLAGS, source]


def _line(ctx: BackendContext, file: str, offset: int) -> int:
    return (ctx.snapshot_dir / file).read_bytes().count(b"\n", 0, offset) + 1


def check_evaluation_order(ctx: BackendContext, limits: Limits, harness: str, run: ClangRunner) -> OpenOrder | ToolProblem:
    clang = str(ctx.tools.clang)
    dump_limits = Limits(timeout_s=limits.timeout_s, max_output_bytes=MAX_DUMP_BYTES)
    preprocessing = [preprocess_argv(clang, ctx, source) for source in ctx.spec.sources.editable]
    units: list[Unit] = []
    for argv in [*preprocessing, harness_view_argv(clang, ctx, harness)]:
        source = argv[-1]
        proc = run(f"clang syntax tree of {source}", _tree_argv(argv), dump_limits)
        declarations = unit_declarations(proc, source, ctx.snapshot_dir)
        if isinstance(declarations, MissingTree):
            outcome = Outcome.TIMEOUT if declarations.timed_out else Outcome.ERROR
            return ToolProblem(outcome, f"{declarations.problem}: {NO_FIXED_ORDER_SHOWN}")
        units.append(Unit(source, declarations))
    places = {(os.path.normpath(file), _line(ctx, file, offset)) for file, offset in expressions_cbmc_may_order_differently(units)}
    return OpenOrder(tuple(Location(file=file, line=line) for file, line in sorted(places)))
