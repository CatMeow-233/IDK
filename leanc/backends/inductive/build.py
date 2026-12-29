from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from leanc.backends.cbmc.front_end_words import DIVERGENT_WORDS, front_end_words
from leanc.backends.cbmc.harness import find_probes
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.library_models import (
    ARGUMENT_RULES, ASSIGNED_RANGE_HOOK, MEMORY_HELPERS, array_check_model, called_library_functions, hidden_place_model, inductive_library,
    known_object_model,
)
from leanc.backends.cbmc.link_order import link_order
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.program_inputs import checked_program
from leanc.backends.cbmc.shared_definitions import UnitTable
from leanc.backends.cbmc.symbol_records import misread_unions
from leanc.backends.cbmc.symbol_table import CPROVER_DECLARATION_RULE, SymbolTable, cprover_declarations
from leanc.backends.cbmc.vacuity_divergence import DIVERGENCE_RULE, reach_sites, vacuity_divergence
from leanc.backends.inductive.annotation import (
    EditableUnit,
    claimed_entries,
    function_probe_labels,
    loop_probe_labels,
    match_contracts,
    vacuity_text,
    verify_text,
    with_clause_pointers_checked,
)
from leanc.backends.inductive.build_result import BuiltProgram, InductiveBuild
from leanc.backends.inductive.cbmc_only_words import (
    WORD_RULE,
    cbmc_only_word_problems,
    compiler_names_for,
    gcc_names_for,
)
from leanc.backends.inductive.editable_entry import editable_includes, entry_flags, uninstrumented_functions
from leanc.backends.inductive.editable_objects import editable_constant_objects, harness_constant_problems
from leanc.backends.inductive.harness_calls import (
    ENTRY_POINT,
    HarnessLayout,
    harness_layout,
    instrumented_harness,
    reserved_identifier_problems,
    return_probe_label,
    body_references,
)
from leanc.backends.inductive.harness_operands import converted_harness, editable_tree
from leanc.backends.inductive.harness_implicit_int import harness_implicit_int_problem
from leanc.backends.inductive.harness_loops import with_loops_that_run_once_as_blocks
from leanc.backends.inductive.harness_text import ComparedHarness, harness_constant_problem, harness_text_agreement
from leanc.backends.inductive.line_markers import LINE_MARKER_RULE, line_marker_problems
from leanc.backends.inductive.library_calls import refused_call_problem
from leanc.backends.inductive.linked_program import linked_program_problem
from leanc.backends.inductive.loop_state import unchecked_loop_state
from leanc.backends.inductive.loops import NO_CONTRACT_FOR_A_DO_LOOP, RUN_BY_A_CONTRACTED_LOOP, GotoLoop, instrument, listed_loops, residual_loops
from leanc.backends.inductive.preprocess import (
    PreprocessedUnit,
    UnitRole,
    checked_text_problem,
    converted_text,
    inductive_models_path,
    preprocess_unit,
)
from leanc.backends.inductive.problems import (
    BuildProblem,
    assigned_conditions_problem,
    contract_rejected,
    inconclusive,
    tool_error,
)
from leanc.backends.inductive.program import (
    TRUSTED_HARNESS_STEM,
    TRUSTED_LIBRARY_STEM,
    TRUSTED_MODELS_STEM,
    BuildMode,
    LinkedProgram,
    TrustedUnit,
    compile_trusted,
    link_program,
    redefinition_problem,
    shared_name_problem,
    undeclared_problem,
    write_unit,
)
from leanc.backends.inductive.assigned_ranges import has_assigned_ranges
from leanc.backends.inductive.steps import StepRun, ToolSteps
from leanc.backends.inductive.symbols import claimed_problems, return_kinds
from leanc.backends.inductive.type_names import compile_with_own_types
from leanc.foundation.reasons import Reason
from leanc.lang.c_lexer import CSource
from leanc.rules.assigned_conditions import assigned_condition_sites
from leanc.rules.bit_field_writes import written_with_their_structs
from leanc.rules.clang_nodes import Unit
from leanc.rules.harness_assumptions import assumption_texts, listed_assumptions
from leanc.rules.library_models import BYTE_ARRAY_BUILT_INS, HAVOC_SLICE, HIDDEN_PLACE, LOCALE_CHANGERS, refused_models
from leanc.rules.pointer_stores import LostStore
from leanc.rules.pointer_uses import KNOWN_OBJECT_FUNCTIONS
from leanc.rules.loop_callees import functions_loops_may_run
from leanc.rules.loop_contracts import LoopContracts, parse_loop_contracts
from leanc.rules.loop_fronts import places_of_do_loops
from leanc.rules.loop_names import LoopNames, ReadText, names_for_loops
from leanc.rules.loop_sites import FunctionEntry
from leanc.rules.named_arrays import ARRAY_CHECK_FUNCTIONS
from leanc.rules.object_lifetimes import goto_behind
from leanc.rules.preprocessor import Origin, defined_macro_names
from leanc.rules.union_arrays import MISREAD_UNION
from leanc.rules.unit_view import UnitView
from leanc.rules.writable_literals import LITERAL_TEST, literal_test
from leanc.specs.model import InductiveConfig
from leanc.toolchain.context import BackendContext
from leanc.toolchain.cprover import cprover_pin

BUILD_DIR_NAME = "inductive"
POINTER_CHECKS_SUFFIX, EXACT_STORES_SUFFIX = "_pointers", "_stores"
SHARED_UNITS_DIR = "units"
INSTRUMENTED_PROGRAM = "dfcc.goto"


def _missing_inputs(ctx: BackendContext, inductive: InductiveConfig) -> list[str]:
    inputs = [inductive.harness, *ctx.spec.sources.editable]
    return [path for path in inputs if not (ctx.snapshot_dir / path).is_file()]


def _snapshot_text(ctx: BackendContext, rel: str) -> str:
    return (ctx.snapshot_dir / rel).read_text(encoding="utf-8", errors="replace")


def _spec_problem(ctx: BackendContext) -> BuildProblem | None:
    spec = ctx.spec
    if spec.inductive is None:
        return tool_error("the spec has no inductive section")
    if spec.verification is None:
        return tool_error("the inductive gate needs the verification section (timeout_s, memory_mb, unwind)")
    if spec.verification.malloc_may_fail:
        return tool_error("verification.malloc_may_fail is not supported by the inductive gate")
    return None


@dataclass
class _Builder:
    ctx: BackendContext
    inductive: InductiveConfig
    steps: ToolSteps
    result: InductiveBuild
    root: Path
    pointer_checks: PointerChecks = PointerChecks.NONE
    lost_stores: frozenset[LostStore] = frozenset()
    contracts: LoopContracts = field(default_factory=LoopContracts)
    editable: list[EditableUnit] = field(default_factory=list)
    harness: dict[BuildMode, PreprocessedUnit] = field(default_factory=dict)
    layouts: dict[BuildMode, HarnessLayout] = field(default_factory=dict)
    models_text: str = ""
    models_unit: TrustedUnit | None = None
    compared_harness: ComparedHarness | None = None
    harness_units: dict[BuildMode, TrustedUnit] = field(default_factory=dict)
    entries: tuple[FunctionEntry, ...] = ()
    literals: frozenset[str] | None = None
    untold_literals: BuildProblem | None = None
    blocks_of_bytes: bool = False
    run_by_loops: frozenset[str] = frozenset()

    @property
    def claimed(self) -> list[str]:
        return list(self.inductive.functions)

    def mode_dir(self, mode: BuildMode) -> Path:
        return self.root / mode.value

    def load_contracts(self) -> BuildProblem | None:
        path = self.ctx.snapshot_dir / self.inductive.contracts
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
        macro_names: set[str] = set()
        for rel in self.ctx.spec.sources.editable:
            macro_names |= defined_macro_names(CSource(_snapshot_text(self.ctx, rel)).code)
        self.contracts = parse_loop_contracts(self.ctx.spec, text, macro_names=frozenset(macro_names))
        if self.contracts.accepted:
            return None
        return contract_rejected(
            f"the loop contracts in {self.inductive.contracts} are rejected",
            [problem.describe() for problem in self.contracts.problems],
        )

    def preprocess(self) -> BuildProblem | None:
        for index, rel in enumerate(self.ctx.spec.sources.editable):
            unit = preprocess_unit(self.steps, UnitRole.EDITABLE, rel)
            if isinstance(unit, BuildProblem):
                return unit
            checked = checked_text_problem(self.ctx, rel, unit.text)
            if checked is not None:
                return checked
            self.editable.append(EditableUnit(index, rel, unit.text, _snapshot_text(self.ctx, rel)))
        for mode in BuildMode:
            unit = preprocess_unit(self.steps, UnitRole.HARNESS, self.inductive.harness, vacuity=mode is BuildMode.VACUITY)
            if isinstance(unit, BuildProblem):
                return unit
            self.harness[mode] = unit
        self.result.harness_unit = self.harness[BuildMode.VERIFY].text
        models = preprocess_unit(self.steps, UnitRole.MODELS, inductive_models_path())
        if isinstance(models, BuildProblem):
            return models
        self.models_text = models.text
        return None

    def check_editable_entry_point(self) -> BuildProblem | None:
        found = [where for unit in self.editable for where in body_references(unit.pp, ENTRY_POINT)]
        if found:
            return tool_error(f"editable code references {ENTRY_POINT}", found)
        reserved = [problem for unit in self.editable for problem in reserved_identifier_problems(unit.pp)]
        if reserved:
            return tool_error("editable code uses names reserved for the inserted checks", reserved)
        markers = [f"{unit.rel}: {problem}" for unit in self.editable for problem in line_marker_problems(unit.pp)]
        if markers:
            return tool_error(f"editable code or a header it includes {LINE_MARKER_RULE}", markers)
        names = compiler_names_for(self.ctx.spec)
        words = [problem for unit in self.editable for problem in cbmc_only_word_problems(unit.pp, names)]
        if words:
            return tool_error(f"editable code or a header it includes {WORD_RULE}", words)
        return None

    def check_harness(self) -> BuildProblem | None:
        harness = self.inductive.harness
        has_probes, _ = find_probes(_snapshot_text(self.ctx, harness))
        if not has_probes:
            return tool_error(f"the inductive harness {harness} has no LEANC_REACH probe")
        divergence = vacuity_divergence(self.harness[BuildMode.VERIFY].text, self.harness[BuildMode.VACUITY].text)
        if divergence is not None:
            return tool_error(f"the inductive harness {harness} {DIVERGENCE_RULE}", [divergence.describe()])
        for mode, unit in self.harness.items():
            included = editable_includes(unit.text, self.ctx.spec.sources.editable)
            if included:
                return tool_error(f"the inductive harness {harness} ({mode.value} build) includes editable code", included)
            markers = line_marker_problems(unit.text)
            if markers:
                return tool_error(f"the inductive harness {harness} ({mode.value} build) {LINE_MARKER_RULE}", markers)
            words = cbmc_only_word_problems(unit.text, gcc_names_for(self.ctx.spec))
            if words:
                return tool_error(f"the inductive harness {harness} ({mode.value} build) {WORD_RULE}", words)
            divergent = front_end_words(self.ctx, [unit.text]).listed()
            if divergent:
                return tool_error(f"the inductive harness {harness} ({mode.value} build) {DIVERGENT_WORDS}", divergent)
            problem = self.lay_out_harness(mode, unit.text, as_written=True)
            if problem is not None:
                return problem
        checked = self.harness[BuildMode.VERIFY].text
        assigned = assigned_conditions_problem(self.ctx.spec, assigned_condition_sites(checked, UnitView(checked)))
        if assigned is not None:
            return assigned
        self.result.claimed_calls = self.layouts[BuildMode.VERIFY].calls
        self.result.reach_sites = reach_sites(self.harness[BuildMode.VACUITY].text)
        self.result.harness_assumptions = assumption_texts(self.harness[BuildMode.VERIFY].text, self.layouts[BuildMode.VERIFY].assumes)
        self.result.editable_assumptions = listed_assumptions((unit.pp, UnitView(unit.pp)) for unit in self.editable)
        return None

    def lay_out_harness(self, mode: BuildMode, text: str, *, as_written: bool) -> BuildProblem | None:
        harness = self.inductive.harness
        layout = harness_layout(text, self.claimed, harness, as_written=as_written)
        if layout.problems:
            return tool_error(f"the inductive harness {harness} ({mode.value} build) breaks the harness rules", layout.problems)
        self.layouts[mode] = layout
        return None

    def check_harness_declarations(self) -> BuildProblem | None:
        texts = {mode: unit.text for mode, unit in self.harness.items()}
        return harness_implicit_int_problem(self.steps, self.root, self.inductive.harness, texts)

    def check_harness_text(self) -> BuildProblem | None:
        text = self.harness[BuildMode.VERIFY].text
        compared = harness_text_agreement(self.steps, self.root, self.inductive.harness, text)
        if isinstance(compared, BuildProblem):
            return compared
        self.compared_harness = compared
        self.result.harness_view = compared.view
        self.result.harness_text = compared.agreement.value
        return None

    def convert_operands(self) -> BuildProblem | None:
        for unit in self.editable:
            tree = editable_tree(self.steps, self.root, unit.rel, unit.pp)
            if isinstance(tree, BuildProblem):
                return tree
            self.result.trees += (tree,)
        with_probes = self.harness[BuildMode.VACUITY].text
        harness = converted_harness(
            self.steps, self.root, self.inductive.harness, with_probes, self.result.trees, self.pointer_checks, self.lost_stores
        )
        if isinstance(harness, BuildProblem):
            return harness
        every_array = harness.hands_more_arrays_over
        names = self.names_for_loops(harness.tree, every_array)
        for position, unit in enumerate(self.editable):
            text = converted_text(
                self.ctx, unit.rel, checks=self.pointer_checks, lost=self.lost_stores, every_array=every_array, names=names.wraps[unit.rel]
            )
            if isinstance(text, BuildProblem):
                return text
            self.editable[position] = replace(unit, pp=with_loops_that_run_once_as_blocks(text))
        self.result.trees += (harness.tree,)
        self.result.order = harness.order
        self.literals, self.untold_literals = harness.literals, harness.untold_literals
        for mode, text in harness.texts.items():
            self.harness[mode] = replace(self.harness[mode], text=text)
            problem = self.lay_out_harness(mode, text, as_written=False)
            if problem is not None:
                return problem
        return None

    def names_for_loops(self, harness: Unit, every_array: bool) -> LoopNames:
        reads = [self.ctx.read_units.get((unit.rel, every_array)) for unit in self.editable]
        texts = [
            ReadText(tree, read.checked, self.contracts.names_in_the_clauses_of(unit.rel))
            for unit, tree, read in zip(self.editable, self.result.trees, reads)
            if read is not None and isinstance(read.checked, str)
        ]
        names = names_for_loops(texts, harness, self.harness[BuildMode.VACUITY].text) if len(texts) == len(reads) else LoopNames()
        self.result.names = names
        self.contracts = self.contracts.with_names(names.renamed)
        run_by_loops = functions_loops_may_run([*self.result.trees, harness], self.ctx.spec.sources.editable)
        for read in texts:
            names.wraps[read.unit.name] += written_with_their_structs(read.unit, run_by_loops)
        self.run_by_loops = names.as_checked(run_by_loops)
        return names

    def check_harness_constants(self) -> BuildProblem | None:
        return harness_constant_problem(self.steps, self.root, self.compared_harness, self.harness[BuildMode.VERIFY].text)

    def match_sites(self) -> BuildProblem | None:
        match = match_contracts(self.editable, self.contracts.loops)
        copied = self.pointer_checks.include_comparisons
        if self.pointer_checks.are_made and not match.problems:
            self.editable = [with_clause_pointers_checked(unit, match.matched, copies_pointer_bytes=copied) for unit in self.editable]
            match = match_contracts(self.editable, self.contracts.loops)
        if match.problems:
            return contract_rejected("a loop contract does not match exactly one loop", match.problems)
        entries = claimed_entries(self.editable, self.claimed)
        if entries.problems:
            return tool_error("the claimed functions cannot be located in the editable sources", entries.problems)
        self.result.contracts = match.matched
        self.entries = entries.entries
        self.result.entries = entries.entries
        self.result.function_probes = tuple(function_probe_labels(self.claimed))
        self.result.loop_probes = tuple(loop_probe_labels(match.matched))
        return None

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
        editable, tables = compiled
        redefined = redefinition_problem(tables, mode, trusted)
        if redefined is not None:
            return redefined
        before = [UnitTable(unit.stem, unit.table) for unit in trusted]
        named = [UnitTable(unit.rel, table) for unit, table in zip(self.editable, tables)]
        order = link_order(named, before)
        misjoined = shared_name_problem([*before, *(named[position] for position in order)])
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
            return tool_error("the linked program does not bind the claimed functions and main() as required", claimed)
        declared = cprover_declarations(program.table)
        if declared:
            return tool_error(f"the linked {mode.value} program {CPROVER_DECLARATION_RULE}", declared)
        unions = misread_unions(program.table, may_name_pointers=checked_program(self.ctx).union_owners.leave_the_names)
        if unions:
            return tool_error(MISREAD_UNION, unions)
        undeclared = undeclared_problem(program)
        return undeclared if undeclared is not None else program

    def build_verify(self) -> LinkedProgram | BuildProblem:
        harness_text = instrumented_harness(
            self.harness[BuildMode.VERIFY].text, self.layouts[BuildMode.VERIFY], self.inductive.harness
        )
        flags = [entry_flags(unit.rel, unit.pp, self.claimed, self.ctx.spec.sources.editable) for unit in self.editable]
        problems = [problem for unit_flags in flags for problem in unit_flags.problems]
        if problems:
            return tool_error("the entry checks of the editable functions cannot be inserted", problems)
        texts = [verify_text(unit, self.result.contracts, found.insertions, self.run_by_loops) for unit, found in zip(self.editable, flags)]
        program = self.checked_link(BuildMode.VERIFY, harness_text, texts)
        if isinstance(program, BuildProblem):
            return program
        problem = self.editable_reach_problem(program, frozenset().union(*(found.functions for found in flags))) or self.untold_literals
        if problem is None:
            problem = unchecked_loop_state(program.table, self.result.trees, self.run_by_loops)
            self.result.unchecked_loop_state = () if problem is None else problem.details
        return problem if problem is not None else program

    def editable_reach_problem(self, program: LinkedProgram, instrumented: frozenset[tuple[str, str]]) -> BuildProblem | None:
        missing = uninstrumented_functions(program.table, instrumented, self.ctx.spec.sources.editable)
        if missing:
            return tool_error("some functions of the editable sources have no inserted entry check", missing)
        objects = editable_constant_objects(program.table, self.ctx.spec.sources.editable)
        harness = self.harness_units[BuildMode.VERIFY].definitions
        read = harness_constant_problems(self.harness[BuildMode.VERIFY].text, harness, objects)
        if read:
            return tool_error(f"the inductive harness {self.inductive.harness} reads objects the editable code fixes", read)
        return None

    def build_vacuity(self, verify: LinkedProgram) -> LinkedProgram | BuildProblem:
        returns = return_kinds(verify.table, self.claimed)
        if isinstance(returns, str):
            return tool_error(returns)
        self.result.returns = returns
        self.result.return_probes = tuple(return_probe_label(name) for name in self.claimed)
        harness_text = instrumented_harness(
            self.harness[BuildMode.VACUITY].text, self.layouts[BuildMode.VACUITY], self.inductive.harness, returns
        )
        texts = [vacuity_text(unit, self.result.contracts, self.entries) for unit in self.editable]
        return self.checked_link(BuildMode.VACUITY, harness_text, texts)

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
            return bodiless
        self.result.bodiless = tuple(dict.fromkeys([*self.result.bodiless, *bodiless]))
        loops = listed_loops(self.steps, f"{program.mode.value} loops", output)
        if isinstance(loops, BuildProblem):
            return loops
        residual = residual_loops(loops, self.inductive.harness, self.run_by_loops)
        if residual:
            return _residual_problem([self.described(self.at_the_written_goto(loop)) for loop in residual])
        problem = linked_program_problem(self.steps, program.path, program.table) if program.mode is BuildMode.VERIFY else None
        return problem or BuiltProgram(program.mode, program.path, output)

    def build(self) -> BuildProblem | None:
        for step in (
            self.load_contracts,
            self.preprocess,
            self.check_editable_entry_point,
            self.check_harness,
            self.check_harness_declarations,
            self.check_harness_text,
            self.convert_operands,
            self.check_harness_constants,
            self.match_sites,
        ):
            problem = step()
            if problem is not None:
                return problem
        return self.build_programs()

    def build_with_blocks_of_bytes(self, steps: ToolSteps) -> BuildProblem | None:
        self.steps, self.blocks_of_bytes = steps, True
        return self.build_programs()

    def build_programs(self) -> BuildProblem | None:
        verify = self.build_verify()
        if isinstance(verify, BuildProblem):
            return verify
        vacuity = self.build_vacuity(verify)
        if isinstance(vacuity, BuildProblem):
            return vacuity
        built: dict[BuildMode, BuiltProgram] = {}
        for program in (verify, vacuity):
            outcome = self.instrumented(program)
            if isinstance(outcome, BuildProblem):
                return outcome
            built[program.mode] = outcome
        self.result.verify, self.result.vacuity = built[BuildMode.VERIFY], built[BuildMode.VACUITY]
        return None


def _residual_problem(residual: list[str]) -> BuildProblem:
    return inconclusive(
        Reason.LOOP_WITHOUT_CONTRACT,
        "after loop-contract instrumentation these loops still have no contract, so CBMC is not run",
        residual,
    )


def build_inductive(
    ctx: BackendContext, checks: PointerChecks = PointerChecks.NONE, lost_stores: frozenset[LostStore] = frozenset(), *,
    blocks_of_bytes: bool = False,
) -> InductiveBuild:
    result = InductiveBuild()
    problem = _spec_problem(ctx)
    if problem is not None:
        result.problem = problem
        return result
    inductive = ctx.spec.inductive
    pin = cprover_pin(ctx.tools)
    result.cprover = pin.describe()
    if not pin.tested:
        result.problem = tool_error("the inductive gate needs cbmc, goto-cc and goto-instrument of a tested release", pin.problems())
        return result
    missing = _missing_inputs(ctx, inductive)
    if missing:
        result.problem = tool_error("missing input file(s) in the snapshot", missing)
        return result
    steps = ToolSteps.start(ctx)
    result.limits = steps.limits
    suffixes = POINTER_CHECKS_SUFFIX * checks.are_made + EXACT_STORES_SUFFIX * bool(lost_stores)
    root = Path(os.path.abspath(ctx.build_dir)) / f"{BUILD_DIR_NAME}{suffixes}"
    builder = _Builder(ctx, inductive, steps, result, root, checks, lost_stores, blocks_of_bytes=blocks_of_bytes)
    result.problem = builder.build()
    result.invocations = steps.invocations
    result.argv = steps.argv
    return result
