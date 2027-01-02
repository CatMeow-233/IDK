from __future__ import annotations

import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc.arbitrary_values import ARBITRARY_VALUES
from leanc.backends.cbmc.argv import APPROVED_BOUNDS, COVER_MODES, VERIFY_MODES, Mode, build_cbmc_argv, compile_translation
from leanc.backends.cbmc.assumptions import scope_assumptions
from leanc.backends.cbmc.bodiless import (
    UNDECLARED_CONSEQUENCE,
    bodiless_function,
    is_modelled_bodiless,
    no_body_property_function,
    undeclared_function,
)
from leanc.backends.cbmc.compile_flags import CompileFlagTranslation, platform_architecture
from leanc.backends.cbmc.cost import cost_figures
from leanc.backends.cbmc.evaluation_order import EVALUATION_ORDER_DETAIL, OpenOrder
from leanc.backends.cbmc.execution import (
    MAX_LISTED_ITEMS,
    STAGE,
    TOOL,
    CbmcRun,
    ToolProblem,
    analysis_options,
    cbmc_limits,
    execute_cbmc,
    tool_problem,
)
from leanc.backends.cbmc.implicit_int import ImplicitInt
from leanc.backends.cbmc.library_models import (
    BLOCKS_OF_BYTES_NOTE,
    NO_LISTED_SIZES,
    LibraryModels,
    beside_the_block_sizes,
    called_library_functions,
    formats_in_use,
    library_models,
    refused_calls,
)
from leanc.backends.cbmc.listed_blocks import hides_zeros
from leanc.backends.cbmc.loop_bounds import BoundsSearch, SearchBeside, SearchEnd, entries_without_effect
from leanc.backends.cbmc.object_sizes import BlocksOfAnySize, blocks_of_any_size, object_sizes
from leanc.backends.cbmc.output import program_version
from leanc.backends.cbmc.program_inputs import ProgramInputs, with_library_models
from leanc.backends.cbmc.properties import CLAIMS_DETAIL
from leanc.backends.cbmc.second_solver import how_it_ran, own_solver_s, solver_name, solver_statements
from leanc.backends.cbmc.shared_definitions import UnitTable
from leanc.backends.cbmc.symbol_table import SymbolTable
from leanc.backends.cbmc.text_agreement import TextProblem
from leanc.backends.cbmc.unknown_pointers import (
    CUT_LINKS_DETAIL,
    TWO_NAMES,
    TWO_NAMES_RULE_ID,
    UNKNOWN_POINTERS_DETAIL,
    listed,
    pointers_the_harness_leaves_open,
    pointers_with_two_names,
    unknown_pointer_diagnostic,
)
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.foundation.models import Diagnostic, FailureReport, Location, StageResult, ToolInvocation
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome, outcome_to_status
from leanc.rules.assigned_conditions import (
    ASSIGNED_CONDITION_RULE_ID,
    AssignedCondition,
    assigned_condition_sites,
    assigned_conditions_text,
    refused_conditions,
)
from leanc.rules.harness_assumptions import listed_assumptions
from leanc.rules.known_forms import Doubt
from leanc.rules.library_models import OWN_ALLOCATORS, TEXT_WRITERS
from leanc.rules.unit_view import UnitView
from leanc.toolchain.context import BackendContext
from leanc.toolchain.cprover import unmeasured_bounded_release

MAX_RECORDED_WARNINGS = 50
ASSIGNED_CONDITION_WARNING = "assignment where Boolean argument is expected"
UNMEASURED_RELEASE_RULE_ID = "unmeasured-cbmc-release"
UNWINDSET_RULE_ID = "unwindset"
LOOP_BOUNDS_DETAIL = "loop_bounds"
SEARCH_NOTE = "search for smaller loop bounds; no verdict comes from this run"


@dataclass(frozen=True)
class HeldProblemKind:
    detail_key: str
    consequence: str


@dataclass(frozen=True)
class ReservedRecord:
    position: int
    log_name: str


def _initial_details(ctx: BackendContext, compile_options: CompileFlagTranslation) -> dict[str, Any]:
    verification = ctx.spec.verification
    return {
        "cbmc": ctx.tools.cbmc,
        "cbmc_version": ctx.tools.cbmc_version,
        "sandbox": ctx.sandbox.kind,
        "argv": {},
        "raw": {},
        "cost": {},
        "solver": {},
        "checks": ctx.spec.effective_cbmc_checks(),
        "unwind": verification.unwind,
        "unwindset": dict(verification.unwindset),
        LOOP_BOUNDS_DETAIL: {"used": {}, "search": None},
        "malloc_may_fail": verification.malloc_may_fail,
        "object_bits": verification.object_bits,
        "properties_total": 0,
        "properties_passed": 0,
        "properties_failed": 0,
        "properties_unresolved": 0,
        "properties_unmodelled": 0,
        "unwind_failures": [],
        "unmodelled_violations": [],
        "cbmc_limits": [],
        ARBITRARY_VALUES: [],
        "bodiless_functions": {"modelled": [], "unmodelled": []},
        "undeclared_functions": [],
        "implicit_int": [],
        "front_end_words": [],
        EVALUATION_ORDER_DETAIL: None,
        "project_text": {"agreement": {}, "problems": []},
        "library_models": {"own": [], "refused": []},
        UNKNOWN_POINTERS_DETAIL: [],
        APPROVED_FILE_PROBLEMS: [],
        "compile_flags": compile_options.details(),
        "vacuity": {"status": "skipped", "probes": {}},
        "coverage": None,
        CLAIMS_DETAIL: None,
        "harness_assumptions": None,
        "editable_assumptions": None,
        "static_state": [],
        "unreached_code": None,
        "target_entered": None,
        "native_replay": None,
        "native_paths": None,
        "counterexamples_natively": {},
        "assigned_conditions": [],
        "cbmc_warnings": [],
        "notes": [],
        "assumptions": [],
    }


@dataclass
class CbmcGate:
    ctx: BackendContext
    limits: Limits
    compile_options: CompileFlagTranslation
    details: dict[str, Any]
    started: float
    invocations: list[ToolInvocation] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    failures: list[FailureReport] = field(default_factory=list)
    platform: str | None = None
    inputs: ProgramInputs | None = None
    models: LibraryModels | None = None
    tables: tuple[SymbolTable, ...] = ()
    runs: dict[Mode, CbmcRun] = field(default_factory=dict)
    reserved: dict[Mode, ReservedRecord] = field(default_factory=dict)
    bodiless_functions: list[str] = field(default_factory=list)
    undeclared_functions: list[str] = field(default_factory=list)
    implicit_int: list[ImplicitInt] = field(default_factory=list)
    gap_reasons: list[str] = field(default_factory=list)
    held_problems: list[ToolProblem] = field(default_factory=list)
    assigned_conditions: list[AssignedCondition] = field(default_factory=list)
    harness_conditions: list[AssignedCondition] = field(default_factory=list)
    search: BoundsSearch | None = None
    used_s: float = 0.0

    @classmethod
    def start(cls, ctx: BackendContext) -> CbmcGate:
        started = time.monotonic()
        compile_options = compile_translation(ctx.spec)
        gate = cls(
            ctx=ctx,
            limits=cbmc_limits(ctx),
            compile_options=compile_options,
            details=_initial_details(ctx, compile_options),
            started=started,
        )
        if compile_options.dropped_defines:
            gate.note(
                f"compile define(s) {list(compile_options.dropped_defines)} not passed to CBMC: "
                "NDEBUG would disable the harness's assert() checks"
            )
        return gate

    def warn(self, rule_id: str, message: str) -> None:
        self.diagnostics.append(Diagnostic(tool=TOOL, rule_id=rule_id, severity="warning", message=message))

    def note(self, text: str) -> None:
        self.details["notes"].append(text)

    def unmodelled_functions(self) -> list[str]:
        return [function for function in self.bodiless_functions if not is_modelled_bodiless(function)]

    def finish(self, outcome: Outcome, summary: str) -> StageResult:
        unapplied = self.compile_options.not_applied_on(platform_architecture(self.platform))
        self.details["compile_flags"]["not_applied"] = unapplied
        self.details["bodiless_functions"] = {
            "modelled": [function for function in self.bodiless_functions if is_modelled_bodiless(function)],
            "unmodelled": self.unmodelled_functions(),
        }
        self.details["undeclared_functions"] = list(self.undeclared_functions)
        self.details["implicit_int"] = [item.detail() for item in self.implicit_int]
        unmeasured = unmeasured_bounded_release(self.details["cbmc_version"]) if self.ctx.tools.cbmc else None
        if unmeasured:
            self.warn(UNMEASURED_RELEASE_RULE_ID, unmeasured)
        scope = scope_assumptions(
            self.ctx,
            version=self.details.get("cbmc_version"),
            platform=self.platform,
            vacuity=self.details.get("vacuity"),
            bodiless=self.details["bodiless_functions"],
            compile_options=self.compile_options,
            unapplied_flags=unapplied,
            harness_assumptions=self.details["harness_assumptions"],
            editable_assumptions=self.details["editable_assumptions"],
            static_state=self.details["static_state"],
            unmeasured_release=unmeasured,
            unreached_code=self.details["unreached_code"],
            target_entered=self.details["target_entered"],
            claims=self.details[CLAIMS_DETAIL],
            own_models=self.details["library_models"]["own"],
            native_replay=self.details["native_replay"],
            address_reads=sorted(self.inputs.program.address_reads) if self.inputs else [],
            smaller_bounds=self.runs["verify"].smaller if "verify" in self.runs else {},
            native_paths=self.details["native_paths"],
        )
        self.details["assumptions"] = scope + solver_statements(self.details["solver"])
        return StageResult(
            stage=STAGE,
            outcome=outcome,
            status=outcome_to_status(STAGE, outcome),
            summary=summary,
            diagnostics=self.diagnostics,
            failures=self.failures,
            invocations=self.invocations,
            details=self.details,
            duration_s=round(time.monotonic() - self.started, 3),
        )

    def fail_with(self, problem: ToolProblem, summary: str | None = None) -> StageResult:
        return self.finish(problem.outcome, problem.summary if summary is None else summary)

    def use_inputs(self, inputs: ProgramInputs) -> None:
        self.inputs = inputs
        for source, compared in inputs.project_text:
            if isinstance(compared, TextProblem):
                self.gap_reasons.append(compared.reason)
                self.diagnostics.append(compared.diagnostic())
                self.details["project_text"]["problems"].append(compared.detail())
                self.record_unit_problem(source, compared.reason)
            else:
                self.details["project_text"]["agreement"][source] = compared.value

    def use_library_models(self, harness: UnitTable, editable: list[UnitTable]) -> None:
        if self.inputs is None:
            raise ValueError("the CBMC translation units were not prepared")
        self.tables = tuple(unit.symbols for unit in (harness, *editable))
        called, defined = called_library_functions(self.tables)
        in_the_harness = {call.describe(): call for call in refused_calls(harness.symbols, called)}
        in_editable_units = {call.describe(): call for unit in editable for call in refused_calls(unit.symbols, called)}
        refused = [call for _, call in sorted({**in_editable_units, **in_the_harness}.items())]
        self.gap_reasons.extend(call.describe() for call in refused[:MAX_LISTED_ITEMS])
        if len(refused) > MAX_LISTED_ITEMS:
            self.gap_reasons.append(f"{len(refused) - MAX_LISTED_ITEMS} more library call(s) refused (details.library_models)")
        self.diagnostics.extend(call.diagnostic(TOOL) for call in refused)
        for reason in in_the_harness:
            self.record_unit_problem(self.ctx.spec.verification.harness, reason)
        self.details["library_models"]["refused"] = [call.detail() for call in refused]
        self.models = library_models(
            called,
            defined,
            formats_in_use(self.tables, called),
            malloc_may_fail=self.ctx.spec.verification.malloc_may_fail,
            objects=lambda: object_sizes(self.tables),
            every_text_is_seen=self.inputs.program.every_text_is_seen,
        )
        if self.models is not None:
            self._keep_blocks_by_size_where_they_help(self.models)
            self.inputs = with_library_models(self.ctx, self.inputs, self.models.text)
            self.details["library_models"]["own"] = list(self.models.functions)

    def _keep_blocks_by_size_where_they_help(self, models: LibraryModels) -> None:
        if models.with_blocks_by_size is None:
            return
        open_blocks = blocks_of_any_size(self.tables)
        hold_pointers = open_blocks is BlocksOfAnySize.WITH_POINTERS
        by_size = None if open_blocks is BlocksOfAnySize.NONE else partial(models.with_blocks_by_size, hold_pointers=hold_pointers)
        typed_blocks_first = hold_pointers and models.with_blocks_of_bytes is not None
        self.models = replace(models, with_blocks_by_size=by_size, typed_blocks_first=typed_blocks_first)

    @property
    def clears_blocks_of_any_size(self) -> bool:
        models = self.models and (self.models.of_any_size or self.models)
        return models is not None and hides_zeros(models.text) and blocks_of_any_size(self.tables) is not BlocksOfAnySize.NONE

    @property
    def smaller_bounds(self) -> Mapping[str, int]:
        return APPROVED_BOUNDS if self.inputs is None else self.inputs.smaller_bounds

    def use_bounds(self, smaller: Mapping[str, int]) -> None:
        if smaller != self.smaller_bounds:
            self.inputs = replace(self.inputs, smaller_bounds=dict(smaller), zeros_are_known=None)

    @property
    def stops_at_a_refused_call(self) -> bool:
        return any(call["function"] in TEXT_WRITERS for call in self.details["library_models"]["refused"])

    def replace_models(self, models: LibraryModels, note: str) -> None:
        if self.inputs is None:
            raise ValueError("the CBMC translation units were not prepared")
        self.models = models
        self.ctx.pool.discard()
        if self.search is not None and self.search.end is SearchEnd.NO_ANSWER:
            self.use_search(replace(self.search, end=None))
        self.inputs = with_library_models(self.ctx, self.inputs, models.text)
        self.note(note)

    def use_blocks_of_bytes(self, note: str = BLOCKS_OF_BYTES_NOTE) -> bool:
        if self.models is None or self.models.with_blocks_of_bytes is None:
            return False
        of_bytes = replace(self.models, text=self.models.with_blocks_of_bytes(), with_blocks_of_bytes=None, typed_blocks_first=False)
        self.replace_models(of_bytes, note)
        return True

    def use_blocks_of_any_size(self) -> bool:
        if self.models is None or self.models.of_any_size is None:
            return False
        self.replace_models(self.models.of_any_size, NO_LISTED_SIZES)
        return True

    def results_that_count(self, run: CbmcRun) -> list[dict] | None:
        models = self.models or LibraryModels((), "")
        return beside_the_block_sizes(
            run.output.results,
            OWN_ALLOCATORS.intersection(models.functions),
            blocks_are_bytes=models.with_blocks_of_bytes is None,
            sizes_are_listed=models.sizes_are_listed,
        )

    def stopped(self, problem: ToolProblem) -> StageResult:
        self.diagnostics.extend(problem.diagnostics)
        return self.fail_with(problem)

    def hold_problem(self, kind: HeldProblemKind, problem: ToolProblem) -> None:
        self.held_problems.append(problem)
        self.diagnostics.extend(problem.diagnostics)
        self.details[kind.detail_key] = problem.summary
        self.note(f"{kind.consequence}: {problem.summary}")
        self.record_unit_problem(problem.unit, problem.summary)

    def record_unit_problem(self, unit: str | None, reason: str) -> None:
        if unit == self.ctx.spec.verification.harness:
            self.details[APPROVED_FILE_PROBLEMS].append(reason)

    def report_order(self, order: OpenOrder) -> None:
        self.details[EVALUATION_ORDER_DETAIL] = [*(self.details[EVALUATION_ORDER_DETAIL] or []), *order.listed()]
        self.gap_reasons.extend(order.gap_reasons())
        self.diagnostics.extend(order.diagnostics())

    def refuse_names(self, found: dict[str, list[Diagnostic]]) -> None:
        self.gap_reasons.extend(found)
        self.details[APPROVED_FILE_PROBLEMS].extend(found)
        self.diagnostics.extend(item for diagnostics in found.values() for item in diagnostics)

    def reserve_record(self, mode: Mode) -> None:
        self.reserved[mode] = ReservedRecord(len(self.invocations), self.ctx.log_name(STAGE, mode))

    def start_ahead(self, mode: Mode, limits: Limits | None = None) -> None:
        if self.inputs is None:
            raise ValueError("the CBMC translation units were not prepared")
        inputs, needs_every_check = self.inputs.for_mode(mode), self.inputs.need_every_check
        argv = build_cbmc_argv(self.ctx, mode=mode, inputs=inputs, smaller=self.smaller_bounds, needs_every_check=needs_every_check)
        self.ctx.ahead(argv, beside=self.search_beside(mode), **analysis_options(self.ctx, mode, limits or self.limits))

    def search_beside(self, mode: Mode) -> SearchBeside | None:
        if mode not in VERIFY_MODES or self.smaller_bounds or (self.search is not None and self.search.end is not None):
            return None
        argv = build_cbmc_argv(self.ctx, mode="bounds", inputs=self.inputs.for_mode(mode))
        command = self.ctx.command(argv, **analysis_options(self.ctx, "bounds", self.limits))
        return SearchBeside(command, self.ctx.spec.verification, self.search)

    def execute(self, mode: Mode, selected: Sequence[str] = (), limits: Limits | None = None) -> CbmcRun:
        if self.inputs is None:
            raise ValueError("the CBMC translation units were not prepared")
        if mode not in self.reserved:
            self.reserve_record(mode)
        record = self.reserved.pop(mode)
        inputs, needs_every_check, beside = self.inputs.for_mode(mode), self.inputs.need_every_check, self.search_beside(mode)
        run = execute_cbmc(self.ctx, mode, limits or self.limits, inputs, record.log_name, selected, self.smaller_bounds, beside, needs_every_check)
        self.used_s += own_solver_s(run.proc)
        self.invocations.insert(record.position, run.invocation)
        if run.proc.beside is not None:
            self.record_search(run.proc.beside, record.position + 1)
        self.record_run(run)
        if run.proc.earlier:
            self.note(f"CBMC ({mode} run): {how_it_ran(self.ctx, run.proc)}")
        if not self.details.get("cbmc_version"):
            self.details["cbmc_version"] = program_version(run.output.program)
        self.platform = self.platform or run.output.platform
        return run

    def record_run(self, run: CbmcRun) -> None:
        mode = run.mode
        self.runs[mode] = run
        self.details["argv"][mode] = run.argv
        self.details[LOOP_BOUNDS_DETAIL]["used"] |= {mode: run.smaller}
        self.details["raw"][mode] = run.raw_ref
        self.details["cost"][mode] = cost_figures(run.output)
        if not run.proc.timed_out:
            self.details["solver"][mode] = solver_name(self.ctx, run.proc)

    def record_search(self, search: BoundsSearch, position: int) -> None:
        self.used_s += sum(proc.cpu_s for proc in search.rounds)
        self.invocations[position:position] = [proc.to_invocation(TOOL, note=SEARCH_NOTE) for proc in search.rounds]
        self.use_search(search)

    def use_search(self, search: BoundsSearch) -> None:
        self.search = search
        self.details[LOOP_BOUNDS_DETAIL]["search"] = search.detail()

    def execute_checked(
        self, mode: Mode, selected: Sequence[str] = (), limits: Limits | None = None
    ) -> tuple[CbmcRun, ToolProblem | None]:
        run = self.execute(mode, selected, limits)
        return run, tool_problem(run, limits or self.limits, self.ctx, expect="goals" if mode in COVER_MODES else "result")

    def read_texts(self, inputs: ProgramInputs) -> None:
        texts = [Path(unit).read_text(encoding="utf-8") for unit in inputs.as_preprocessed]
        views = [(text, UnitView(text)) for text in texts]
        self.details["harness_assumptions"] = listed_assumptions(views[-1:])
        self.details["editable_assumptions"] = listed_assumptions(views[:-1])
        sites = [assigned_condition_sites(text, view) for text, view in views]
        self.assigned_conditions += [condition for found in sites for condition in found]
        self.harness_conditions = sites[-1]

    def refuse_pointers(self, found: Sequence[str], places: Sequence[Location] = (), *, are_copied: bool = False, cut_by: Sequence[Doubt] = ()) -> None:
        self.details[UNKNOWN_POINTERS_DETAIL] += found
        if found:
            if cut_by:
                self.details[CUT_LINKS_DETAIL] = [doubt.shown() for doubt in cut_by]
            diagnostic = unknown_pointer_diagnostic(found, places, are_copied=are_copied, may_be_cleared=self.clears_blocks_of_any_size, cut_by=cut_by)
            self.diagnostics.append(diagnostic)
            self.gap_reasons.append(diagnostic.message)
            in_the_harness = pointers_the_harness_leaves_open(self.inputs.trees[-1]) if self.inputs.trees else []
            if in_the_harness:
                self.record_unit_problem(self.ctx.spec.verification.harness, unknown_pointer_diagnostic(in_the_harness).message)

    def refuse_two_names(self, run: CbmcRun) -> None:
        found = pointers_with_two_names(run.output.messages, self.inputs.trees or ())
        if found:
            self.gap_reasons.append(TWO_NAMES.format(pointers=listed(found)))
            self.warn(TWO_NAMES_RULE_ID, self.gap_reasons[-1])

    def refuse_assigned_conditions(self, reported_by_gcc: Iterable[AssignedCondition]) -> None:
        found = refused_conditions([*self.assigned_conditions, *reported_by_gcc], self.ctx.spec.sources.editable)
        if not found:
            return
        self.gap_reasons.append(assigned_conditions_text(found))
        self.diagnostics.extend(_assigned_condition_diagnostic(item) for item in found)
        self.details["assigned_conditions"] = [item.detail() for item in found]
        harness = self.ctx.spec.verification.harness
        in_the_harness = [
            item for item in found if item in self.harness_conditions or (item.location is not None and item.location.file == harness)
        ]
        if in_the_harness:
            self.record_unit_problem(harness, assigned_conditions_text(in_the_harness))

    def record_no_body_properties(self, results: list[dict]) -> set[str]:
        callers: set[str] = set()
        for result in results:
            function = no_body_property_function(result)
            if function is None:
                continue
            if function not in self.bodiless_functions:
                self.bodiless_functions.append(function)
                self.diagnostics.append(_no_body_diagnostic(function, result))
            location = result.get("sourceLocation")
            if isinstance(location, dict) and isinstance(location.get("function"), str):
                callers.add(location["function"])
        return callers

    def report_entries_without_effect(self, run: CbmcRun) -> None:
        for text in entries_without_effect(run.output, self.ctx.spec.verification.unwindset):
            if text not in self.details["cbmc_warnings"]:
                self.details["cbmc_warnings"].append(text)
            self.warn(UNWINDSET_RULE_ID, text)

    def record_warnings(self, run: CbmcRun) -> None:
        for warning in run.output.warnings:
            text = str(warning.get("messageText", "")).strip()
            if len(self.details["cbmc_warnings"]) < MAX_RECORDED_WARNINGS:
                self.details["cbmc_warnings"].append(text)
            function = bodiless_function(text)
            if function is not None and function not in self.bodiless_functions:
                self.bodiless_functions.append(function)
                self.diagnostics.append(_no_body_diagnostic(function, warning))
            if text == ASSIGNED_CONDITION_WARNING:
                self.assigned_conditions.append(AssignedCondition(location_from_cbmc(warning.get("sourceLocation")), text))
            undeclared = undeclared_function(text)
            if undeclared is not None and undeclared not in self.undeclared_functions:
                self.undeclared_functions.append(undeclared)
                self.diagnostics.append(_undeclared_diagnostic(undeclared, warning))


def _assigned_condition_diagnostic(condition: AssignedCondition) -> Diagnostic:
    return Diagnostic(
        tool=TOOL,
        rule_id=ASSIGNED_CONDITION_RULE_ID,
        severity="warning",
        message=assigned_conditions_text([condition]),
        location=condition.location,
    )


def _no_body_diagnostic(function: str, warning: dict) -> Diagnostic:
    location = location_from_cbmc(warning.get("sourceLocation"))
    if is_modelled_bodiless(function):
        return Diagnostic(
            tool=TOOL,
            rule_id="no-body",
            severity="note",
            message=f"no body for function {function}: modelled by CBMC as a built-in or nondeterministic input",
            location=location,
        )
    return Diagnostic(
        tool=TOOL,
        rule_id="no-body",
        severity="warning",
        message=(
            f"no body for function {function}: CBMC does not model it (arbitrary return value, writes through its "
            "pointer arguments dropped, its memory accesses unchecked); the CBMC result cannot be a verified verdict"
        ),
        location=location,
    )


def _undeclared_diagnostic(function: str, warning: dict) -> Diagnostic:
    return Diagnostic(
        tool=TOOL,
        rule_id="undeclared-function",
        severity="warning",
        message=f"function {function} is not declared: " + UNDECLARED_CONSEQUENCE,
        location=location_from_cbmc(warning.get("sourceLocation")),
    )
