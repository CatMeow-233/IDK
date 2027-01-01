from __future__ import annotations

import os
import posixpath
import re
import sys
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from itertools import zip_longest
from pathlib import Path
from typing import Any

from leanc.backends.cbmc.address_reads import paths_to_address_reads
from leanc.backends.cbmc.execution import STAGE, TOOL, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.replay_harness import ReplayHarness, declared_for_replay, probes_marked_in, read_harness
from leanc.backends.cbmc.replay_inputs import InputSites, ReplayInputs, replay_inputs
from leanc.backends.cbmc.replay_request import (
    MAX_FURTHER_PATHS,
    MAX_PATHS,
    NativeRun,
    ReplayLimits,
    ReplayOption,
    RunEndings,
    constants_spelled_in,
    listed_values,
    paths_that_fit,
    replay_request,
    run_endings,
)
from leanc.backends.cbmc.text_agreement import CLANG_TOOL, ClangView, preprocessed_input_argv
from leanc.backends.cbmc.vacuity_divergence import ReachSite
from leanc.backends.clang import DIAGNOSTIC_FLAGS, compiles_of_missing_objects, own_flags, own_objects, sandbox_visible_path
from leanc.backends.counterexample.locations import is_cprover_pseudo_file, location_from_cbmc
from leanc.backends.counterexample.properties import is_reach_probe, property_class
from leanc.backends.counterexample.trace import steps_of
from leanc.backends.sanitizer.build import (
    BUILD_FIDELITY_FLAGS,
    INPUT_TYPE_BY_SUFFIX,
    SAVE_TEMPS_PREFIXES,
    instrumented_compile_flags,
)
from leanc.backends.sanitizer.plan import find_llvm_symbolizer, sanitizer_env, sanitizer_plan
from leanc.backends.sanitizer.runtime_reports import parse_sanitizer_findings
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import MIB, WALL_SECONDS_PER_CPU_SECOND, Limits, ProcResult
from leanc.foundation.sandbox import SandboxMounts
from leanc.rules.clang_tree import RefusedCode
from leanc.rules.inserted_checks import (
    CUT_POINTER, OUTSIDE_THE_NAMED_ARRAY, OUTSIDE_THE_POINTED_ARRAY, TEXT_BEYOND_THE_ARRAY, TEXT_WITHOUT_AN_END,
)
from leanc.rules.preprocessor import Origin
from leanc.specs.unapplied_flags import may_optimise
from leanc.toolchain.context import BackendContext, leanc_runtime_dir

__all__ = [
    "CHOSEN_INPUT_RE",
    "CONTRADICTION",
    "CONTRADICTION_DETAIL",
    "DETAIL_KEY",
    "FINISHED",
    "STOPPED_BECAUSE",
    "CheckedHarness",
    "Replayed",
    "options_at_a_place",
    "reason_not_to_replay",
    "fails_natively",
    "replay_harness",
    "replay_natively",
    "start_replay_build",
]

DETAIL_KEY = "native_replay"
CONTRADICTION_DETAIL = "native_contradiction"
NOT_RUN = "not_run"
RULE_ID = "native-replay"
SANITIZER_GATE = "sanitizer"
REPLAY_DIR = "replay"
RUNTIME_SOURCE, MOVES_SOURCE = "harness_replay.c", "harness_replay_moves.c"
PROGRAM_NAME, PROGRAM_WITH_EVERY_CALL, PROGRAM_ELSEWHERE = "replay", "replay_every_call", "replay_elsewhere"
PROGRAM_OF_THE_PROJECT = OWN_BUILD_DETAIL = "own_build"
RUN_OF = {
    PROGRAM_NAME: "native replay",
    PROGRAM_WITH_EVERY_CALL: "native replay without inlining",
    PROGRAM_ELSEWHERE: "native replay at another place",
    PROGRAM_OF_THE_PROJECT: "native replay without sanitizers",
}
BUDGET_S = 10.0
RUN_LIMIT_S = 2.0
TIME_TO_REPORT_S = 1.0
LIMITED_BY_THE_RUNTIME = 0
NO_RESULT_CODE, NOT_STARTED_CODE = 67, 68
OTHER_PLACES = 16
REDZONES = (16, 32, 64)
MAX_PRINTED_BYTES = 6 * MIB
CHANGED_COPIES = 512
MAX_RUNS_CUT_SHORT = 3
MAX_TREE_BYTES = 64 * MIB
PLAN = sanitizer_plan(("address", "undefined"))
HARNESS_PLAN = sanitizer_plan(("address",))
LAST_ARRAYS_HAVE_THEIR_LENGTH = "-fstrict-flex-arrays=1"
NO_INLINING = "-fno-inline"
SAME_UNINITIALISED_BYTES, OTHER_UNINITIALISED_BYTES = "-ftrivial-auto-var-init=pattern", "-ftrivial-auto-var-init=zero"
REPORTS_COMPARISONS = ("-Xclang", "-fsanitize-coverage-type=1", "-Xclang", "-fsanitize-coverage-trace-cmp")
QUIET_FLAGS = (*DIAGNOSTIC_FLAGS, "-w", "-Wno-error", "-Qunused-arguments")
TREE_FLAGS = (*QUIET_FLAGS, *AST_DUMP_FLAGS)
HARNESS_FLAGS = (
    *QUIET_FLAGS, "-gline-tables-only", "-O0", *BUILD_FIDELITY_FLAGS, *HARNESS_PLAN.compile_flags, *REPORTS_COMPARISONS,
)
RUNTIME_FLAGS = ("-std=c17", "-O0", "-fno-builtin", "-c", "-o")
WRAP_FLAGS = tuple(f"-Wl,--wrap={name}" for name in ("main", "malloc", "calloc", "realloc"))
CHECKED_IN_ALL_CODE = frozenset({"assertion", "pointer_dereference", "precondition_instance"})
CHECKED_IN_EDITABLE_CODE = frozenset({"array_bounds", "division-by-zero", "undefined-shift"})
WITHIN_ONE_OBJECT = (OUTSIDE_THE_NAMED_ARRAY, OUTSIDE_THE_POINTED_ARRAY, TEXT_BEYOND_THE_ARRAY, TEXT_WITHOUT_AN_END, CUT_POINTER)
SIGNED_ARITHMETIC_RE = re.compile(r"arithmetic overflow on signed (?!.*type conversion)")
FAILED_CHECK_RE = re.compile(r"LEANC-REPLAY-FAILED (?P<file>[^:]*):(?P<line>[0-9]*):(?P<text>.*)")
ENDED_RE = re.compile(r"LEANC-REPLAY-ENDED (?P<how>(?:signal|exit status) [0-9]+)")

FINISHED, CONTRADICTION, ASSUMPTION_FAILED, INPUT_MISSING = 60, 61, 62, 63
ENDS_WITHOUT_A_FAILURE = frozenset({FINISHED, INPUT_MISSING})
SAYS_NOTHING = frozenset({NO_RESULT_CODE, NOT_STARTED_CODE})
NO_RESULT = "no result (time limit, memory limit, or exit(0) before the end of main)"
NOT_STARTED = (
    f"not started (time limit of the whole step, more than {MAX_PATHS + MAX_FURTHER_PATHS} inputs, or a changed copy after {MAX_RUNS_CUT_SHORT} runs that "
    "reached the time or memory limit)"
)
IMPOSSIBLE_BOOL = "a changed copy put a byte other than 0 and 1 where the program reads a bool from memory of malloc"
STOPPED_BECAUSE = {
    ASSUMPTION_FAILED: "an assumption of the harness does not hold",
    INPUT_MISSING: "the harness asks for more inputs than CBMC's path holds",
    64: "the harness asks for fewer inputs than CBMC's path holds",
    65: "the harness asks for another input than the one CBMC's path holds next",
    66: "an allocation failed",
    NO_RESULT_CODE: NO_RESULT,
    NOT_STARTED_CODE: NOT_STARTED,
    69: IMPOSSIBLE_BOOL,
}
NOT_TAKEN_OVER = (
    "a value that the compiled program cannot take over as CBMC chose it (a pointer, a union, a long double, bytes that realloc "
    "adds, an input that a library model makes up, the start of a static object, which the inductive gate leaves open, or calls on both "
    "sides of an assignment, whose order CBMC and clang choose differently)"
)
NO_SANITIZER_GATE = "the spec has no sanitizer gate, so no gate runs the editable code"
NOT_ON_THIS_SYSTEM = "only done on Linux"
NO_INPUT = "CBMC gave no path through the harness"
NOT_OPTIMISED = "compile.flags asks for no optimisation"
NO_FINISHED_RUN = "no run of the build with sanitizers came to the end of the harness"
DISAGREE = "CBMC and the compiled program disagree: CBMC found no violation, but"
UNREPORTED_UNDEFINED_BEHAVIOUR = "the compiled program has undefined behaviour that CBMC did not report:"
BUILDS_DISAGREE = "the program as the project builds it (compile.flags as they are, no sanitizers) and the build with sanitizers disagree:"
SAME_INPUT_PASSES = (
    ", which the build with sanitizers passes with the same input: the source leaves something open that no sanitizer reports, or the compiler "
    "translates it wrongly with these options; write the code in another way, or change the optimisation level in compile.flags"
)
UNDEFINED_BEHAVIOUR_TOOL = "ubsan"
OTHER_BYTE_IN_A_BOOL = "not a valid value for type '_Bool'"
BOOL_REMEDY = "; if the harness leaves this memory unset, assume that the byte is 0 or 1, or set the member with nondet_bool()"
CONTRADICTION_TEXT = "{conclusion} with {inputs} the compiled program {finding}"
INVENTED_PROBE = (
    "CBMC reaches the LEANC_REACH at {place} only with values that the compiled program does not have: with the same input ({values}) the "
    "compiled program stops at an assumption before it, and none of the other inputs that Lean C tried reaches it, so nothing shows that "
    "the harness checks anything there"
)
CHOSEN_BY_CBMC = "an input that CBMC chose for a path through the harness ({values}),"
CHANGED_COPY = "an input that Lean C made by changing one that CBMC chose, and that the harness accepts ({values}),"
CHOSEN_INPUT_RE = re.compile(r"(?:an input that (?:CBMC|Lean C) [^(]*|the same input )\((?:[^()]|\(\))*\)")


@dataclass(frozen=True)
class _Finding:
    text: str
    places: tuple[Location, ...] = ()
    conclusion: str = DISAGREE
    remedy: str = ""

    def located_text(self) -> str:
        return self.text + (f" at {' or '.join(place.short() for place in self.places)}" if self.places else "") + self.remedy


@dataclass(frozen=True)
class CheckedHarness:
    source: str
    view: ClangView
    checks: Sequence[dict]
    traces: Sequence[Sequence[dict]]
    probes: Sequence[ReachSite] = ()
    static_objects_are_open: bool = False
    further_traces: Sequence[Sequence[dict]] = ()


EndedElsewhere = Mapping[bytes, NativeRun | None]
RunsElsewhere = Callable[[Sequence[NativeRun]], "list[EndedElsewhere] | Diagnostic"]


@dataclass(frozen=True)
class Replayed:
    details: dict[str, Any]
    harness: ReplayHarness | None = None
    runs: tuple[NativeRun, ...] = ()
    elsewhere: RunsElsewhere = lambda _: []


@dataclass
class _Replay:
    ctx: BackendContext
    stage: str
    harness: CheckedHarness
    invocations: list[ToolInvocation]
    directory: Path
    build_limits: Limits

    @property
    def options(self) -> dict[str, Any]:
        return {
            "limits": replace(self.build_limits, max_output_bytes=MAX_TREE_BYTES),
            "cwd": snapshot_cwd(self.ctx),
            "mounts": self.ctx.mounts(extra_ro=[sandbox_visible_path(leanc_runtime_dir())]),
        }

    def clang(self, what: str, argv: list[str], *, logged: bool = True) -> ProcResult | str:
        ctx = self.ctx
        argv = [argument for argument in argv if not argument.startswith(SAVE_TEMPS_PREFIXES)]
        proc = ctx.run(argv, **self.options)
        log_name = ctx.log_name(self.stage, f"native replay {what}") if logged else None
        self.invocations.append(proc.to_invocation(CLANG_TOOL, ctx.run_dir, log_name))
        problem = auxiliary_run_problem(f"clang ({what})", proc, self.options["limits"])
        return proc if problem is None else problem.summary

    def harness_argv(self, flags: Sequence[str], source: Path) -> list[str]:
        return preprocessed_input_argv(self.harness.view.unit.view_argv, tuple(flags), sandbox_visible_path(source))

    def written(self, name: str, text: str) -> Path:
        path, content = self.directory / name, text.encode("utf-8")
        if not path.is_file() or path.read_bytes() != content:
            path.write_bytes(content)
        return path

    def tree_argv(self, text: str) -> list[str]:
        return self.harness_argv(TREE_FLAGS, self.written("harness.i", text))

    @property
    def text(self) -> str:
        return declared_for_replay(self.harness.view.own_text, self.harness.probes)

    def harness_read_from(self, text: str, tree: ProcResult) -> ReplayHarness | str:
        try:
            return read_harness(text, tree.stdout, static_objects_are_open=self.harness.static_objects_are_open)
        except RefusedCode as unreadable:
            return str(unreadable)

    def start_build(self) -> None:
        text = self.text

        def start_compiling(tree: ProcResult) -> None:
            harness = self.harness_read_from(text, tree)
            if not isinstance(harness, str):
                can_link = may_optimise(self.ctx.spec.compile.flags) and not compiles_of_missing_objects(self.ctx)
                own_build = [self.link_as_the_project_builds()] if can_link else []
                self.start_in_turn([*self.build_steps(harness.text).values(), *own_build])

        self.ctx.ahead(self.tree_argv(text), start_compiling, leftovers=(str(self.directory),), **self.options)

    def start_in_turn(self, steps: list[list[str]]) -> None:
        if steps:
            self.ctx.ahead(steps[0], lambda _: self.start_in_turn(steps[1:]), leftovers=(str(self.directory),), **self.options)

    def build(self) -> ReplayHarness | str:
        text = self.text
        tree = self.clang("syntax tree of the harness", self.tree_argv(text), logged=False)
        harness = tree if isinstance(tree, str) else self.harness_read_from(text, tree)
        if isinstance(harness, str):
            return harness
        for what, argv in self.build_steps(harness.text).items():
            built = self.clang(what, argv)
            if isinstance(built, str):
                return built
        return harness

    def object(self, name: str) -> str:
        return str(self.directory / f"{name}.o")

    def compile_harness(self, text: str, unset_bytes: str, name: str) -> list[str]:
        return self.harness_argv((*HARNESS_FLAGS, unset_bytes, "-c", "-o", self.object(name)), self.written("harness_replay.i", text))

    def compile_runtime(self, source: str, name: str) -> list[str]:
        return [str(self.ctx.tools.clang), *RUNTIME_FLAGS, self.object(name), sandbox_visible_path(leanc_runtime_dir() / source)]

    def link(self, program: str, unset_bytes: str, harness: str, *before: str) -> list[str]:
        sanitized = [LAST_ARRAYS_HAVE_THEIR_LENGTH, *instrumented_compile_flags(self.ctx, PLAN)]
        compiler = [str(self.ctx.tools.clang), *sanitized, unset_bytes, *REPORTS_COMPARISONS, *before]
        objects = [INPUT_TYPE_BY_SUFFIX, self.object(harness), self.object("runtime")]
        return [*compiler, *self.ctx.spec.sources.editable, *objects, *WRAP_FLAGS, "-o", str(self.directory / program)]

    def link_as_the_project_builds(self) -> list[str]:
        objects = [*own_objects(self.ctx), self.object("harness"), self.object("runtime")]
        compiler = [str(self.ctx.tools.clang), *own_flags(self.ctx), *PLAN.compile_flags]
        return [*compiler, *objects, *WRAP_FLAGS, "-o", str(self.directory / PROGRAM_OF_THE_PROJECT)]

    def build_steps(self, harness_text: str) -> dict[str, list[str]]:
        return {
            "compile the harness": self.compile_harness(harness_text, SAME_UNINITIALISED_BYTES, "harness"),
            "compile the runtime": self.compile_runtime(RUNTIME_SOURCE, "runtime"),
            "build": self.link(PROGRAM_NAME, SAME_UNINITIALISED_BYTES, "harness"),
            "build without inlining": self.link(PROGRAM_WITH_EVERY_CALL, SAME_UNINITIALISED_BYTES, "harness", NO_INLINING),
        }

    def steps_elsewhere(self, harness_text: str) -> dict[str, list[str]]:
        moves = ("-Xlinker", self.object("moves"))
        return {
            "compile the harness with other unset bytes": self.compile_harness(harness_text, OTHER_UNINITIALISED_BYTES, "harness_elsewhere"),
            "compile what moves the static objects": self.compile_runtime(MOVES_SOURCE, "moves"),
            "build for other places": self.link(PROGRAM_ELSEWHERE, OTHER_UNINITIALISED_BYTES, "harness_elsewhere", *moves),
        }

    def places_of_check(self, text: str) -> tuple[Location, ...]:
        found = (location_from_cbmc(check.get("sourceLocation")) for check in self.harness.checks if check.get("description") == text)
        return tuple({place.short(): place for place in found if place is not None}.values())

    def finding(self, stderr: str) -> _Finding:
        failed = FAILED_CHECK_RE.match(stderr)
        if failed is not None:
            text = failed["text"]
            places = (Location(file=failed["file"], line=int(failed["line"])),) if failed["line"] else self.places_of_check(text)
            return _Finding(f"fails the check `{text}`", places)
        ended = ENDED_RE.match(stderr)
        if ended is not None:
            return _Finding(f"ends before the end of the harness with {ended['how']}")
        spec = self.ctx.spec
        project_files = {*spec.protected_paths(), *spec.sources.editable}
        reports = parse_sanitizer_findings(stderr, project_files=project_files, base_dir=str(snapshot_cwd(self.ctx)))
        if not reports:
            return _Finding("stops with a sanitizer report that Lean C cannot read")
        report = reports[0].diagnostic
        conclusion = UNREPORTED_UNDEFINED_BEHAVIOUR if report.tool == UNDEFINED_BEHAVIOUR_TOOL else DISAGREE
        remedy = BOOL_REMEDY if OTHER_BYTE_IN_A_BOOL in report.message else ""
        return _Finding(f"stops with `{report.message}`", (report.location,) if report.location else (), conclusion, remedy)

    def contradiction(self, inputs: str, stderr: str, program: str = PROGRAM_NAME) -> Diagnostic:
        finding = self.finding(stderr)
        if program == PROGRAM_OF_THE_PROJECT:
            finding = replace(finding, conclusion=BUILDS_DISAGREE, remedy=SAME_INPUT_PASSES)
        text = CONTRADICTION_TEXT.format(conclusion=finding.conclusion, inputs=inputs, finding=finding.located_text())
        location = finding.places[0] if len(finding.places) == 1 else None
        return Diagnostic(tool=TOOL, rule_id=RULE_ID, severity="error", message=text, location=location)

    def request(self, paths: Sequence[ReplayInputs], options: ReplayOption, copies: int, place: int = 0) -> bytes:
        ctx, sources = self.ctx, self.ctx.spec.sources
        texts = [
            (ctx.snapshot_dir / source).read_text(encoding="utf-8", errors="replace")
            for source in (self.harness.source, *sources.editable, *sources.headers)
        ]
        limits = ReplayLimits(ctx.spec.tests.memory_mb, ctx.timeout(RUN_LIMIT_S), ctx.timeout(BUDGET_S))
        return replay_request(
            paths, copies=copies, constants=constants_spelled_in(texts), harness_text=texts[0], limits=limits, options=options,
            place=place,
        )

    def run(self, program: str, request: bytes, more_options: Sequence[str] = ()) -> ProcResult:
        ctx = self.ctx
        symbolizer = find_llvm_symbolizer(str(ctx.tools.clang), ctx.tools.clang_version, sandbox_active=ctx.sandbox.active)
        env = sanitizer_env(PLAN, LIMITED_BY_THE_RUNTIME, symbolizer)
        env["ASAN_OPTIONS"] = ":".join([env["ASAN_OPTIONS"], *more_options])
        timeout_s = WALL_SECONDS_PER_CPU_SECOND * (ctx.timeout(BUDGET_S) + TIME_TO_REPORT_S)
        proc = ctx.run(
            [str(self.directory / program)],
            limits=Limits(timeout_s=timeout_s, max_output_bytes=MAX_PRINTED_BYTES),
            cwd=self.directory,
            env_extra=env,
            stdin_data=request,
            mounts=SandboxMounts(ro=[str(self.directory)], rw=[]),
        )
        self.invocations.append(proc.to_invocation(RULE_ID, ctx.run_dir, ctx.log_name(self.stage, RUN_OF[program])))
        return proc

    def run_paths(
        self, program: str, paths: list[ReplayInputs], sites: InputSites, options: ReplayOption = ReplayOption.NONE, copies: int = 0,
        copies_among_the_paths: int = 0,
    ) -> RunEndings | Diagnostic:
        proc = self.run(program, self.request(paths, options, copies))
        endings = run_endings(proc.stdout)
        if proc.exit_code == CONTRADICTION:
            inputs = CHOSEN_BY_CBMC if len(endings.codes) <= len(paths) - copies_among_the_paths else CHANGED_COPY
            return self.contradiction(inputs.format(values=listed_values(endings.taken, sites, paths)), proc.stderr, program)
        has_all_results = proc.exit_code == FINISHED and len(endings.codes) >= len(paths)
        return endings if has_all_results else replace(endings, codes=(NO_RESULT_CODE,) * len(paths))

    def run_as_the_project_builds(self, runs: Sequence[NativeRun], sites: InputSites) -> dict | Diagnostic:
        if not may_optimise(self.ctx.spec.compile.flags):
            return {NOT_RUN: NOT_OPTIMISED}
        is_copy: dict[bytes, bool] = {}
        for run in runs:
            is_copy.setdefault(run.taken, run.is_copy)
        if not is_copy:
            return {NOT_RUN: NO_FINISHED_RUN}
        for argv in (*compiles_of_missing_objects(self.ctx), self.link_as_the_project_builds()):
            built = self.clang("build without sanitizers", argv)
            if isinstance(built, str):
                return {NOT_RUN: built}
        paths = [ReplayInputs(taken, exact=True) for taken in is_copy]
        options, copies = ReplayOption.BLOCKS_MAY_BE_REMOVED, sum(is_copy.values())
        endings = self.run_paths(PROGRAM_OF_THE_PROJECT, paths, sites, options, copies_among_the_paths=copies)
        return endings if isinstance(endings, Diagnostic) else _counts([_why_not_completed(code) for code in endings.codes])

    def runs_elsewhere(self, harness: ReplayHarness, runs: Sequence[NativeRun]) -> list[EndedElsewhere] | Diagnostic:
        paths = [ReplayInputs(run.taken, exact=True) for run in runs]
        ended: list[EndedElsewhere] = []
        used_s = 0.0
        if any(isinstance(self.clang(what, argv), str) for what, argv in self.steps_elsewhere(harness.text).items()):
            return ended
        for place in range(1, OTHER_PLACES + 1):
            request = self.request(paths, ReplayOption.KEEPS_RUNS, copies=0, place=place)
            proc = self.run(PROGRAM_ELSEWHERE, request, options_at_a_place(place))
            endings = run_endings(proc.stdout)
            if proc.exit_code == CONTRADICTION:
                inputs = CHANGED_COPY if runs[len(endings.codes) - 1].is_copy else CHOSEN_BY_CBMC
                return self.contradiction(inputs.format(values=listed_values(endings.taken, harness.sites, paths)), proc.stderr)
            stopped = {run.taken: None for run, code in zip(runs, endings.codes, strict=False) if code not in SAYS_NOTHING}
            ended.append(stopped | {run.taken: run for run in endings.finished})
            used_s += proc.cpu_s
            if used_s > self.ctx.timeout(BUDGET_S):
                break
        return ended

    def probe_that_only_cbmc_reaches(self, stopped: Sequence[ReplayInputs], not_reached: Sequence[Origin], sites: InputSites) -> Diagnostic | None:
        for trace in self.harness.traces:
            place, inputs = _probe_at_the_end(trace), replay_inputs(trace, sites)
            if place in not_reached and inputs in stopped:
                location = Location(file=place.file, line=place.line)
                text = INVENTED_PROBE.format(place=location.short(), values=listed_values(inputs.data, sites, stopped))
                return Diagnostic(tool=TOOL, rule_id=RULE_ID, severity="error", message=text, location=location)
        return None

    def what_each_path_does(self, harness: ReplayHarness) -> list[bool | None]:
        chosen = [replay_inputs(trace, harness.sites) for trace in self.harness.traces]
        paths = paths_that_fit(list(dict.fromkeys(chosen)), MAX_PATHS)
        request = self.request(paths, ReplayOption.REPLAYS_EVERY_PATH, copies=0)
        endings = [run_endings(self.run(program, request).stdout).codes for program in (PROGRAM_NAME, PROGRAM_WITH_EVERY_CALL)]
        found = {inputs: _fails(codes, inputs.exact) for inputs, codes in zip(paths, zip_longest(*endings, fillvalue=NO_RESULT_CODE))}
        return [found.get(inputs) for inputs in chosen]

    def replay(self, harness: ReplayHarness) -> Replayed | Diagnostic:
        sites = harness.sites
        chosen, for_conditions = ([replay_inputs(trace, sites) for trace in found] for found in (self.harness.traces, self.harness.further_traces))
        paths = paths_that_fit(list(dict.fromkeys(chosen)), MAX_PATHS)
        endings = self.run_paths(PROGRAM_NAME, paths, sites, ReplayOption.KEEPS_RUNS, CHANGED_COPIES)
        if isinstance(endings, Diagnostic):
            return endings
        copies = [_why_not_completed(code) for code in endings.codes[len(paths) :]]
        with_numbers = tuple(run for run in endings.finished if run.looks)
        all_chosen = dict.fromkeys((*chosen, *for_conditions))
        further = paths_that_fit([inputs for inputs in all_chosen if inputs not in paths], MAX_FURTHER_PATHS)
        if further:
            others = self.run_paths(PROGRAM_NAME, further, sites, ReplayOption.KEEPS_RUNS)
            if isinstance(others, Diagnostic):
                return others
            endings, paths = endings.with_those_of(others, len(paths)), [*paths, *further]
        codes = endings.codes
        completed = [inputs for code, inputs in zip(codes, paths, strict=False) if code == FINISHED]
        repeated = self.run_paths(PROGRAM_WITH_EVERY_CALL, completed, sites) if completed else endings
        if isinstance(repeated, Diagnostic):
            return repeated
        own_build = self.run_as_the_project_builds(endings.finished, sites)
        if isinstance(own_build, Diagnostic):
            return own_build
        chosen_by_cbmc = [_why_not_completed(code, inputs.exact) for code, inputs in zip(codes, paths, strict=False)]
        chosen_by_cbmc += [NOT_STARTED] * (len(all_chosen) - len(paths))
        changed_copies = {**_counts(copies), "from_comparisons": endings.from_comparisons if copies else 0}
        judged = [] if harness.assumes_an_address else paths
        stopped = [inputs for code, inputs in zip(codes, judged, strict=False) if code == ASSUMPTION_FAILED and inputs.exact]
        not_reached = [place for place, number in probes_marked_in(harness.text, self.harness.probes).items() if not endings.reached >> number & 1]
        invented = self.probe_that_only_cbmc_reaches(stopped, not_reached, sites)
        if invented is not None:
            return invented
        details = {**_counts(chosen_by_cbmc), "changed_copies": changed_copies, "probes_not_reached": [f"{place.file}:{place.line}" for place in not_reached]}
        details[OWN_BUILD_DETAIL] = own_build
        return Replayed(details, harness, with_numbers, partial(self.runs_elsewhere, harness))


def options_at_a_place(place: int) -> tuple[str, str]:
    return "detect_stack_use_after_return=0", f"redzone={REDZONES[place % len(REDZONES)]}"


def _probe_at_the_end(trace: Sequence[dict]) -> Origin | None:
    last = trace[-1] if trace else {}
    location = location_from_cbmc(last.get("sourceLocation")) if is_reach_probe({"description": last.get("reason")}) else None
    return None if location is None or location.file is None or location.line is None else Origin(posixpath.normpath(location.file), location.line)


def _fails(codes: Collection[int], exact: bool) -> bool | None:
    if CONTRADICTION in codes:
        return True
    return False if exact and ENDS_WITHOUT_A_FAILURE.issuperset(codes) else None


def _why_not_completed(code: int, exact: bool = True) -> str | None:
    if code == FINISHED:
        return None if exact else NOT_TAKEN_OVER
    return STOPPED_BECAUSE.get(code, NO_RESULT)


def _counts(reasons: Sequence[str | None]) -> dict:
    return {"inputs": len(reasons), "not_completed": dict(Counter(reason for reason in reasons if reason is not None))}


def reason_not_to_replay(ctx: BackendContext) -> str | None:
    if not sys.platform.startswith("linux"):
        return NOT_ON_THIS_SYSTEM
    if SANITIZER_GATE not in ctx.spec.gates:
        return NO_SANITIZER_GATE
    allowed, why = ctx.may_execute_untrusted()
    return None if allowed else why


def _new_replay(
    ctx: BackendContext, stage: str, harness: CheckedHarness, invocations: list[ToolInvocation], build_limits: Limits
) -> _Replay:
    directory = Path(os.path.realpath(ctx.build_dir)) / stage / REPLAY_DIR
    directory.mkdir(parents=True, exist_ok=True)
    return _Replay(ctx, stage, harness, invocations, directory, build_limits)


def start_replay_build(
    ctx: BackendContext, stage: str, source: str, view: ClangView, probes: Sequence[ReachSite], build_limits: Limits
) -> None:
    if ctx.pool.starts_ahead and reason_not_to_replay(ctx) is None:
        _new_replay(ctx, stage, CheckedHarness(source, view, checks=(), traces=(), probes=probes), [], build_limits).start_build()


def replay_harness(
    ctx: BackendContext, stage: str, harness: CheckedHarness, invocations: list[ToolInvocation], build_limits: Limits
) -> Replayed | Diagnostic:
    reason = reason_not_to_replay(ctx) or (None if harness.traces else NO_INPUT)
    if reason is not None:
        return Replayed({NOT_RUN: reason})
    replay = _new_replay(ctx, stage, harness, invocations, build_limits)
    built = replay.build()
    return Replayed({NOT_RUN: built}) if isinstance(built, str) else replay.replay(built)


def _is_checked_natively(result: dict, editable: Collection[str]) -> bool:
    location = location_from_cbmc(result.get("sourceLocation"))
    if location is None or location.file is None or is_cprover_pseudo_file(location.file):
        return False
    description = str(result.get("description"))
    if description.startswith(WITHIN_ONE_OBJECT):
        return False
    kind = property_class(result.get("property"), description)
    in_editable_code = kind in CHECKED_IN_EDITABLE_CODE or SIGNED_ARITHMETIC_RE.match(description) is not None
    return kind in CHECKED_IN_ALL_CODE or (location.file in editable and in_editable_code)


def fails_natively(gate: CbmcGate, violated: Sequence[dict]) -> list[bool | None]:
    nothing_known: list[bool | None] = [None] * len(violated)
    if reason_not_to_replay(gate.ctx) is not None or not gate.inputs.clang_views:
        return nothing_known
    harness = CheckedHarness(
        source=gate.ctx.spec.verification.harness,
        view=gate.inputs.clang_views[-1],
        checks=(),
        traces=[steps_of(result.get("trace")) for result in violated],
        probes=gate.inputs.sites,
    )
    replay = _new_replay(gate.ctx, STAGE, harness, gate.invocations, gate.limits)
    built = replay.build()
    if isinstance(built, str):
        return nothing_known
    editable = gate.ctx.spec.sources.editable
    return [
        fails if fails or _is_checked_natively(result, editable) else None
        for result, fails in zip(violated, replay.what_each_path_does(built), strict=True)
    ]


def _paths_through_the_harness(gate: CbmcGate) -> list[list[dict]]:
    covering = [test.get("trace") for test in gate.runs["paths"].output.tests] if "paths" in gate.runs else []
    probes = gate.runs["vacuity"].output.results or [] if "vacuity" in gate.runs else []
    addresses = paths_to_address_reads(gate) if reason_not_to_replay(gate.ctx) is None else []
    traces = (*addresses, *covering, *(result.get("trace") for result in probes if is_reach_probe(result)))
    return [steps_of(trace) for trace in traces if trace]


def replay_natively(gate: CbmcGate) -> Replayed | Diagnostic:
    harness = CheckedHarness(
        source=gate.ctx.spec.verification.harness,
        view=gate.inputs.clang_views[-1],
        checks=gate.runs["verify"].output.results or [],
        traces=_paths_through_the_harness(gate),
        further_traces=[steps_of(test.get("trace")) for test in gate.runs["conditions"].output.tests] if "conditions" in gate.runs else (),
        probes=gate.inputs.sites,
    )
    replayed = replay_harness(gate.ctx, STAGE, harness, gate.invocations, gate.limits)
    if isinstance(replayed, Replayed):
        gate.details[DETAIL_KEY] = replayed.details
    return replayed
