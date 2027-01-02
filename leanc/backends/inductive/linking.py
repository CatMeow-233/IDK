from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from pathlib import Path

from leanc.backends.cbmc.harness_definitions import UNION_RULE_ID
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.library_models import (
    ARGUMENT_RULES, ASSIGNED_RANGE_HOOK, MEMORY_HELPERS, array_check_model, called_library_functions, hidden_place_model,
    inductive_library, known_object_model,
)
from leanc.backends.cbmc.link_order import link_order
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.program_inputs import CPROVER_DECLARATION_RULE_ID, checked_program
from leanc.backends.cbmc.shared_definitions import UnitTable
from leanc.backends.cbmc.symbol_records import misread_unions
from leanc.backends.cbmc.symbol_table import CPROVER_DECLARATION_RULE, SymbolTable, cprover_declarations
from leanc.backends.inductive.annotation import EditableUnit
from leanc.backends.inductive.assigned_ranges import has_assigned_ranges
from leanc.backends.inductive.build_result import BuiltProgram, InductiveBuild
from leanc.backends.inductive.library_calls import refused_call_problem
from leanc.backends.inductive.linked_program import linked_program_problem
from leanc.backends.inductive.loops import (
    NO_CONTRACT_FOR_A_DO_LOOP, RUN_BY_A_CONTRACTED_LOOP, GotoLoop, instrument, listed_loops, residual_loops,
)
from leanc.backends.inductive.preprocess import PreprocessedUnit
from leanc.backends.inductive.problems import BuildProblem, inconclusive, refused, with_the_fence_named
from leanc.backends.inductive.program import (
    TRUSTED_HARNESS_STEM, TRUSTED_LIBRARY_STEM, TRUSTED_MODELS_STEM, BuildMode, LinkedProgram, TrustedUnit, compile_trusted, link_program,
    redefinition_problem, shared_name_problem, undeclared_problem, write_unit,
)
from leanc.backends.inductive.steps import StepRun, ToolSteps
from leanc.backends.inductive.symbols import CLAIMED_FUNCTION_RULE_ID, claimed_problems
from leanc.backends.inductive.type_names import compile_with_own_types
from leanc.foundation.reasons import Reason
from leanc.rules.library_models import BYTE_ARRAY_BUILT_INS, HAVOC_SLICE, HIDDEN_PLACE, LOCALE_CHANGERS, refused_models
from leanc.rules.loop_fronts import places_of_do_loops
from leanc.rules.named_arrays import ARRAY_CHECK_FUNCTIONS
from leanc.rules.object_lifetimes import goto_behind
from leanc.rules.pointer_stores import LostStore
from leanc.rules.pointer_uses import KNOWN_OBJECT_FUNCTIONS
from leanc.rules.preprocessor import Origin
from leanc.rules.union_arrays import MISREAD_UNION
from leanc.rules.unit_view import UnitView
from leanc.rules.writable_literals import LITERAL_TEST, literal_test
from leanc.specs.model import InductiveConfig
from leanc.toolchain.context import BackendContext

__all__ = ["ProgramLinker"]

SHARED_UNITS_DIR = "units"
INSTRUMENTED_PROGRAM = "dfcc.goto"


@dataclass
class ProgramLinker(ABC):
    ctx: BackendContext
    inductive: InductiveConfig
    steps: ToolSteps
    result: InductiveBuild
    root: Path
    pointer_checks: PointerChecks = PointerChecks.NONE
    lost_stores: frozenset[LostStore] = frozenset()
    editable: list[EditableUnit] = field(default_factory=list)
    harness: dict[BuildMode, PreprocessedUnit] = field(default_factory=dict)
    models_text: str = ""
    models_unit: TrustedUnit | None = None
    harness_units: dict[BuildMode, TrustedUnit] = field(default_factory=dict)
    literals: frozenset[str] | None = None
    blocks_of_bytes: bool = False
    run_by_loops: frozenset[str] = frozenset()
    written_types: list[SymbolTable] = field(default_factory=list)

    @property
    def claimed(self) -> list[str]:
        return list(self.inductive.functions)

    def mode_dir(self, mode: BuildMode) -> Path:
        return self.root / mode.value

    @abstractmethod
    def build_programs(self) -> BuildProblem | None: ...

    def build_with_blocks_of_bytes(self, steps: ToolSteps) -> BuildProblem | None:
        self.steps, self.blocks_of_bytes = steps, True
        return self.build_programs()

    def models(self, compiles: list[StepRun]) -> TrustedUnit | BuildProblem:
        if self.models_unit is None:
            path = write_unit(self.root / SHARED_UNITS_DIR, TRUSTED_MODELS_STEM, self.models_text)
            unit = compile_trusted(self.steps, BuildMode.VERIFY, path, compiles)
            if isinstance(unit, BuildProblem):
                return unit
            self.models_unit = unit
        return self.models_unit

    def trusted(self, mode: BuildMode, harness_text: str, compiles: list[StepRun]) -> list[TrustedUnit] | BuildProblem:
        models = self.models(compiles)
        if isinstance(models, BuildProblem):
            return models
        path = write_unit(self.mode_dir(mode), TRUSTED_HARNESS_STEM, harness_text)
        harness = compile_trusted(self.steps, mode, path, compiles)
        if isinstance(harness, BuildProblem):
            return harness
        self.harness_units[mode] = harness
        return [models, harness]

    def library(
        self, mode: BuildMode, trusted: list[TrustedUnit], tables: list[SymbolTable], units: list[Path], compiles: list[StepRun]
    ) -> TrustedUnit | BuildProblem:
        models, harness = trusted
        program = [harness.table, *tables]
        _, copy_models = called_library_functions([models.table])
        called, defined = called_library_functions(program)
        texts = [self.harness[mode].text, *(unit.pp for unit in self.editable)]
        inserted = {name for name in called & BYTE_ARRAY_BUILT_INS if all(name not in text for text in texts)}
        called -= inserted
        checked = called & (ARGUMENT_RULES | {HAVOC_SLICE} | refused_models(called)) or LOCALE_CHANGERS & (called | defined)
        if mode is BuildMode.VERIFY and checked:
            problem = refused_call_problem(self.steps, units, inserted)
            if problem is not None:
                return problem
        assigns_ranges = mode is BuildMode.VERIFY and has_assigned_ranges(self.result.contracts)
        library = inductive_library(called, defined, copy_models, object_sizes(program), assigns_ranges=assigns_ranges)
        self.result.library, self.result.tables = library.functions, tuple(program)
        text = library.text
        if library.with_blocks_of_bytes is not None:
            text = library.with_blocks_of_bytes() if self.blocks_of_bytes else text
            self.result.with_blocks_of_bytes = None if self.blocks_of_bytes else self.build_with_blocks_of_bytes
        literals = "" if self.literals is None else literal_test(self.literals)
        known_object = known_object_model(self.pointer_checks, self.literals or frozenset())
        checks, checking = (known_object, KNOWN_OBJECT_FUNCTIONS) if self.pointer_checks.are_made else ("", ())
        if self.lost_stores:
            checks, checking = checks + hidden_place_model(), (*checking, HIDDEN_PLACE)
        if not called.isdisjoint(ARRAY_CHECK_FUNCTIONS):
            checks, checking = checks + array_check_model(), (*checking, *ARRAY_CHECK_FUNCTIONS)
        path = write_unit(self.mode_dir(mode), TRUSTED_LIBRARY_STEM, text + literals + checks)
        assigning, testing = [ASSIGNED_RANGE_HOOK] if assigns_ranges else [], [LITERAL_TEST] if literals else []
        own = (*library.functions, *MEMORY_HELPERS, *checking, *assigning, *testing)
        return compile_trusted(self.steps, mode, path, compiles, own)

    def link(self, mode: BuildMode, harness_text: str, editable_texts: list[str]) -> LinkedProgram | BuildProblem:
        compiles: list[StepRun] = []
        trusted = self.trusted(mode, harness_text, compiles)
        if isinstance(trusted, BuildProblem):
            return trusted
        compiled = compile_with_own_types(
            self.steps, mode, self.mode_dir(mode), list(zip(self.editable, editable_texts)), self.result.names, trusted[-1].table,
            {item.site.file for item in self.result.contracts}, compiles,
        )
        if isinstance(compiled, BuildProblem):
            return compiled
        editable, tables = compiled.paths, compiled.tables
        self.written_types = compiled.with_written_types or self.written_types
        redefined = redefinition_problem(tables, mode, trusted)
        if redefined is not None:
            return redefined
        before = [UnitTable(unit.stem, unit.table) for unit in trusted]
        named = [UnitTable(unit.rel, table) for unit, table in zip(self.editable, tables)]
        order = link_order(named, before)
        written = [UnitTable(unit.rel, table) for unit, table in zip(self.editable, self.written_types)]
        misjoined = shared_name_problem([*before, *(named[position] for position in order)], [*before, *written])
        if misjoined is not None:
            return misjoined
        library = self.library(mode, trusted, tables, [trusted[-1].path, *editable], compiles)
        if isinstance(library, BuildProblem):
            return library
        as_linked = [editable[position] for position in order]
        return link_program(self.steps, mode, [*trusted, library], as_linked, self.ctx.spec.sources.editable, compiles)

    def checked_link(self, mode: BuildMode, harness_text: str, editable_texts: list[str]) -> LinkedProgram | BuildProblem:
        program = self.link(mode, harness_text, editable_texts)
        if isinstance(program, BuildProblem):
            return program
        claimed = claimed_problems(program.table, self.claimed, self.ctx.spec.sources.editable, self.inductive.harness)
        if claimed:
            return refused(CLAIMED_FUNCTION_RULE_ID, "the linked program does not bind the claimed functions and main() as required", claimed)
        declared = cprover_declarations(program.table)
        if declared:
            return refused(CPROVER_DECLARATION_RULE_ID, f"the linked {mode.value} program {CPROVER_DECLARATION_RULE}", declared)
        unions = misread_unions(program.table, may_name_pointers=checked_program(self.ctx).union_owners.leave_the_names)
        if unions:
            return refused(UNION_RULE_ID, MISREAD_UNION, unions)
        undeclared = undeclared_problem(program)
        return undeclared if undeclared is not None else program

    def at_the_written_goto(self, loop: GotoLoop) -> GotoLoop:
        found = filter(None, (goto_behind(Origin(loop.file, loop.line), unit.pp) for unit in self.editable))
        goto = next(found, None)
        return loop if goto is None else replace(loop, file=goto.file, line=goto.line)

    def described(self, loop: GotoLoop) -> str:
        if loop.is_in(self.inductive.harness):
            return f"{loop.describe()}{RUN_BY_A_CONTRACTED_LOOP}"
        do_loops = (places_of_do_loops(UnitView(unit.pp)) for unit in self.editable)
        is_a_do_loop = any(Origin(loop.file, loop.line) in places for places in do_loops)
        return f"{loop.describe()}{NO_CONTRACT_FOR_A_DO_LOOP if is_a_do_loop else ''}"

    def instrumented(self, program: LinkedProgram) -> BuiltProgram | BuildProblem:
        output = program.path.parent / INSTRUMENTED_PROGRAM
        bodiless = instrument(self.steps, f"{program.mode.value} dfcc", program.path, output)
        if isinstance(bodiless, BuildProblem):
            return with_the_fence_named(bodiless, self.result.trees)
        self.result.bodiless = tuple(dict.fromkeys([*self.result.bodiless, *bodiless]))
        loops = listed_loops(self.steps, f"{program.mode.value} loops", output)
        if isinstance(loops, BuildProblem):
            return loops
        residual = residual_loops(loops, self.inductive.harness, self.run_by_loops)
        if residual:
            shown = [self.described(self.at_the_written_goto(loop)) for loop in residual]
            in_the_harness = tuple(text for loop, text in zip(residual, shown) if loop.is_in(self.inductive.harness))
            return replace(_residual_problem(shown), in_the_harness=in_the_harness)
        problem = linked_program_problem(self.steps, program.path, program.table) if program.mode is BuildMode.VERIFY else None
        return problem or BuiltProgram(program.mode, program.path, output)


def _residual_problem(residual: list[str]) -> BuildProblem:
    return inconclusive(
        Reason.LOOP_WITHOUT_CONTRACT,
        "after loop-contract instrumentation these loops still have no contract, so CBMC is not run",
        residual,
    )
