from __future__ import annotations

import os
import re
import sys
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.execution import STAGE, TOOL, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.replay_harness import declared_for_replay, read_harness
from leanc.backends.cbmc.replay_inputs import InputSites, ReplayInputs, replay_inputs
from leanc.backends.cbmc.replay_request import (
    MAX_LISTED_INPUTS,
    MAX_PATHS,
    ReplayLimits,
    RunEndings,
    constants_spelled_in,
    listed_values,
    paths_that_fit,
    replay_request,
    run_endings,
)
from leanc.backends.cbmc.text_agreement import CLANG_TOOL, ClangView, preprocessed_input_argv
from leanc.backends.clang import DIAGNOSTIC_FLAGS, sandbox_visible_path
from leanc.backends.counterexample.inputs import extract_inputs
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.backends.counterexample.properties import is_reach_probe
from leanc.backends.counterexample.trace import steps_of
from leanc.backends.sanitizer.build import (
    BUILD_FIDELITY_FLAGS,
    INPUT_TYPE_BY_SUFFIX,
    SAVE_TEMPS_PREFIXES,
    instrumented_compile_flags,
)
from leanc.backends.sanitizer.plan import find_llvm_symbolizer, sanitizer_env, sanitizer_plan
from leanc.backends.sanitizer.runtime_reports import parse_sanitizer_findings
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import MIB, Limits, ProcResult
from leanc.foundation.sandbox import SandboxMounts
from leanc.rules.clang_tree import RefusedCode
from leanc.toolchain.context import BackendContext, leanc_runtime_dir

__all__ = ["CONTRADICTION", "DETAIL_KEY", "FINISHED", "STOPPED_BECAUSE", "native_disagreement", "reason_not_to_replay"]

DETAIL_KEY = "native_replay"
NOT_RUN = "not_run"
RULE_ID = "native-replay"
SANITIZER_GATE = "sanitizer"
REPLAY_DIR = "replay"
RUNTIME_SOURCE = "harness_replay.c"
PROGRAM_NAME = "replay"
BUDGET_S = 10.0
RUN_LIMIT_S = 2.0
SMALLEST_LIMIT_S = 0.1
TIME_TO_REPORT_S = 1.0
LIMITED_BY_THE_RUNTIME = 0
NO_RESULT_CODE, NOT_STARTED_CODE = 67, 68
CHANGED_COPIES = 256
MAX_RUNS_CUT_SHORT = 3
MAX_TREE_BYTES = 64 * MIB
PLAN = sanitizer_plan(("address", "undefined"))
HARNESS_PLAN = sanitizer_plan(("address",))
SAME_UNINITIALISED_BYTES = "-ftrivial-auto-var-init=pattern"
QUIET_FLAGS = (*DIAGNOSTIC_FLAGS, "-w", "-Wno-error", "-Qunused-arguments")
TREE_FLAGS = (*QUIET_FLAGS, "-fsyntax-only", "-Xclang", "-ast-dump=json")
HARNESS_FLAGS = (
    *QUIET_FLAGS, "-gline-tables-only", "-O0", *BUILD_FIDELITY_FLAGS, *HARNESS_PLAN.compile_flags, SAME_UNINITIALISED_BYTES, "-c", "-o",
)
RUNTIME_FLAGS = ("-std=c17", "-O1", "-c", "-o")
WRAP_FLAGS = tuple(f"-Wl,--wrap={name}" for name in ("main", "malloc", "calloc", "realloc"))
FAILED_CHECK_RE = re.compile(r"LEANC-REPLAY-FAILED (?P<file>[^:]*):(?P<line>[0-9]*):(?P<text>.*)")

FINISHED, CONTRADICTION = 60, 61
NO_RESULT = "no result (time limit, memory limit, a signal or an exit before the end of main)"
NOT_STARTED = (
    f"not started (time limit of the whole step, more than {MAX_PATHS} inputs, or a changed copy after {MAX_RUNS_CUT_SHORT} runs that "
    "reached the time or memory limit)"
)
STOPPED_BECAUSE = {
    62: "an assumption of the harness does not hold",
    63: "the harness asks for more inputs than CBMC's path holds",
    64: "the harness asks for fewer inputs than CBMC's path holds",
    65: "the harness asks for another input than the one CBMC's path holds next",
    66: "an allocation failed",
    NO_RESULT_CODE: NO_RESULT,
    NOT_STARTED_CODE: NOT_STARTED,
}
NOT_TAKEN_OVER = (
    "a value that the compiled program cannot take over as CBMC chose it (a pointer, a union, a long double, bytes that realloc "
    "adds, an input that a library model makes up, or calls on both sides of an assignment, whose order CBMC and clang choose "
    "differently)"
)
NO_SANITIZER_GATE = "the spec has no sanitizer gate, so no gate runs the editable code"
NOT_ON_THIS_SYSTEM = "only done on Linux"
NO_INPUT = "CBMC gave no path through the harness"
DISAGREE = "CBMC and the compiled program disagree: CBMC found no violation, but"
UNREPORTED_UNDEFINED_BEHAVIOUR = "the compiled program has undefined behaviour that CBMC did not report:"
UNDEFINED_BEHAVIOUR_TOOL = "ubsan"
CONTRADICTION_TEXT = "{conclusion} with {inputs} the compiled program {finding}"
CHOSEN_BY_CBMC = "an input that CBMC chose for a path through the harness ({values})"
CHANGED_COPY = "an input that Lean C made by changing one that CBMC chose, and that the harness accepts ({values}),"
OTHER_VALUES = "; the run did not get every value as listed: {why}"


@dataclass(frozen=True)
class _Finding:
    text: str
    places: tuple[Location, ...] = ()
    conclusion: str = DISAGREE

    def located_text(self) -> str:
        return self.text + (f" at {' or '.join(place.short() for place in self.places)}" if self.places else "")


@dataclass(frozen=True)
class CheckedHarness:
    source: str
    view: ClangView
    checks: Sequence[dict]
    traces: Sequence[Sequence[dict]]


@dataclass
class _Replay:
    ctx: BackendContext
    stage: str
    harness: CheckedHarness
    invocations: list[ToolInvocation]
    directory: Path
    deadline: float

    def seconds_left(self) -> float:
        return self.deadline - time.monotonic()

    def clang(self, what: str, argv: list[str], *, logged: bool = True) -> ProcResult | str:
        ctx = self.ctx
        limits = Limits(timeout_s=max(self.seconds_left(), SMALLEST_LIMIT_S), max_output_bytes=MAX_TREE_BYTES)
        argv = [argument for argument in argv if not argument.startswith(SAVE_TEMPS_PREFIXES)]
        mounts = ctx.mounts(extra_ro=[sandbox_visible_path(leanc_runtime_dir())])
        proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx), mounts=mounts)
        log_name = ctx.log_name(self.stage, f"native replay {what}") if logged else None
        self.invocations.append(proc.to_invocation(CLANG_TOOL, ctx.run_dir, log_name))
        problem = auxiliary_run_problem(f"clang ({what})", proc, limits)
        return proc if problem is None else problem.summary

    def harness_argv(self, flags: Sequence[str], source: Path) -> list[str]:
        return preprocessed_input_argv(self.harness.view.unit.view_argv, tuple(flags), sandbox_visible_path(source))

    def written(self, name: str, text: str) -> Path:
        path = self.directory / name
        path.write_text(text, encoding="utf-8")
        return path

    def build(self) -> InputSites | str:
        ctx = self.ctx
        text = declared_for_replay(self.harness.view.own_text)
        tree = self.clang("syntax tree of the harness", self.harness_argv(TREE_FLAGS, self.written("harness.i", text)), logged=False)
        if isinstance(tree, str):
            return tree
        try:
            harness = read_harness(text, tree.stdout)
        except RefusedCode as unreadable:
            return str(unreadable)
        clang, runtime = str(ctx.tools.clang), leanc_runtime_dir() / RUNTIME_SOURCE
        objects = [str(self.directory / name) for name in ("harness.o", "runtime.o")]
        program = [
            clang, *instrumented_compile_flags(ctx, PLAN), SAME_UNINITIALISED_BYTES, *ctx.spec.sources.editable,
            INPUT_TYPE_BY_SUFFIX, *objects, *WRAP_FLAGS, "-o", str(self.directory / PROGRAM_NAME),
        ]
        steps = {
            "compile the harness": self.harness_argv((*HARNESS_FLAGS, objects[0]), self.written("harness_replay.i", harness.text)),
            "compile the runtime": [clang, *RUNTIME_FLAGS, objects[1], sandbox_visible_path(runtime)],
            "build": program,
        }
        for what, argv in steps.items():
            built = self.clang(what, argv)
            if isinstance(built, str):
                return built
        return harness.sites

    def places_of_check(self, text: str) -> tuple[Location, ...]:
        found = (location_from_cbmc(check.get("sourceLocation")) for check in self.harness.checks if check.get("description") == text)
        return tuple({place.short(): place for place in found if place is not None}.values())

    def finding(self, stderr: str) -> _Finding:
        failed = FAILED_CHECK_RE.match(stderr)
        if failed is not None:
            text = failed["text"]
            places = (Location(file=failed["file"], line=int(failed["line"])),) if failed["line"] else self.places_of_check(text)
            return _Finding(f"fails the check `{text}`", places)
        spec = self.ctx.spec
        project_files = {*spec.protected_paths(), *spec.sources.editable}
        reports = parse_sanitizer_findings(stderr, project_files=project_files, base_dir=str(snapshot_cwd(self.ctx)))
        if not reports:
            return _Finding("stops with a sanitizer report that Lean C cannot read")
        report = reports[0].diagnostic
        conclusion = UNREPORTED_UNDEFINED_BEHAVIOUR if report.tool == UNDEFINED_BEHAVIOUR_TOOL else DISAGREE
        return _Finding(f"stops with `{report.message}`", (report.location,) if report.location else (), conclusion)

    def contradiction(self, inputs: str, stderr: str) -> Diagnostic:
        finding = self.finding(stderr)
        text = CONTRADICTION_TEXT.format(conclusion=finding.conclusion, inputs=inputs, finding=finding.located_text())
        location = finding.places[0] if len(finding.places) == 1 else None
        return Diagnostic(tool=TOOL, rule_id=RULE_ID, severity="error", message=text, location=location)

    def values_of_the_path(self, trace: Sequence[dict], inputs: ReplayInputs) -> str:
        values = extract_inputs(trace, self.harness.source, self.ctx.spec.target.function)
        shown = ", ".join(f"{item.name}={item.value}" for item in values[:MAX_LISTED_INPUTS]) or "it reads no input"
        return CHOSEN_BY_CBMC.format(values=shown + ("" if inputs.exact else OTHER_VALUES.format(why=NOT_TAKEN_OVER)))

    def request(self, paths: Sequence[ReplayInputs]) -> bytes:
        ctx, sources = self.ctx, self.ctx.spec.sources
        texts = [
            (ctx.snapshot_dir / source).read_text(encoding="utf-8", errors="replace")
            for source in (self.harness.source, *sources.editable, *sources.headers)
        ]
        limits = ReplayLimits(ctx.spec.tests.memory_mb, ctx.timeout(RUN_LIMIT_S), self.seconds_left())
        return replay_request(
            paths, copies=CHANGED_COPIES, constants=constants_spelled_in(texts), harness_text=texts[0], limits=limits
        )

    def run(self, request: bytes) -> ProcResult:
        ctx = self.ctx
        symbolizer = find_llvm_symbolizer(str(ctx.tools.clang), ctx.tools.clang_version, sandbox_active=ctx.sandbox.active)
        proc = ctx.run(
            [str(self.directory / PROGRAM_NAME)],
            limits=Limits(timeout_s=max(self.seconds_left(), 0) + TIME_TO_REPORT_S),
            cwd=self.directory,
            env_extra=sanitizer_env(PLAN, LIMITED_BY_THE_RUNTIME, symbolizer),
            stdin_data=request,
            mounts=SandboxMounts(ro=[str(self.directory)], rw=[]),
        )
        self.invocations.append(proc.to_invocation(RULE_ID, ctx.run_dir, ctx.log_name(self.stage, "native replay")))
        return proc

    def replay(self, sites: InputSites) -> dict | Diagnostic:
        chosen: dict[ReplayInputs, Sequence[dict]] = {}
        for trace in self.harness.traces:
            chosen.setdefault(replay_inputs(trace, sites), trace)
        paths = paths_that_fit(list(chosen))
        proc = self.run(self.request(paths)) if self.seconds_left() > 0 else None
        endings = run_endings(proc.stdout) if proc is not None else RunEndings()
        codes = endings.codes
        if proc is not None and proc.exit_code == CONTRADICTION:
            if 0 < len(codes) <= len(paths):
                inputs = paths[len(codes) - 1]
                return self.contradiction(self.values_of_the_path(chosen[inputs], inputs), proc.stderr)
            return self.contradiction(CHANGED_COPY.format(values=listed_values(endings.taken, sites, paths)), proc.stderr)
        if proc is None or proc.exit_code != FINISHED or len(codes) < len(paths):
            codes = (NOT_STARTED_CODE if proc is None else NO_RESULT_CODE,) * len(paths)
        chosen_by_cbmc = [_why_not_completed(code, inputs.exact) for code, inputs in zip(codes, paths, strict=False)]
        chosen_by_cbmc += [NOT_STARTED] * (len(chosen) - len(paths))
        copies = [_why_not_completed(code) for code in codes[len(paths) :]]
        return {**_counts(chosen_by_cbmc), "changed_copies": _counts(copies)}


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


def replay_harness(
    ctx: BackendContext, stage: str, harness: CheckedHarness, invocations: list[ToolInvocation]
) -> dict | Diagnostic:
    reason = reason_not_to_replay(ctx) or (None if harness.traces else NO_INPUT)
    if reason is not None:
        return {NOT_RUN: reason}
    directory = Path(os.path.realpath(ctx.build_dir)) / stage / REPLAY_DIR
    directory.mkdir(parents=True, exist_ok=True)
    replay = _Replay(ctx, stage, harness, invocations, directory, time.monotonic() + ctx.timeout(BUDGET_S))
    sites = replay.build()
    return {NOT_RUN: sites} if isinstance(sites, str) else replay.replay(sites)


def _paths_through_the_harness(gate: CbmcGate) -> list[list[dict]]:
    covering = [test.get("trace") for test in gate.runs["paths"].output.tests] if "paths" in gate.runs else []
    probes = gate.runs["vacuity"].output.results or [] if "vacuity" in gate.runs else []
    traces = (*covering, *(result.get("trace") for result in probes if is_reach_probe(result)))
    return [steps_of(trace) for trace in traces if trace]


def native_disagreement(gate: CbmcGate) -> Diagnostic | None:
    harness = CheckedHarness(
        source=gate.ctx.spec.verification.harness,
        view=gate.inputs.clang_views[-1],
        checks=gate.runs["verify"].output.results or [],
        traces=_paths_through_the_harness(gate),
    )
    replayed = replay_harness(gate.ctx, STAGE, harness, gate.invocations)
    if isinstance(replayed, Diagnostic):
        return replayed
    gate.details[DETAIL_KEY] = replayed
    return None
