from __future__ import annotations

import re
import secrets
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from leanc.backends.termination import untrusted_program_terminating_signal
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.native_builds import (
    CHECKED, EXPIRED, SANITIZED, Disagreement, build_with_e_acsl, build_with_sanitizers, clauses_written, is_certain, proved_but_false, requires_clauses,
    run_program, runtime_text, sanitizer_report,
)
from leanc.backends.wp.verdict import excerpt
from leanc.foundation.runner import Limits, ProcResult
from leanc.specs.model import TestCase

MISREAD_CLAUSES = "e_acsl_clauses.h"
WITNESS_BUDGET_S = 60.0
NONCE_BYTES = 8
TRUE, FALSE, UNDEFINED, UNSURE, BROKEN = "true", "false", "undefined", "unsure", "broken"
REPORT_EVALUATED_CLAUSES = f"""\
#include <stdio.h>

#define MAX_REPORTED 1024

static int already_reported(const char *clause, const char *verdict)
{{
    static const char *clauses[MAX_REPORTED], *verdicts[MAX_REPORTED];
    static int count;
    for (int i = 0; i < count; i++)
        if (clauses[i] == clause && verdicts[i] == verdict) return 1;
    if (count < MAX_REPORTED) {{
        clauses[count] = clause;
        verdicts[count++] = verdict;
    }}
    return 0;
}}

void __e_acsl_assert(int predicate, __e_acsl_assert_data_t *data)
{{
    static const char is_true[] = "{TRUE}", is_false[] = "{FALSE}", is_undefined[] = "{UNDEFINED}", is_unsure[] = "{UNSURE}";
    static const char is_broken[] = "{BROKEN}";
    int is_guard = strcmp(data->kind, "RTE") == 0, is_precondition = strcmp(data->kind, "Precondition") == 0;
    int is_sound = __e_acsl_sound_verdict && !is_misread_by_e_acsl(data->pred_txt);
    if (!is_precondition && (predicate || (!is_guard && !is_sound))) return;
    const char *verdict = !is_sound ? is_unsure : is_guard ? is_undefined : predicate ? is_true : is_precondition ? is_false : is_broken;
    if (already_reported(data->pred_txt, verdict)) return;
    fprintf(stderr, "\\n%s %s %s:%d ", MARKER, verdict, data->file, data->line);
    for (const char *c = data->pred_txt; *c; c++) fputc(*c == '\\n' ? ' ' : *c, stderr);
    fputc('\\n', stderr);
}}
"""

_BEHAVIOR_CHECK_RE = re.compile(r":\d+ (?:all|complete|disjoint) behaviors ")


@dataclass(frozen=True)
class CaseWitness:
    case: str
    clauses: tuple[str, ...]
    problem: str | None
    disagreement: Disagreement | None = None


def _evaluated(proc: ProcResult, marker: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {TRUE: [], FALSE: [], UNDEFINED: [], UNSURE: [], BROKEN: []}
    for verdict, clause in re.findall(rf"^{marker} ({'|'.join(found)}) (.*)$", proc.stderr, re.MULTILINE):
        if verdict != TRUE or not _BEHAVIOR_CHECK_RE.search(clause):
            found[verdict].append(clause)
    return found


def _case_problem(proc: ProcResult, case: TestCase, clauses: dict[str, list[str]], target: str) -> str | None:
    if clauses[UNDEFINED]:
        return f"E-ACSL found an undefined operation while it evaluated the contract ({excerpt(clauses[UNDEFINED], 1)})"
    if clauses[FALSE]:
        return f"a precondition is false ({excerpt(clauses[FALSE], 1)})"
    if clauses[UNSURE]:
        return (
            f"E-ACSL marks its own result as unsure ({excerpt(clauses[UNSURE], 1)}), as it does after a call of a library "
            "function it does not model, such as strtol or fgets, or it is known to read this clause wrongly"
        )
    if proc.error or proc.timed_out or proc.output_truncated:
        return proc.error or ("timed out" if proc.timed_out else "printed too much")
    if proc.exit_code != case.expect_exit:
        signal = untrusted_program_terminating_signal(proc)
        ending = f"signal {signal}" if signal is not None else f"exit code {proc.exit_code}"
        return f"it ended with {ending}, not with the expected exit code {case.expect_exit}"
    return None if clauses[TRUE] else f"no requires clause of {target}() was evaluated"


class _WitnessProgram:
    def __init__(self, gate: WpGate):
        self.gate = gate
        self.work = gate.work / "precondition-witness"
        self.marker = f"LEANC-PRECONDITION-{secrets.token_hex(NONCE_BYTES)}"
        self.deadline = time.monotonic() + gate.ctx.timeout(WITNESS_BUDGET_S)

    def remaining(self) -> float:
        return self.deadline - time.monotonic()

    @property
    def build_limits(self) -> Limits:
        return Limits(timeout_s=self.remaining(), memory_mb=self.gate.limits.memory_mb)

    def build(self) -> str | None:
        self.work.mkdir(parents=True, exist_ok=True)
        report = self.work / "report_clauses.c"
        report.write_text(f'{runtime_text(MISREAD_CLAUSES)}\n#define MARKER "{self.marker}"\n{REPORT_EVALUATED_CLAUSES}', encoding="utf-8")
        return build_with_e_acsl(self.gate, self.work, self.build_limits, [self.gate.spec.tests.driver], [report], self.gate.target)

    def run(self, index: int, case: TestCase, program: str) -> ProcResult:
        tests = self.gate.spec.tests
        timeout_s = min(self.remaining(), self.gate.ctx.timeout(case.timeout_s or tests.timeout_s))
        step = f"precondition-witness-{index}" if program == CHECKED else f"precondition-witness-{SANITIZED}-{index}"
        return run_program(self.gate, self.work / program, step, case.args, timeout_s, tests.max_output_bytes, case.stdin)

    def crash(self, index: int, case: TestCase, proc: ProcResult) -> Disagreement | None:
        if untrusted_program_terminating_signal(proc) is None or self.remaining() <= 0:
            return None
        if not (self.work / SANITIZED).exists() and build_with_sanitizers(self.gate, self.work, self.build_limits, [self.gate.spec.tests.driver]) is not None:
            return None
        return sanitizer_report(self.gate, self.run(index, case, SANITIZED), self.gate.target) if self.remaining() > 0 else None

    def disagreement(self, index: int, case: TestCase, proc: ProcResult, broken: list[str]) -> Disagreement | None:
        for found in (*map(proved_but_false, broken), self.crash(index, case, proc)):
            if found is not None and is_certain(self.gate, self.work, found):
                return found
        return None

    def run_case(self, index: int, case: TestCase, requires_are_evaluated: bool) -> CaseWitness:
        if self.remaining() <= 0:
            return CaseWitness(case.name, (), EXPIRED)
        proc = self.run(index, case, CHECKED)
        clauses = _evaluated(proc, self.marker)
        problem = _case_problem(proc, case, clauses, self.gate.target)
        disagreement = None
        if requires_are_evaluated and clauses[TRUE] and not (clauses[FALSE] or clauses[UNDEFINED] or clauses[UNSURE]):
            disagreement = self.disagreement(index, case, proc, clauses[BROKEN])
        return CaseWitness(case.name, tuple(clauses[TRUE]), problem, disagreement)


def _facts(requires: int, problem: str | None, cases: list[CaseWitness]) -> dict[str, Any]:
    return {"requires_clauses": requires, "problem": problem, "cases": [asdict(case) for case in cases]}


def witness_precondition(gate: WpGate, seen_by_frama_c: dict[str, str]) -> dict[str, Any]:
    requires = clauses_written(gate, seen_by_frama_c, "requires")
    tests = gate.spec.tests
    if requires == 0:
        return _facts(0, None, [])
    if tests.driver is None or not tests.cases:
        return _facts(requires, "the spec has no test cases", [])
    allowed, reason = gate.ctx.may_execute_untrusted()
    program = _WitnessProgram(gate)
    problem = program.build() if allowed else reason
    if problem is not None:
        return _facts(requires, problem, [])
    checked, requires = requires_clauses(gate, program.work, seen_by_frama_c)
    cases = [program.run_case(index, case, checked >= requires) for index, case in enumerate(tests.cases)]
    evaluated = {clause for case in cases if case.problem is None for clause in case.clauses}
    if not evaluated:
        problem = excerpt([f"test case {case.case}: {case.problem}" for case in cases])
    elif len(evaluated) != requires:
        problem = f"E-ACSL evaluated {len(evaluated)} of {requires} requires clauses in the test cases"
    return _facts(requires, problem, cases)
