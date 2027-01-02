from __future__ import annotations

import re
import secrets
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from leanc.backends.sanitizer.plan import EXIT_ASAN, EXIT_UBSAN
from leanc.backends.wp.contract_inputs import input_sources
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.model_gaps import ModelGap
from leanc.backends.wp.native_builds import (
    CHECKED, SANITIZED, Disagreement, build_with_e_acsl, build_with_sanitizers, clauses_written, is_certain, proved_but_false, requires_clauses,
    run_program, runtime_text, sanitizer_report,
)
from leanc.backends.wp.precondition_witness import witness_precondition
from leanc.foundation.runner import Limits, ProcResult
from leanc.rules.clang_nodes import Unit

RUNTIME_SOURCE, MISREAD_CLAUSES = "contract_inputs.c", "e_acsl_clauses.h"
EVERY_FUNCTION = ""
MARKS_THE_CALL = "-finstrument-functions"
REPLAY_BUDGET_S = 120.0
DEFINES = """\
#define _GNU_SOURCE
#define LEANC_MARKER "{marker}"
#define LEANC_TARGET {target}
#define LEANC_IS_A_REPORT(code) ((code) == {asan} || (code) == {ubsan})
"""
NO_INPUTS = "Lean C makes no inputs for the parameters of {}()"
CLAUSES_LEFT_OUT = "E-ACSL evaluates {} of the {} requires clauses, so no generated input is known to satisfy the contract"
NONE_ALLOWED = "no generated input is known to satisfy every requires clause ({} do not, {} are undecided)"
DISAGREE = (
    "the proof and the compiled program disagree: {0}, which satisfies every requires clause of {1}(), {2}; write the code or the "
    "clause in another way, or correct the one that is wrong"
)
DOUBTFUL = "a call {}, which does not count: the contract holds a term that E-ACSL does not always evaluate correctly"
NO_RESULT = "the generated calls gave no result"


@dataclass(frozen=True)
class Replay:
    problem: str | None = None
    calls: int = 0
    calls_with_sanitizers: int = 0
    ensures_evaluated: int = 0
    ensures: int = 0
    doubt: str | None = None
    input: str | None = None
    disagreement: Disagreement | None = None


class _ContractReplay:
    def __init__(self, gate: WpGate):
        self.gate = gate
        self.work = gate.work / "contract-replay"
        self.marker = f"LEANC-CONTRACT-{secrets.token_hex(8)}"
        self.deadline = time.monotonic() + gate.ctx.timeout(REPLAY_BUDGET_S)

    @property
    def limits(self) -> Limits:
        return Limits(timeout_s=max(self.deadline - time.monotonic(), 1.0), memory_mb=self.gate.limits.memory_mb)

    def write_sources(self, program: str, texts: dict[str, str]) -> list[Path]:
        directory = self.work / f"{program}-sources"
        directory.mkdir(parents=True)
        defines = DEFINES.format(marker=self.marker, target=self.gate.target, asan=EXIT_ASAN, ubsan=EXIT_UBSAN)
        texts = {**texts, MISREAD_CLAUSES: runtime_text(MISREAD_CLAUSES), RUNTIME_SOURCE: defines + runtime_text(RUNTIME_SOURCE)}
        for name, text in texts.items():
            (directory / name).write_text(text, encoding="utf-8")
        return [directory / name for name in texts if name.endswith(".c")]

    def run(self, program: str, *arguments: str) -> ProcResult:
        return run_program(self.gate, self.work / program, f"contract-replay-{program}", arguments, self.limits.timeout_s)

    def printed(self, proc: ProcResult, word: str) -> list[str]:
        return re.findall(rf"^{self.marker} {word} (.*)$", proc.stderr, re.MULTILINE)

    def is_certain(self, found: Disagreement) -> bool:
        return is_certain(self.gate, self.work, found)

    def checked_calls(self, seen_by_frama_c: dict[str, str]) -> tuple[Replay, str]:
        gate, work = self.gate, self.work
        texts = input_sources(gate, work / "project")
        if texts is None:
            return Replay(NO_INPUTS.format(gate.target)), ""
        call, *checks = self.write_sources(CHECKED, texts)
        for functions in (EVERY_FUNCTION, gate.target):
            problem = build_with_e_acsl(gate, work, self.limits, [str(call)], checks, functions, MARKS_THE_CALL)
            if problem is None:
                break
        if problem is not None:
            return Replay(problem), ""
        evaluated, requires = requires_clauses(gate, work, seen_by_frama_c)
        if evaluated < requires:
            return Replay(CLAUSES_LEFT_OUT.format(evaluated, requires)), ""
        proc = self.run(CHECKED)
        if not self.printed(proc, "calls"):
            return Replay(NO_RESULT), ""
        calls, not_allowed, undecided, ensures = map(int, self.printed(proc, "calls")[0].split())
        (allowed,) = self.printed(proc, "allowed")
        found = Replay(None if "+" in allowed else NONE_ALLOWED.format(not_allowed, undecided), calls, 0, ensures, clauses_written(gate, seen_by_frama_c, "ensures"))
        broken = dict(zip(map(proved_but_false, self.printed(proc, "broken")), self.printed(proc, "input")))
        for clause in filter(self.is_certain, broken):
            return replace(found, input=broken[clause], disagreement=clause), allowed
        return replace(found, doubt=next((DOUBTFUL.format(clause.what) for clause in broken), None)), allowed

    def replay(self, seen_by_frama_c: dict[str, str]) -> Replay:
        found, allowed = self.checked_calls(seen_by_frama_c)
        if found.problem is not None or found.disagreement is not None:
            return found
        sources = self.write_sources(SANITIZED, input_sources(self.gate, self.gate.snapshot) or {})
        problem = build_with_sanitizers(self.gate, self.work, self.limits, [str(source) for source in sources])
        if problem is not None:
            return replace(found, problem=problem)
        proc = self.run(SANITIZED, allowed)
        inputs = self.printed(proc, "input")
        report = sanitizer_report(self.gate, proc) if inputs else None
        if report is not None and not self.is_certain(report):
            return replace(found, problem=DOUBTFUL.format(report.what))
        if report is not None:
            return replace(found, input=inputs[0], disagreement=report)
        if not self.printed(proc, "calls"):
            return replace(found, problem=NO_RESULT)
        return replace(found, calls_with_sanitizers=int(self.printed(proc, "calls")[0].split()[0]))


def replay_contract(gate: WpGate, seen_by_frama_c: dict[str, str]) -> Replay:
    allowed, reason = gate.ctx.may_execute_untrusted()
    return _ContractReplay(gate).replay(seen_by_frama_c) if allowed else Replay(reason)


def _gap(gate: WpGate, how: str, found: Disagreement) -> ModelGap:
    defining = [rel for rel, declarations in gate.declarations.items() if gate.target in Unit(rel, declarations).functions]
    file = found.file if found.file in gate.declarations else next(iter(defining), None)
    return ModelGap(file, None, DISAGREE.format(how, gate.target, found.what), rule_id="contract-run-disagrees")


def disagreements_with_runs(gate: WpGate, seen_by_frama_c: dict[str, str]) -> list[ModelGap]:
    gate.details["precondition_witness"] = witness = witness_precondition(gate, seen_by_frama_c)
    cases = [(case["case"], case["disagreement"]) for case in witness["cases"] if case["disagreement"]]
    found = [_gap(gate, f"the test case {name}", Disagreement(**disagreement)) for name, disagreement in cases]
    replay = replay_contract(gate, seen_by_frama_c)
    gate.details["contract_replay"] = asdict(replay)
    return found + ([_gap(gate, f"the call with {replay.input}", replay.disagreement)] if replay.disagreement else [])
