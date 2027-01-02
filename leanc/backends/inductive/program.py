from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from leanc.backends.cbmc.harness_definitions import (
    CONST_LEFT_OUT, CONSTANT_CONSEQUENCE, CONSTANT_RULE_ID, DETACHED_CONSEQUENCE, DETACHED_NAME, DETACHED_NAME_RULE_ID, INCOMPATIBLE_CONSEQUENCE,
    INCOMPATIBLE_RULE_ID, INCOMPATIBLE_TYPES, SEVERAL_SYMBOLS,
)
from leanc.backends.cbmc.link_order import names_of_several_symbols, split_names
from leanc.backends.cbmc.shared_definitions import UnitTable
from leanc.backends.cbmc.shared_types import constants_declared_as_variables, incompatible_declarations
from leanc.backends.cbmc.symbol_table import SymbolTable
from leanc.backends.inductive.link import Undeclared, compile_units, read_symbol_table, undeclared_functions
from leanc.backends.inductive.problems import BuildProblem, contract_rejected, inconclusive, refused, tool_error
from leanc.backends.inductive.steps import StepRun, ToolSteps, output_excerpt
from leanc.backends.inductive.symbols import (
    RENAME_REMEDY,
    UNLOCATED_RULE,
    capture_problems,
    redefined_trusted,
    trusted_definitions,
    unlocated_definitions,
)
from leanc.foundation.reasons import Reason

TRUSTED_MODELS_STEM = "trusted_0_models"
TRUSTED_HARNESS_STEM = "trusted_1_harness"
TRUSTED_LIBRARY_STEM = "trusted_2_library"
EDITABLE_STEM_FORMAT = "editable_{index:02d}"
UNIT_SUFFIX = ".i"
PROGRAM_SUFFIX = ".goto"
LINKED_PROGRAM = "program.goto"
EDITABLE_PROGRAM = "editable.goto"
REDEFINITION_RULE = (
    "editable code defines a name the trusted units (the inductive harness with its headers, the copy models) "
    "define, and goto-cc keeps one definition per name without a message, so the checked program is not the one "
    f"the files spell ({RENAME_REMEDY})"
)
BIT_FIELD_ERROR = "cannot take address of a bit field"
BIT_FIELD_ENTRY = (
    ". An assigns clause names a bit-field: CBMC forgets and compares whole bytes, so the field could keep its old value and another field of "
    "the same byte could change unseen; name the struct instead (*c for c->flag), and say in the invariant what its other members keep"
)


class BuildMode(str, Enum):
    VERIFY = "verify"
    VACUITY = "vacuity"


@dataclass(frozen=True)
class TrustedUnit:
    path: Path
    definitions: SymbolTable
    table: SymbolTable

    @property
    def stem(self) -> str:
        return self.path.stem


@dataclass(frozen=True)
class LinkedProgram:
    mode: BuildMode
    path: Path
    table: SymbolTable
    undeclared: tuple[Undeclared, ...] = ()


def _undeclared_in(runs: Sequence[StepRun]) -> tuple[Undeclared, ...]:
    found: dict[str, Undeclared] = {}
    for run in runs:
        for item in undeclared_functions(run):
            found.setdefault(item.function, item)
    return tuple(found.values())


def editable_stem(index: int) -> str:
    return EDITABLE_STEM_FORMAT.format(index=index)


def write_unit(directory: Path, stem: str, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{stem}{UNIT_SUFFIX}"
    path.write_text(text, encoding="utf-8")
    return path


def _compile_failure(run: StepRun, what: str) -> str:
    excerpt = output_excerpt(run.proc)
    return f"goto-cc could not compile {what} (exit code {run.proc.exit_code})" + (f": {excerpt}" if excerpt else "")


def _located_table(steps: ToolSteps, mode: BuildMode, unit: Path, what: str) -> SymbolTable | BuildProblem:
    table = read_symbol_table(steps, f"{mode.value} symbols {unit.stem}", unit.with_suffix(PROGRAM_SUFFIX))
    if isinstance(table, BuildProblem):
        return table
    unlocated = unlocated_definitions(table)
    if unlocated:
        return refused("unlocated-definition", f"{what} {UNLOCATED_RULE} ({mode.value} build)", unlocated)
    return table


def compile_trusted(
    steps: ToolSteps, mode: BuildMode, unit: Path, compiles: list[StepRun], library: Collection[str] = ()
) -> TrustedUnit | BuildProblem:
    output = unit.with_suffix(PROGRAM_SUFFIX)
    run = compile_units(steps, f"{mode.value} compile {unit.stem}", output, [unit])
    compiles.append(run)
    problem = steps.run_problem(run)
    if problem is not None:
        return problem
    if run.proc.exit_code != 0:
        return tool_error(_compile_failure(run, f"the trusted unit {unit.stem} on its own"))
    if library:
        table = read_symbol_table(steps, f"{mode.value} symbols {unit.stem}", output)
    else:
        table = _located_table(steps, mode, unit, f"the trusted unit {unit.stem}")
    if isinstance(table, BuildProblem):
        return table
    definitions = {name: table[name] for name in library} if library else trusted_definitions(table, unit.stem)
    return TrustedUnit(unit, definitions, table)


def compile_editable(
    steps: ToolSteps, mode: BuildMode, units: Sequence[Path], contracted: bool, compiles: list[StepRun]
) -> BuildProblem | None:
    output = units[0].parent / EDITABLE_PROGRAM
    run = compile_units(steps, f"{mode.value} compile editable", output, units)
    compiles.append(run)
    problem = steps.run_problem(run)
    if problem is not None or run.proc.exit_code == 0:
        return problem
    summary = _compile_failure(run, "the editable sources with the inserted loop clauses")
    if contracted:
        return contract_rejected(f"{summary}{BIT_FIELD_ENTRY if BIT_FIELD_ERROR in summary else ''}")
    return tool_error(summary)


def _editable_unit_table(steps: ToolSteps, mode: BuildMode, unit: Path, compiles: list[StepRun]) -> SymbolTable | BuildProblem:
    output = unit.with_suffix(PROGRAM_SUFFIX)
    run = compile_units(steps, f"{mode.value} compile {unit.stem}", output, [unit])
    compiles.append(run)
    problem = steps.run_problem(run)
    if problem is not None:
        return problem
    if run.proc.exit_code != 0:
        return tool_error(_compile_failure(run, f"the editable unit {unit.stem} on its own"))
    return _located_table(steps, mode, unit, f"the editable unit {unit.stem}")


def editable_tables(
    steps: ToolSteps, mode: BuildMode, editable: Sequence[Path], compiles: list[StepRun]
) -> list[SymbolTable] | BuildProblem:
    tables: list[SymbolTable] = []
    for unit in editable:
        table = _editable_unit_table(steps, mode, unit, compiles)
        if isinstance(table, BuildProblem):
            return table
        tables.append(table)
    return tables


def redefinition_problem(tables: Sequence[SymbolTable], mode: BuildMode, trusted: Sequence[TrustedUnit]) -> BuildProblem | None:
    definitions = [unit.definitions for unit in trusted]
    redefined = [problem for table in tables for problem in redefined_trusted(table, definitions)]
    if not redefined:
        return None
    return refused("trusted-name-redefined", f"{REDEFINITION_RULE} ({mode.value} build)", redefined)


def shared_name_problem(units_as_linked: Sequence[UnitTable], with_written_types: Sequence[UnitTable]) -> BuildProblem | None:
    for rule_id, lead, consequence, found in (
        (DETACHED_NAME_RULE_ID, DETACHED_NAME, DETACHED_CONSEQUENCE, split_names(units_as_linked)),
        (INCOMPATIBLE_RULE_ID, INCOMPATIBLE_TYPES, INCOMPATIBLE_CONSEQUENCE, incompatible_declarations(with_written_types)),
        (CONSTANT_RULE_ID, CONST_LEFT_OUT, CONSTANT_CONSEQUENCE, constants_declared_as_variables(with_written_types)),
    ):
        if found:
            return refused(rule_id, f"{lead}; {consequence}", found)
    return None


def link_program(
    steps: ToolSteps,
    mode: BuildMode,
    trusted: Sequence[TrustedUnit],
    editable: Sequence[Path],
    editable_files: Sequence[str],
    compiles: list[StepRun],
) -> LinkedProgram | BuildProblem:
    output = editable[0].parent / LINKED_PROGRAM if editable else trusted[-1].path.parent / LINKED_PROGRAM
    run = compile_units(steps, f"{mode.value} link", output, [*(unit.path for unit in trusted), *editable])
    compiles.append(run)
    problem = steps.run_problem(run)
    if problem is not None:
        return problem
    if run.proc.exit_code != 0:
        return tool_error(_compile_failure(run, "the trusted units linked with the editable sources"))
    table = read_symbol_table(steps, f"{mode.value} symbols linked", output)
    if isinstance(table, BuildProblem):
        return table
    captured = capture_problems(table, [unit.definitions for unit in trusted], editable_files)
    if captured:
        return refused("trusted-symbol", "the linked program breaks the trusted-symbol rules (a trusted name redefined, renamed or rebound, or an editable leanc_ name)", captured)
    several = names_of_several_symbols(table)
    if several:
        return refused(DETACHED_NAME_RULE_ID, f"{SEVERAL_SYMBOLS}; {DETACHED_CONSEQUENCE}", several)
    return LinkedProgram(mode, output, table, _undeclared_in(compiles))


def undeclared_problem(program: LinkedProgram) -> BuildProblem | None:
    if not program.undeclared:
        return None
    details = [
        f"{item.location.short()}: {item.function}" if item.location else item.function for item in program.undeclared
    ]
    return inconclusive(
        Reason.UNDECLARED_FUNCTION,
        "goto-cc reports calls of undeclared functions; CBMC types them as returning int, so an input generated by "
        "such a call covers only part of its type's range",
        details,
    )
