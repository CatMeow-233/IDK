from __future__ import annotations

import math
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
from leanc.backends.cbmc.program_inputs import BUILD_SUBDIR
from leanc.backends.cbmc.replay_harness import declared_for_replay, read_harness
from leanc.backends.cbmc.replay_inputs import InputSites, ReplayInputs, replay_inputs
from leanc.backends.cbmc.text_agreement import CLANG_TOOL, preprocessed_input_argv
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
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.runner import MIB, Limits, ProcResult
from leanc.foundation.sandbox import SandboxMounts
from leanc.rules.clang_tree import RefusedCode
from leanc.toolchain.context import BackendContext, leanc_runtime_dir

__all__ = ["CONTRADICTION", "DETAIL_KEY", "FINISHED", "STOPPED_BECAUSE", "native_disagreement", "reason_not_to_replay"]

DETAIL_KEY = "native_replay"
RULE_ID = "native-replay"
SANITIZER_GATE = "sanitizer"
REPLAY_DIR = "replay"
RUNTIME_SOURCE = "harness_replay.c"
PROGRAM_NAME = "replay"
BUDGET_S = 10.0
RUN_LIMIT_S = 2.0
SMALLEST_LIMIT_S = 0.1
MAX_INPUTS = 32
MAX_TREE_BYTES = 64 * MIB
MAX_LISTED_INPUTS = 6
PLAN = sanitizer_plan(("address", "undefined"))
SAME_UNINITIALISED_BYTES = "-ftrivial-auto-var-init=pattern"
QUIET_FLAGS = (*DIAGNOSTIC_FLAGS, "-w", "-Wno-error", "-Qunused-arguments")
TREE_FLAGS = (*QUIET_FLAGS, "-fsyntax-only", "-Xclang", "-ast-dump=json")
HARNESS_FLAGS = (
    *QUIET_FLAGS, "-gline-tables-only", "-O0", *BUILD_FIDELITY_FLAGS, *PLAN.compile_flags, SAME_UNINITIALISED_BYTES, "-c", "-o",
)
RUNTIME_FLAGS = ("-std=c17", "-O1", "-c", "-o")
WRAP_FLAGS = tuple(f"-Wl,--wrap={name}" for name in ("main", "malloc", "calloc", "realloc"))
FAILED_CHECK_RE = re.compile(r"LEANC-REPLAY-FAILED (?P<file>[^:]*):(?P<line>[0-9]*):(?P<text>.*)")

FINISHED, CONTRADICTION = 60, 61
STOPPED_BECAUSE = {
    62: "an assumption of the harness does not hold",
    63: "the harness asks for more inputs than CBMC's path holds",
    64: "the harness asks for fewer inputs than CBMC's path holds",
    65: "the harness asks for another input than the one CBMC's path holds next",
    66: "an allocation failed",
}
NO_RESULT = "no result (time limit, memory limit, a signal or an exit before the end of main)"
NOT_STARTED = f"not started (time limit of the whole step, or more than {MAX_INPUTS} inputs)"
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
CONTRADICTION_TEXT = "{conclusion} with an input that CBMC chose for a path through the harness ({inputs}) the compiled program {finding}"
OTHER_VALUES = "; the run did not get every value as listed: {why}"


@dataclass(frozen=True)
class _Finding:
    text: str
    places: tuple[Location, ...] = ()
    conclusion: str = DISAGREE

    def located_text(self) -> str:
        return self.text + (f" at {' or '.join(place.short() for place in self.places)}" if self.places else "")


@dataclass
class _Replay:
    gate: CbmcGate
    directory: Path
    deadline: float

    def seconds_left(self) -> float:
        return self.deadline - time.monotonic()

    def clang(self, what: str, argv: list[str], *, logged: bool = True) -> ProcResult | str:
        ctx = self.gate.ctx
        limits = Limits(timeout_s=max(self.seconds_left(), SMALLEST_LIMIT_S), max_output_bytes=MAX_TREE_BYTES)
        argv = [argument for argument in argv if not argument.startswith(SAVE_TEMPS_PREFIXES)]
        mounts = ctx.mounts(extra_ro=[sandbox_visible_path(leanc_runtime_dir())])
        proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx), mounts=mounts)
        log_name = ctx.log_name(STAGE, f"native replay {what}") if logged else None
        self.gate.invocations.append(proc.to_invocation(CLANG_TOOL, ctx.run_dir, log_name))
        problem = auxiliary_run_problem(f"clang ({what})", proc, limits)
        return proc if problem is None else problem.summary

    def harness_argv(self, flags: Sequence[str], source: Path) -> list[str]:
        view = self.gate.inputs.clang_views[-1]
        return preprocessed_input_argv(view.unit.view_argv, tuple(flags), sandbox_visible_path(source))

    def written(self, name: str, text: str) -> Path:
        path = self.directory / name
        path.write_text(text, encoding="utf-8")
        return path

    def build(self) -> InputSites | str:
        ctx = self.gate.ctx
        text = declared_for_replay(self.gate.inputs.clang_views[-1].own_text)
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

    def environment(self) -> dict[str, str]:
        ctx = self.gate.ctx
        symbolizer = find_llvm_symbolizer(str(ctx.tools.clang), ctx.tools.clang_version, sandbox_active=ctx.sandbox.active)
        return sanitizer_env(PLAN, ctx.spec.tests.memory_mb, symbolizer)

    def places_of_check(self, text: str) -> tuple[Location, ...]:
        checks = self.gate.runs["verify"].output.results or []
        found = (location_from_cbmc(check.get("sourceLocation")) for check in checks if check.get("description") == text)
        return tuple({place.short(): place for place in found if place is not None}.values())

    def finding(self, stderr: str) -> _Finding:
        failed = FAILED_CHECK_RE.match(stderr)
        if failed is not None:
            text = failed["text"]
            places = (Location(file=failed["file"], line=int(failed["line"])),) if failed["line"] else self.places_of_check(text)
            return _Finding(f"fails the check `{text}`", places)
        ctx = self.gate.ctx
        project_files = {*ctx.spec.protected_paths(), *ctx.spec.sources.editable}
        reports = parse_sanitizer_findings(stderr, project_files=project_files, base_dir=str(snapshot_cwd(ctx)))
        if not reports:
            return _Finding("stops with a sanitizer report that Lean C cannot read")
        report = reports[0].diagnostic
        conclusion = UNREPORTED_UNDEFINED_BEHAVIOUR if report.tool == UNDEFINED_BEHAVIOUR_TOOL else DISAGREE
        return _Finding(f"stops with `{report.message}`", (report.location,) if report.location else (), conclusion)

    def contradiction(self, trace: list[dict], inputs: ReplayInputs, proc: ProcResult) -> Diagnostic:
        ctx = self.gate.ctx
        finding = self.finding(proc.stderr)
        values = extract_inputs(trace, ctx.spec.verification.harness, ctx.spec.target.function)
        shown = ", ".join(f"{item.name}={item.value}" for item in values[:MAX_LISTED_INPUTS]) or "it reads no input"
        shown += "" if inputs.exact else OTHER_VALUES.format(why=NOT_TAKEN_OVER)
        text = CONTRADICTION_TEXT.format(conclusion=finding.conclusion, inputs=shown, finding=finding.located_text())
        location = finding.places[0] if len(finding.places) == 1 else None
        return Diagnostic(tool=TOOL, rule_id=RULE_ID, severity="error", message=text, location=location)

    def run(self, inputs: ReplayInputs, environment: dict[str, str]) -> ProcResult:
        ctx = self.gate.ctx
        limit_s = max(min(ctx.timeout(RUN_LIMIT_S), self.seconds_left()), SMALLEST_LIMIT_S)
        proc = ctx.run(
            [str(self.directory / PROGRAM_NAME)],
            limits=Limits(timeout_s=limit_s, cpu_s=math.ceil(limit_s)),
            cwd=self.directory,
            env_extra=environment,
            stdin_data=inputs.data,
            mounts=SandboxMounts(ro=[str(self.directory)], rw=[]),
        )
        self.gate.invocations.append(proc.to_invocation(RULE_ID, ctx.run_dir, ctx.log_name(STAGE, "native replay run")))
        return proc

    def replay(self, traces: list[list[dict]], sites: InputSites) -> Diagnostic | None:
        environment = self.environment()
        paths: dict[ReplayInputs, list[dict]] = {}
        for trace in traces:
            paths.setdefault(replay_inputs(trace, sites), trace)
        stopped: Counter[str] = Counter()
        for number, (inputs, trace) in enumerate(paths.items()):
            if number >= MAX_INPUTS or self.seconds_left() <= 0:
                stopped[NOT_STARTED] += 1
                continue
            proc = self.run(inputs, environment)
            if proc.exit_code == CONTRADICTION:
                return self.contradiction(trace, inputs, proc)
            if proc.exit_code != FINISHED:
                stopped[STOPPED_BECAUSE.get(proc.exit_code, NO_RESULT)] += 1
            elif not inputs.exact:
                stopped[NOT_TAKEN_OVER] += 1
        self.gate.details[DETAIL_KEY] = {"inputs": len(paths), "not_completed": dict(stopped)}
        return None


def _paths_through_the_harness(gate: CbmcGate) -> list[list[dict]]:
    covering = [test.get("trace") for test in gate.runs["paths"].output.tests] if "paths" in gate.runs else []
    probes = gate.runs["vacuity"].output.results or [] if "vacuity" in gate.runs else []
    traces = (*covering, *(result.get("trace") for result in probes if is_reach_probe(result)))
    return [steps_of(trace) for trace in traces if trace]


def reason_not_to_replay(ctx: BackendContext) -> str | None:
    if not sys.platform.startswith("linux"):
        return NOT_ON_THIS_SYSTEM
    if SANITIZER_GATE not in ctx.spec.gates:
        return NO_SANITIZER_GATE
    allowed, why = ctx.may_execute_untrusted()
    return None if allowed else why


def native_disagreement(gate: CbmcGate) -> Diagnostic | None:
    traces = _paths_through_the_harness(gate)
    reason = reason_not_to_replay(gate.ctx) or (None if traces else NO_INPUT)
    if reason is None:
        directory = Path(os.path.realpath(gate.ctx.build_dir)) / BUILD_SUBDIR / REPLAY_DIR
        directory.mkdir(parents=True, exist_ok=True)
        replay = _Replay(gate, directory, time.monotonic() + gate.ctx.timeout(BUDGET_S))
        sites = replay.build()
        if not isinstance(sites, str):
            return replay.replay(traces, sites)
        reason = sites
    gate.details[DETAIL_KEY] = {"not_run": reason}
    return None
