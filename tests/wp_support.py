from __future__ import annotations

import json
import re
from dataclasses import dataclass
from itertools import chain, repeat
from pathlib import Path

import pytest

from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.backends.wp import gate as wp_gate
from leanc.backends.wp.argv import (
    ELEVEN_DAYS_S,
    GCC_ENUM_TYPES,
    KEEP_TEMP_FILES_FLAG,
    PROPERTY_REPORT_FLAG,
    build_property_report_argv,
)
from leanc.backends.wp.build_target import DUMP_MACHINE_FLAG, BuildTarget
from leanc.backends.wp.framac_run import FramaCRun
from leanc.backends.wp.library_reads import RESERVED_NAME_FLAGS
from leanc.backends.wp.verdict import Verdict, first_stop
from leanc.backends.wp.model_gaps import SYNTAX_OF_PREPROCESSED_INPUT
from leanc.foundation.runner import ProcResult
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.framac import FramaC

X86_64_TARGET = BuildTarget("x86_64-pc-linux-gnu", "x86_64")

ADD_H = """\
#ifndef ADD_H
#define ADD_H
{contract}
int add(int a, int b);
#endif
"""

GOOD_CONTRACT = """\
/*@ requires -1000 <= a <= 1000 && -1000 <= b <= 1000;
    assigns \\nothing;
    ensures \\result == a + b; */"""

ADD_C = '#include "add.h"\n\nint add(int a, int b)\n{\n    return a + b;\n}\n'

def make_project(
    tmp_path: Path,
    *,
    header: str,
    src: str,
    function: str = "add",
    header_name: str = "add.h",
    wp: dict | None = None,
    name: str = "proj",
) -> BackendContext:
    root = tmp_path / name
    (root / "include").mkdir(parents=True, exist_ok=True)
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "include" / header_name).write_text(header)
    (root / "src" / "impl.c").write_text(src)
    data = {
        "spec_id": "wp-unit",
        "version": 1,
        "title": "wp unit test",
        "requirement": "test",
        "target": {"function": function, "signature": f"int {function}(...)", "returns": {"type": "int"}},
        "sources": {"editable": ["src/impl.c"], "headers": [f"include/{header_name}"], "include_dirs": ["include"]},
        "wp": {"provers": ["alt-ergo"], "prover_timeout_s": 2, "timeout_s": 120, **(wp or {})},
        "gates": ["compile", "wp"],
    }
    spec = Spec.model_validate(data)
    return make_context(spec, root, root / ".leanc" / "runs" / "r1")


class UnprovedRun(FramaCRun):
    def _run(self) -> None:
        gate = self.gate
        argv = [*build_property_report_argv(gate.ctx, gate.fc), KEEP_TEMP_FILES_FLAG]
        self.proc = gate.invoke(self.name, "frama-c", argv, gate.limits, {"TMPDIR": str(self.text_dir)})


def compare_without_proving(ctx: BackendContext, enum_types: str = GCC_ENUM_TYPES) -> Verdict | None:
    gate = wp_gate._WpRun(ctx)
    gate.enum_types = enum_types
    return _comparison_without_a_proof(gate)


def compare_with_the_enums_of_the_code(ctx: BackendContext) -> tuple[wp_gate._WpRun, Verdict | None]:
    gate = wp_gate._WpRun(ctx)
    read = (gate._locate_framac, gate._read_inputs, gate._prepare_run, gate._read_syntax_trees, gate._preprocess_with_clang)
    return gate, first_stop(*read, gate._read_clang_code, lambda: _comparison_without_a_proof(gate))


def _comparison_without_a_proof(gate: wp_gate._WpRun) -> Verdict | None:
    run = UnprovedRun(gate)
    return first_stop(
        gate._locate_framac,
        gate._prepare_run,
        gate._classify_compile_flags,
        gate._preprocess_with_clang,
        run.execute,
        lambda: gate._read_clang_texts(run),
        lambda: gate._compare_with_clang(run),
    )


KEPT_UNIT_NAME = "impl.c0001.i"
KEPT_PASS_SUFFIX = "0002.pp"
KEPT_MACHDEP_DIR = "__fc_machdep0003.dir"
HEADER_INCLUDE_FILE = "-header-include-file"
ENTERED_NAME_RE = re.compile(r'^# \d+ "([^"]*)" 1', re.MULTILINE)


UNIT_TEXT = '# 0 "{unit}"\n'
NO_REPORT = None
NOTHING_ASSUMED = {"stdout": "[report] Computing properties status...\n--- No status to report\n"}
EMPTY_SYNTAX_TREE = {"stdout": json.dumps({"kind": "TranslationUnitDecl", "inner": []})}
NO_MESSAGES = {}
DETECTED_PROVERS = '[partial_prover]\nname = "Alt-Ergo"\npath = "/fake/bin/alt-ergo"\nversion = "2.6.5"\n'


def _finished(argv, kw, *, stdout="", stderr="", **outcome) -> ProcResult:
    outcome = {"exit_code": 0, "timed_out": False, "output_truncated": False, **outcome}
    return ProcResult(argv=list(argv), cwd=str(kw.get("cwd")), signal=None, duration_s=0.1, stdout=stdout, stderr=stderr,
                      **outcome)


@dataclass(frozen=True)
class FakeRun:
    goals: object
    console: str
    exit_code: int = 0
    timed_out: bool = False
    truncated: bool = False
    kept: bool = True
    unit_text: str = UNIT_TEXT
    pass_text: str = UNIT_TEXT

    def answer(self, argv, kw) -> ProcResult:
        if self.kept:
            unit = Path(kw["env_extra"]["TMPDIR"], KEPT_UNIT_NAME)
            unit.with_name(KEPT_MACHDEP_DIR).mkdir(exist_ok=True)
            unit.write_text(self.unit_text.format(unit=argv[-1]))
            unit.with_name(KEPT_UNIT_NAME + KEPT_PASS_SUFFIX).write_text(self.pass_text.format(unit=argv[-1]))
        if self.goals is not NO_REPORT:
            Path(argv[argv.index("-wp-report-json") + 1]).write_text(json.dumps(self.goals))
        return _finished(argv, kw, stdout=self.console, exit_code=self.exit_code, timed_out=self.timed_out,
                         output_truncated=self.truncated)


class FakeFramaC:
    def __init__(self, proof: FakeRun, cpu_limited_runs: list[FakeRun], clang_text: str | None, property_report: dict,
                 syntax_tree: dict, initializers: dict, corrections: dict):
        self.proof, self.clang_text, self.property_report = proof, clang_text, property_report
        self.syntax_tree, self.initializers = {**EMPTY_SYNTAX_TREE, **syntax_tree}, initializers
        self.corrections = corrections
        self.cpu_limited_runs = chain(cpu_limited_runs, repeat(cpu_limited_runs[-1]))

    def __call__(self, argv, kw) -> ProcResult:
        if argv[-1] == DUMP_MACHINE_FLAG:
            return _finished(argv, kw, stdout=X86_64_TARGET.triple + "\n")
        if "ocamlopt" in argv:
            return _finished(argv, kw, **self.corrections)
        if argv[1:] == ["config", "detect"]:
            Path(kw["env_extra"]["WHY3CONFIG"]).write_text(DETECTED_PROVERS)
            return _finished(argv, kw)
        if AST_DUMP_FLAGS[-1] in argv:
            return _finished(argv, kw, **self.syntax_tree)
        if argv[-1] == SYNTAX_OF_PREPROCESSED_INPUT[-1]:
            return _finished(argv, kw, **self.initializers)
        if "-E" in argv:
            text = self.clang_text or f'# 1 "{argv[-1]}"\n'
            if HEADER_INCLUDE_FILE in argv:
                entered = [name for name in ENTERED_NAME_RE.findall(text) if not name.startswith("<")]
                Path(argv[argv.index(HEADER_INCLUDE_FILE) + 2]).write_text("".join(f"{name}\n" for name in entered))
            return _finished(argv, kw, stdout=text)
        if RESERVED_NAME_FLAGS[2] in argv:
            return _finished(argv, kw)
        if PROPERTY_REPORT_FLAG in argv:
            return _finished(argv, kw, **self.property_report)
        return (next(self.cpu_limited_runs) if str(ELEVEN_DAYS_S) in argv else self.proof).answer(argv, kw)


def fake_goal(name, *, passed=True, verdict="valid", smoke=False, **kw):
    return {"goal": f"typed_add_{name}", "property": f"add_{name}", "file": "src/impl.c", "line": 3,
            "function": "add", "smoke": smoke, "passed": passed, "verdict": verdict, "provers": [], **kw}


SMOKE_GOAL = "wp_smoke_default_requires"
DEAD_CODE_GOAL = "wp_smoke_dead_code_s3"
PROOF_GOALS = [fake_goal("ensures"), fake_goal("assigns"), fake_goal("assert_rte_signed_overflow")]


def fake_run(smoke_verdicts: dict[str, str], *, proof_goals=PROOF_GOALS, **outcome) -> FakeRun:
    tests = [fake_goal(name, smoke=True, verdict=verdict, passed=verdict != "valid")
             for name, verdict in smoke_verdicts.items()]
    passed = sum(goal["passed"] for goal in (*proof_goals, *tests))
    total = len(proof_goals) + len(tests)
    console = (
        f"[wp] {total} goals scheduled\n[wp] Proved goals:    {passed + 2} / {total + 2}\n  Terminating:     1\n"
        "  Unreachable:     1\n  Qed:             3\n"
        f"  Smoke Tests:     {sum(test['passed'] for test in tests)} / {len(tests)}\n"
    )
    return FakeRun([*proof_goals, *tests], console, **outcome)


PASSING = fake_run({SMOKE_GOAL: "timeout"}).goals
PASS_CONSOLE = fake_run({SMOKE_GOAL: "timeout"}).console


@pytest.fixture
def fake_framac(tmp_path, monkeypatch):
    fc = FramaC(frama_c="/fake/bin/frama-c", real="/fake/bin/frama-c", bin_dir="/fake/bin", prefix="/fake",
                why3="/fake/bin/why3")
    monkeypatch.setattr(wp_gate, "find_framac", lambda: fc)
    monkeypatch.setattr(wp_gate, "tool_version", lambda path, flag="--version": "33.0 (Arsenic)")

    def install(goals, console, *, cpu_limited_runs=None, clang_text=None, provers=("alt-ergo",),
                property_report=NOTHING_ASSUMED, syntax_tree=EMPTY_SYNTAX_TREE, initializers=NO_MESSAGES, corrections=NO_MESSAGES, **outcome):
        fake = FakeFramaC(FakeRun(goals, console, **outcome), cpu_limited_runs or [fake_run({SMOKE_GOAL: "unknown"})],
                          clang_text, property_report, syntax_tree, initializers, corrections)
        monkeypatch.setattr(BackendContext, "run", lambda self, argv, **kwargs: fake(argv, kwargs))
        return make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=ADD_C,
                            wp={"provers": list(provers)})

    return install
