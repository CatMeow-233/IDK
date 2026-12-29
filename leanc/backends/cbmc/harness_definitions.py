from __future__ import annotations

from collections.abc import Iterable, Sequence

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.execution import STAGE, TOOL, ToolProblem, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.link_order import names_of_several_symbols, shared_names_of_library_helpers, split_names
from leanc.backends.cbmc.program_inputs import ProgramInputs, checked_program, preprocessed_harness
from leanc.backends.cbmc.shared_definitions import UnitTable, differing_definitions, external_definitions
from leanc.backends.cbmc.shared_types import constants_declared_as_variables, incompatible_declarations
from leanc.backends.cbmc.symbol_records import misread_unions
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.rules.union_arrays import MISREAD_UNION
from leanc.toolchain.context import BackendContext

__all__ = [
    "CONSTANT_RULE_ID",
    "DETACHED_NAME_RULE_ID",
    "HARNESS_DEFINITION_RULE_ID",
    "INCOMPATIBLE_RULE_ID",
    "RESERVED_NAME_RULE_ID",
    "SHARED_DEFINITION_RULE_ID",
    "UNION_RULE_ID",
    "cbmc_symbol_table",
    "constant_object_problem",
    "harness_symbol_table",
    "incompatible_declaration_problem",
    "linked_program_problem",
    "misread_union_problem",
    "shadowed_definition_problem",
    "shadowed_harness_definitions",
    "shared_definition_problem",
    "split_name_problem",
    "unit_symbol_tables",
]

HARNESS_DEFINITION_RULE_ID = "harness-definition-shadowed"
SHARED_DEFINITION_RULE_ID = "shared-definition-differs"
DETACHED_NAME_RULE_ID = "private-name-splits-shared-one"
RESERVED_NAME_RULE_ID = "shared-name-of-lean-c"
INCOMPATIBLE_RULE_ID = "incompatible-declarations"
CONSTANT_RULE_ID = "const-object-declared-without-const"
DETACHED_NAME = "a name that several files share is private in another file"
RESERVED_NAME = "several files share a name that begins with leanc_, as the names in the library text of Lean C do"
INCOMPATIBLE_TYPES = "files of the program declare one function or object with different types"
CONST_LEFT_OUT = "an object is const where it is defined and declared without const in another file"
SEVERAL_SYMBOLS = "CBMC has linked one name of the program as several functions or objects"
UNION_RULE_ID = "misread-union"
HARNESS_PART = "harness"
MAX_LISTED_NAMES = 5
NO_VERDICT = "no verdict is possible"
SHADOWED_CONSEQUENCE = (
    "CBMC keeps one body for a name that two translation units define and says nothing at its default verbosity, so "
    "the editable definition could replace the approved harness's function or object (an oracle, a helper, a table); "
    "remove it from the editable code, make it static, or rename it"
)
SHARED_CONSEQUENCE = (
    "CBMC keeps one body for all of them and says nothing, so the harness could run the editable meaning of an approved "
    "definition, or one editable file the meaning of another; an edit of the editable files can stop changing what the "
    "definition uses (its file-local names, objects, macros and types), otherwise make it static inline in the "
    "protected header"
)
DETACHED_CONSEQUENCE = (
    "CBMC joins the files one after another, and a name that is private in the one it reads first (static, a typedef, extern inline with a "
    "body) gives every later file its own function or object of that name instead of one for all, so a value that one file stores never "
    "reaches the code of another; no order of these files avoids it, rename the private one"
)
RESERVED_CONSEQUENCE = (
    "CBMC joins that text before the program, and a private name of the same spelling there would give every file its own function or object; "
    "rename yours"
)
INCOMPATIBLE_CONSEQUENCE = (
    "the machine code can then read another value than CBMC does, and C leaves most such calls and accesses undefined; let all of these "
    "files include one header with the declaration, and write the definition with a prototype"
)
CONSTANT_CONSEQUENCE = (
    "a store through the other declaration ends the program with a memory fault, and CBMC performs it without a message; declare the object "
    "const there too"
)


def shadowed_harness_definitions(harness: SymbolTable, editable: SymbolTable) -> list[str]:
    harness_defined = external_definitions(harness)
    editable_defined = external_definitions(editable)
    shadowed = []
    for name in sorted(harness_defined.keys() & editable_defined.keys()):
        in_harness, in_editable = harness_defined[name], editable_defined[name]
        if (in_harness.file, in_harness.line) != (in_editable.file, in_editable.line):
            shadowed.append(f"{name} (harness {in_harness.where()}, editable {in_editable.where()})")
    return shadowed


def _symbol_table_argv(ctx: BackendContext, units: tuple[str, ...]) -> list[str]:
    cbmc = ctx.tools.cbmc
    if not cbmc:
        raise ValueError("cbmc is not available (ctx.tools.cbmc is None)")
    return [cbmc, *units, *compile_translation(ctx.spec).semantic_args, *SHOW_SYMBOL_TABLE]


def cbmc_symbol_table(
    ctx: BackendContext, limits: Limits, units: tuple[str, ...], label: str, invocations: list[ToolInvocation]
) -> SymbolTable | ToolProblem:
    proc = ctx.run(_symbol_table_argv(ctx, units), limits=limits, cwd=snapshot_cwd(ctx))
    what = f"cbmc --show-symbol-table of the {label}"
    table = auxiliary_run_problem(what, proc, limits) or parse_symbol_table(proc.stdout)
    if isinstance(table, str):
        table = ToolProblem(Outcome.ERROR, f"{what}: {table}")
    log_name = ctx.log_name(STAGE, f"symbol table {label}") if isinstance(table, ToolProblem) else None
    invocations.append(proc.to_invocation(TOOL, ctx.run_dir, log_name))
    return table


def unit_symbol_tables(
    ctx: BackendContext, limits: Limits, inputs: ProgramInputs, invocations: list[ToolInvocation]
) -> tuple[UnitTable, list[UnitTable]] | ToolProblem:
    tables = []
    for unit in reversed(inputs.declaring_units):
        ctx.ahead(_symbol_table_argv(ctx, (unit,)), limits=limits, cwd=snapshot_cwd(ctx))
    *editable, harness = inputs.declaring_units
    sources = [source for source, _ in inputs.editable]
    for label, unit in ((HARNESS_PART, harness), *zip(sources, editable, strict=True)):
        table = cbmc_symbol_table(ctx, limits, (unit,), label, invocations)
        if isinstance(table, ToolProblem):
            return table
        tables.append(UnitTable(label, table))
    return tables[0], tables[1:]


def _definition_problem(
    ctx: BackendContext, rule_id: str, lead: str, found: list[str], consequence: str = "", closing: str = NO_VERDICT
) -> ToolProblem | None:
    if not found:
        return None
    shown = "; ".join(found[:MAX_LISTED_NAMES])
    more = f" (+{len(found) - MAX_LISTED_NAMES} more)" if len(found) > MAX_LISTED_NAMES else ""
    location = Location(file=ctx.spec.verification.harness) if ctx.spec.verification else None
    return ToolProblem(
        Outcome.ERROR,
        "; ".join(filter(None, [f"{lead}: {shown}{more}", consequence, closing])),
        [Diagnostic(tool=TOOL, rule_id=rule_id, severity="error", message=item, location=location) for item in found],
    )


def shadowed_definition_problem(ctx: BackendContext, harness: UnitTable, editable: list[UnitTable]) -> ToolProblem | None:
    found = [item for unit in editable for item in shadowed_harness_definitions(harness.symbols, unit.symbols)]
    lead = "editable code defines what the verification harness defines"
    return _definition_problem(ctx, HARNESS_DEFINITION_RULE_ID, lead, found, SHADOWED_CONSEQUENCE)


def shared_definition_problem(ctx: BackendContext, harness: UnitTable, editable: list[UnitTable]) -> ToolProblem | None:
    found = differing_definitions(harness, editable)
    lead = "a definition that several files compile does not mean the same in each of them"
    return _definition_problem(ctx, SHARED_DEFINITION_RULE_ID, lead, found, SHARED_CONSEQUENCE)


def misread_union_problem(ctx: BackendContext, tables: Iterable[SymbolTable]) -> ToolProblem | None:
    may_name_pointers = checked_program(ctx).union_owners.leave_the_names
    found = sorted({union for table in tables for union in misread_unions(table, may_name_pointers=may_name_pointers)})
    return _definition_problem(ctx, UNION_RULE_ID, MISREAD_UNION, found)


def split_name_problem(ctx: BackendContext, units_as_linked: Sequence[UnitTable]) -> ToolProblem | None:
    reserved = shared_names_of_library_helpers(units_as_linked)
    return _definition_problem(ctx, RESERVED_NAME_RULE_ID, RESERVED_NAME, reserved, RESERVED_CONSEQUENCE) or _definition_problem(
        ctx, DETACHED_NAME_RULE_ID, DETACHED_NAME, split_names(units_as_linked), DETACHED_CONSEQUENCE
    )


def incompatible_declaration_problem(ctx: BackendContext, units: Sequence[UnitTable]) -> ToolProblem | None:
    found = incompatible_declarations(units)
    return _definition_problem(ctx, INCOMPATIBLE_RULE_ID, INCOMPATIBLE_TYPES, found, INCOMPATIBLE_CONSEQUENCE, closing="")


def constant_object_problem(ctx: BackendContext, units: Sequence[UnitTable]) -> ToolProblem | None:
    return _definition_problem(ctx, CONSTANT_RULE_ID, CONST_LEFT_OUT, constants_declared_as_variables(units), CONSTANT_CONSEQUENCE)


def linked_program_problem(
    ctx: BackendContext, limits: Limits, units: tuple[str, ...], label: str, invocations: list[ToolInvocation]
) -> ToolProblem | None:
    table = cbmc_symbol_table(ctx, limits, units, label, invocations)
    if isinstance(table, ToolProblem):
        return table
    several = names_of_several_symbols(table)
    return misread_union_problem(ctx, [table]) or _definition_problem(ctx, DETACHED_NAME_RULE_ID, SEVERAL_SYMBOLS, several, DETACHED_CONSEQUENCE)


def harness_symbol_table(ctx: BackendContext, limits: Limits, invocations: list[ToolInvocation]) -> SymbolTable | ToolProblem:
    harness = preprocessed_harness(ctx, limits, invocations)
    if isinstance(harness, ToolProblem):
        return harness
    return cbmc_symbol_table(ctx, limits, (harness,), HARNESS_PART, invocations)
