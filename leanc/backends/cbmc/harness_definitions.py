from __future__ import annotations

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.execution import STAGE, TOOL, ToolProblem, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.program_inputs import ProgramInputs, preprocessed_harness
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, Symbol, SymbolTable, parse_symbol_table
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

__all__ = [
    "HARNESS_DEFINITION_RULE_ID",
    "cbmc_symbol_table",
    "external_definitions",
    "harness_definition_problem",
    "harness_symbol_table",
    "shadowed_harness_definitions",
]

HARNESS_DEFINITION_RULE_ID = "harness-definition-shadowed"
HARNESS_PART = "harness"
EDITABLE_PART = "editable sources"
VERIFY_LABEL = "verify"
MAX_LISTED_NAMES = 5
SHADOWED_CONSEQUENCE = (
    "CBMC keeps one body for a name that two translation units define and says nothing at its default verbosity, so "
    "the editable definition could replace the approved harness's function or object (an oracle, a helper, a table); "
    "remove it from the editable code, make it static, or rename it"
)


def external_definitions(table: SymbolTable) -> dict[str, Symbol]:
    return {
        symbol.name: symbol
        for symbol in table.values()
        if symbol.is_global_name and not symbol.file_local and not symbol.is_type and symbol.real_file and symbol.defines
    }


def shadowed_harness_definitions(harness: SymbolTable, editable: SymbolTable) -> list[str]:
    harness_defined = external_definitions(harness)
    editable_defined = external_definitions(editable)
    shadowed = []
    for name in sorted(harness_defined.keys() & editable_defined.keys()):
        in_harness, in_editable = harness_defined[name], editable_defined[name]
        if (in_harness.file, in_harness.line) != (in_editable.file, in_editable.line):
            shadowed.append(f"{name} (harness {in_harness.where()}, editable {in_editable.where()})")
    return shadowed


def cbmc_symbol_table(
    ctx: BackendContext, limits: Limits, units: tuple[str, ...], label: str, invocations: list[ToolInvocation]
) -> SymbolTable | ToolProblem:
    cbmc = ctx.tools.cbmc
    if not cbmc:
        raise ValueError("cbmc is not available (ctx.tools.cbmc is None)")
    argv = [cbmc, *units, *compile_translation(ctx.spec).semantic_args, *SHOW_SYMBOL_TABLE]
    proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx))
    invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, f"symbol table {label}")))
    what = f"cbmc --show-symbol-table of the {label}"
    problem = auxiliary_run_problem(what, proc, limits)
    if problem is not None:
        return problem
    table = parse_symbol_table(proc.stdout)
    return ToolProblem(Outcome.ERROR, f"{what}: {table}") if isinstance(table, str) else table


def _mode_problem(
    ctx: BackendContext, limits: Limits, units: tuple[str, ...], mode: str, invocations: list[ToolInvocation]
) -> ToolProblem | None:
    harness = cbmc_symbol_table(ctx, limits, units[-1:], f"{HARNESS_PART} ({mode})", invocations)
    if isinstance(harness, ToolProblem):
        return harness
    editable = cbmc_symbol_table(ctx, limits, units[:-1], f"{EDITABLE_PART} ({mode})", invocations)
    if isinstance(editable, ToolProblem):
        return editable
    shadowed = shadowed_harness_definitions(harness, editable)
    if not shadowed:
        return None
    shown = "; ".join(shadowed[:MAX_LISTED_NAMES])
    more = f" (+{len(shadowed) - MAX_LISTED_NAMES} more)" if len(shadowed) > MAX_LISTED_NAMES else ""
    summary = f"editable code defines what the verification harness defines: {shown}{more}; {SHADOWED_CONSEQUENCE}; no verdict is possible"
    location = Location(file=ctx.spec.verification.harness) if ctx.spec.verification else None
    diagnostics = [
        Diagnostic(tool=TOOL, rule_id=HARNESS_DEFINITION_RULE_ID, severity="error", message=item, location=location)
        for item in shadowed
    ]
    return ToolProblem(Outcome.ERROR, summary, diagnostics)


def harness_definition_problem(
    ctx: BackendContext, limits: Limits, inputs: ProgramInputs, invocations: list[ToolInvocation]
) -> ToolProblem | None:
    return _mode_problem(ctx, limits, inputs.verify, VERIFY_LABEL, invocations)


def harness_symbol_table(ctx: BackendContext, limits: Limits, invocations: list[ToolInvocation]) -> SymbolTable | ToolProblem:
    harness = preprocessed_harness(ctx, limits, invocations)
    if isinstance(harness, ToolProblem):
        return harness
    return cbmc_symbol_table(ctx, limits, (harness,), HARNESS_PART, invocations)
