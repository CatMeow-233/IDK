from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from leanc.backends.cbmc.front_end_words import DIVERGENT_WORDS, FRONT_END_WORD_RULE_ID, front_end_words
from leanc.backends.cbmc.harness import find_probes
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.vacuity_divergence import DIVERGENCE_RULE, DIVERGENCE_RULE_ID, reach_sites, vacuity_divergence
from leanc.backends.inductive.annotation import (
    EditableUnit, claimed_entries, function_probe_labels, loop_probe_labels, match_contracts, vacuity_text, verify_text,
    with_clause_pointers_checked,
)
from leanc.backends.inductive.build_result import BuiltProgram, InductiveBuild
from leanc.backends.inductive.cbmc_only_words import WORD_RULE, WORD_RULE_ID, cbmc_only_word_problems, compiler_names_for, gcc_names_for
from leanc.backends.inductive.editable_entry import editable_includes, entry_flags, uninstrumented_functions
from leanc.backends.inductive.editable_objects import editable_constant_objects, harness_constant_problems
from leanc.backends.inductive.harness_calls import (
    ENTRY_POINT, HarnessLayout, harness_layout, instrumented_harness, reserved_identifier_problems, return_probe_label, body_references,
)
from leanc.backends.inductive.harness_implicit_int import harness_implicit_int_problem
from leanc.backends.inductive.harness_loops import with_loops_that_run_once_as_blocks
from leanc.backends.inductive.harness_operands import converted_harness, editable_tree
from leanc.backends.inductive.harness_text import ComparedHarness, harness_constant_problem, harness_text_agreement
from leanc.backends.inductive.line_markers import LINE_MARKER_RULE, LINE_MARKER_RULE_ID, line_marker_problems
from leanc.backends.inductive.linking import ProgramLinker
from leanc.backends.inductive.loop_state import unchecked_loop_state
from leanc.backends.inductive.preprocess import (
    UnitRole, checked_text_problem, converted_text, inductive_models_path, preprocess_unit, text_as_read,
)
from leanc.backends.inductive.problems import (
    HARNESS_RULE_ID, BuildProblem, assigned_conditions_problem, atomic_access_problem, contract_rejected, refused, tool_error,
)
from leanc.backends.inductive.program import BuildMode, LinkedProgram
from leanc.backends.inductive.steps import ToolSteps
from leanc.backends.inductive.symbols import CLAIMED_FUNCTION_RULE_ID, return_kinds
from leanc.lang.c_lexer import CSource
from leanc.rules.assigned_conditions import assigned_condition_sites
from leanc.rules.bit_field_writes import written_with_their_structs
from leanc.rules.clang_nodes import Unit
from leanc.rules.harness_assumptions import assumption_texts, listed_assumptions
from leanc.rules.loop_callees import functions_loops_may_run
from leanc.rules.loop_contracts import LoopContracts, parse_loop_contracts
from leanc.rules.loop_names import LoopNames, ReadText, names_for_loops
from leanc.rules.loop_sites import FunctionEntry
from leanc.rules.pointer_stores import LostStore
from leanc.rules.preprocessor import defined_macro_names
from leanc.rules.unit_view import UnitView
from leanc.specs.model import InductiveConfig
from leanc.toolchain.context import BackendContext
from leanc.toolchain.cprover import cprover_pin

BUILD_DIR_NAME = "inductive"
ENTRY_CHECK_RULE_ID = "entry-check"
POINTER_CHECKS_SUFFIX, EXACT_STORES_SUFFIX = "_pointers", "_stores"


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
        return refused("malloc-may-fail", "verification.malloc_may_fail is not supported by the inductive gate")
    return None


@dataclass
class _Builder(ProgramLinker):
    contracts: LoopContracts = field(default_factory=LoopContracts)
    layouts: dict[BuildMode, HarnessLayout] = field(default_factory=dict)
    compared_harness: ComparedHarness | None = None
    entries: tuple[FunctionEntry, ...] = ()
    untold_literals: BuildProblem | None = None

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
            return refused("entry-point-reference", f"editable code references {ENTRY_POINT}", found)
        reserved = [problem for unit in self.editable for problem in reserved_identifier_problems(unit.pp)]
        if reserved:
            return refused("reserved-name", "editable code uses names reserved for the inserted checks", reserved)
        markers = [f"{unit.rel}: {problem}" for unit in self.editable for problem in line_marker_problems(unit.pp)]
        if markers:
            return refused(LINE_MARKER_RULE_ID, f"editable code or a header it includes {LINE_MARKER_RULE}", markers)
        names = compiler_names_for(self.ctx.spec)
        words = [problem for unit in self.editable for problem in cbmc_only_word_problems(unit.pp, names)]
        if words:
            return refused(WORD_RULE_ID, f"editable code or a header it includes {WORD_RULE}", words)
        return None

    def check_harness(self) -> BuildProblem | None:
        harness = self.inductive.harness
        has_probes, _ = find_probes(_snapshot_text(self.ctx, harness))
        if not has_probes:
            return refused(HARNESS_RULE_ID, f"the inductive harness {harness} has no LEANC_REACH probe")
        divergence = vacuity_divergence(self.harness[BuildMode.VERIFY].text, self.harness[BuildMode.VACUITY].text)
        if divergence is not None:
            return refused(DIVERGENCE_RULE_ID, f"the inductive harness {harness} {DIVERGENCE_RULE}", [divergence.describe()])
        for mode, unit in self.harness.items():
            included = editable_includes(unit.text, self.ctx.spec.sources.editable)
            if included:
                return refused("editable-include", f"the inductive harness {harness} ({mode.value} build) includes editable code", included)
            markers = line_marker_problems(unit.text)
            if markers:
                return refused(LINE_MARKER_RULE_ID, f"the inductive harness {harness} ({mode.value} build) {LINE_MARKER_RULE}", markers)
            words = cbmc_only_word_problems(unit.text, gcc_names_for(self.ctx.spec))
            if words:
                return refused(WORD_RULE_ID, f"the inductive harness {harness} ({mode.value} build) {WORD_RULE}", words)
            divergent = front_end_words(self.ctx, [unit.text]).listed()
            if divergent:
                return refused(FRONT_END_WORD_RULE_ID, f"the inductive harness {harness} ({mode.value} build) {DIVERGENT_WORDS}", divergent)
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
            return refused(HARNESS_RULE_ID, f"the inductive harness {harness} ({mode.value} build) breaks the harness rules", layout.problems)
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
            tree = editable_tree(self.steps, self.root, unit.rel, text_as_read(self.ctx, unit.rel) or unit.pp)
            atomic = tree if isinstance(tree, BuildProblem) else atomic_access_problem(tree)
            if atomic is not None:
                return atomic
            self.result.trees += (tree,)
        with_probes = self.harness[BuildMode.VACUITY].text
        harness = converted_harness(
            self.steps, self.root, self.inductive.harness, with_probes, self.result.trees, self.pointer_checks, self.lost_stores
        )
        atomic = harness if isinstance(harness, BuildProblem) else atomic_access_problem(harness.tree)
        if atomic is not None:
            return atomic
        every_array = harness.hands_more_arrays_over
        names = self.names_for_loops(harness.tree, every_array)
        for position, unit in enumerate(self.editable):
            text = converted_text(self.ctx, unit.rel, names, checks=self.pointer_checks, lost=self.lost_stores, every_array=every_array)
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
            return refused(CLAIMED_FUNCTION_RULE_ID, "the claimed functions cannot be located in the editable sources", entries.problems)
        self.result.contracts = match.matched
        self.entries = entries.entries
        self.result.entries = entries.entries
        self.result.function_probes = tuple(function_probe_labels(self.claimed))
        self.result.loop_probes = tuple(loop_probe_labels(match.matched))
        return None

    def build_verify(self) -> LinkedProgram | BuildProblem:
        harness_text = instrumented_harness(
            self.harness[BuildMode.VERIFY].text, self.layouts[BuildMode.VERIFY], self.inductive.harness
        )
        flags = [entry_flags(unit.rel, unit.pp, self.claimed, self.ctx.spec.sources.editable) for unit in self.editable]
        problems = [problem for unit_flags in flags for problem in unit_flags.problems]
        if problems:
            return refused(ENTRY_CHECK_RULE_ID, "the entry checks of the editable functions cannot be inserted", problems)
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
            return refused(ENTRY_CHECK_RULE_ID, "some functions of the editable sources have no inserted entry check", missing)
        objects = editable_constant_objects(program.table, self.ctx.spec.sources.editable)
        harness = self.harness_units[BuildMode.VERIFY].definitions
        read = harness_constant_problems(self.harness[BuildMode.VERIFY].text, harness, objects)
        if read:
            return refused("fixed-object", f"the inductive harness {self.inductive.harness} reads objects the editable code fixes", read)
        return None

    def build_vacuity(self, verify: LinkedProgram) -> LinkedProgram | BuildProblem:
        returns = return_kinds(verify.table, self.claimed)
        if isinstance(returns, str):
            return refused(CLAIMED_FUNCTION_RULE_ID, returns)
        self.result.returns = returns
        self.result.return_probes = tuple(return_probe_label(name) for name in self.claimed)
        harness_text = instrumented_harness(
            self.harness[BuildMode.VACUITY].text, self.layouts[BuildMode.VACUITY], self.inductive.harness, returns
        )
        texts = [vacuity_text(unit, self.result.contracts, self.entries) for unit in self.editable]
        return self.checked_link(BuildMode.VACUITY, harness_text, texts)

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
