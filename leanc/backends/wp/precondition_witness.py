from __future__ import annotations

import re
import secrets
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from leanc.backends.termination import untrusted_program_terminating_signal
from leanc.backends.wp.argv import preprocessor_define_args
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.verdict import excerpt
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.sandbox import SandboxMounts
from leanc.rules.acsl import TargetContract, find_annotations, target_contracts
from leanc.specs.model import TestCase

E_ACSL_COMPILER = "e-acsl-gcc"
E_ACSL_TEST = "e-acsl-test"
GENERATED_PREFIX = "__gen_e_acsl_"
WITNESS_BUDGET_S = 60.0
NONCE_BYTES = 8
EXPIRED = "the time for this check was used up"
TRUE, FALSE, UNDEFINED, UNSURE = "true", "false", "undefined", "unsure"
REPORT_EVALUATED_CLAUSES = f"""\
#include <stdio.h>
#include <string.h>
#include <e_acsl.h>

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
    int undefined = !predicate && strcmp(data->kind, "RTE") == 0;
    const char *verdict = !__e_acsl_sound_verdict ? is_unsure : undefined ? is_undefined : predicate ? is_true : is_false;
    if (!undefined && strcmp(data->kind, "Precondition") != 0) return;
    if (already_reported(data->pred_txt, verdict)) return;
    fprintf(stderr, "\\n%s %s %s:%d ", MARKER, verdict, data->file, data->line);
    for (const char *c = data->pred_txt; *c; c++) fputc(*c == '\\n' ? ' ' : *c, stderr);
    fputc('\\n', stderr);
}}
"""

_REQUIRES_RE = re.compile(r"\brequires\b")
_BEHAVIOR_CHECK_RE = re.compile(r":\d+ (?:all|complete|disjoint) behaviors ")


@dataclass(frozen=True)
class CaseWitness:
    case: str
    clauses: tuple[str, ...]
    problem: str | None


def _requires_clauses(contracts: list[TargetContract]) -> int:
    return sum(
        len(_REQUIRES_RE.findall(annotation.body))
        for contract in contracts
        for annotation in find_annotations(contract.text)
    )


def _evaluated(proc: ProcResult, marker: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {TRUE: [], FALSE: [], UNDEFINED: [], UNSURE: []}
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
            "function it does not model, such as strtol or fgets"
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
        self.work = gate.work / "witness"
        self.program = self.work / "test.e-acsl"
        self.generated = self.work / "test.e-acsl.c"
        self.marker = f"LEANC-PRECONDITION-{secrets.token_hex(NONCE_BYTES)}"
        self.deadline = time.monotonic() + gate.ctx.timeout(WITNESS_BUDGET_S)

    def remaining(self) -> float:
        return self.deadline - time.monotonic()

    def _argv(self, report: Path) -> list[str]:
        spec = self.gate.spec
        includes = [f"-I{directory}" for directory in spec.sources.include_dirs]
        options = " ".join([f"-std={spec.language.standard}", *includes, *preprocessor_define_args(spec.compile.defines)])
        return [
            E_ACSL_COMPILER, "--compile", "--quiet", "--instrumented-only",
            f"--frama-c-extra=-no-unicode -e-acsl-functions={self.gate.target}",
            f"--extra-cpp-args={options}", f"--cpp-flags={options}", f"--external-assert={report}",
            f"--ocode={self.generated}", f"--oexec-e-acsl={self.program}",
            *spec.sources.editable, spec.tests.driver,
        ]

    def build(self) -> str | None:
        self.work.mkdir(parents=True, exist_ok=True)
        report = self.work / "report_clauses.c"
        report.write_text(f'#define MARKER "{self.marker}"\n{REPORT_EVALUATED_CLAUSES}', encoding="utf-8")
        limits = Limits(timeout_s=self.remaining(), memory_mb=self.gate.limits.memory_mb)
        proc = self.gate.invoke("precondition-witness-build", E_ACSL_COMPILER, self._argv(report), limits)
        if proc.ok:
            return None
        messages = (proc.stderr or proc.stdout).strip().splitlines() or ["no message"]
        return proc.error or (EXPIRED if proc.timed_out else f"{E_ACSL_COMPILER} failed: {messages[-1]}")

    def requires_clauses(self) -> int:
        texts = {self.generated.name: self.generated.read_text(encoding="utf-8", errors="replace")}
        return _requires_clauses(target_contracts(f"{GENERATED_PREFIX}{self.gate.target}", texts)[:1])

    def run_case(self, index: int, case: TestCase) -> CaseWitness:
        gate, tests = self.gate, self.gate.spec.tests
        left = self.remaining()
        if left <= 0:
            return CaseWitness(case.name, (), EXPIRED)
        cwd = self.work / f"case-{index}"
        cwd.mkdir()
        proc = gate.ctx.run(
            [str(self.program), *case.args],
            limits=Limits(
                timeout_s=min(left, gate.ctx.timeout(case.timeout_s or tests.timeout_s)),
                max_output_bytes=tests.max_output_bytes,
            ),
            cwd=cwd,
            stdin_data=case.stdin.encode("utf-8") if case.stdin is not None else None,
            mounts=SandboxMounts(ro=[str(self.work)], rw=[str(cwd)]),
        )
        gate.record(f"precondition-witness-{index}", E_ACSL_TEST, proc, tests.max_output_bytes)
        clauses = _evaluated(proc, self.marker)
        return CaseWitness(case.name, tuple(clauses[TRUE]), _case_problem(proc, case, clauses, gate.target))


def _facts(requires: int, problem: str | None, cases: list[CaseWitness]) -> dict[str, Any]:
    return {"requires_clauses": requires, "problem": problem, "cases": [asdict(case) for case in cases]}


def witness_precondition(gate: WpGate, seen_by_frama_c: dict[str, str]) -> dict[str, Any]:
    views = [gate.headers, *({unit: text} for unit, text in seen_by_frama_c.items())]
    requires = max(_requires_clauses(target_contracts(gate.target, view)) for view in views)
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
    requires = max(requires, program.requires_clauses())
    cases = [program.run_case(index, case) for index, case in enumerate(tests.cases)]
    evaluated = {clause for case in cases if case.problem is None for clause in case.clauses}
    if not evaluated:
        problem = excerpt([f"test case {case.case}: {case.problem}" for case in cases])
    elif len(evaluated) != requires:
        problem = f"E-ACSL evaluated {len(evaluated)} of {requires} requires clauses in the test cases"
    return _facts(requires, problem, cases)
