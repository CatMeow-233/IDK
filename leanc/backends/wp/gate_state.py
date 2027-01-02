from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, NamedTuple

from leanc.backends.wp.argv import GCC_ENUM_TYPES, MACHDEP, MEMORY_MODEL, RTE_CLASSES
from leanc.backends.wp.assumptions import wp_assumptions
from leanc.backends.wp.build_target import UNQUERIED_BUILD_TARGET
from leanc.backends.wp.compile_flags import COMPILE_FLAGS_DETAIL, classify_wp_compile_flags
from leanc.backends.wp.verdict import Verdict, within_build_semantics
from leanc.foundation.models import Diagnostic, FailureReport, StageResult, ToolInvocation
from leanc.foundation.redact import redact
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome, outcome_to_status
from leanc.rules.acsl import TargetContract
from leanc.toolchain.context import BackendContext
from leanc.toolchain.framac import FramaC

STAGE = "wp"
TOOL = "frama-c-wp"
STDERR_SEPARATOR = "\n--- stderr ---\n"


def _initial_details(ctx: BackendContext) -> dict[str, Any]:
    wp = ctx.spec.wp
    return {
        "frama_c": None,
        "frama_c_version": None,
        "why3": None,
        "why3_version": None,
        "provers": list(wp.provers) if wp else [],
        "prover_versions": {},
        "provers_detected": [],
        "prover_timeout_s": None,
        "prover_processes": None,
        "require_termination": bool(wp and wp.require_termination),
        "machdep": MACHDEP,
        COMPILE_FLAGS_DETAIL: None,
        "frama_c_model_verdict": None,
        "project_text": {"problems": []},
        "memory_model": MEMORY_MODEL,
        "rte_checks": list(RTE_CLASSES),
        "sandbox": ctx.sandbox.kind,
        "argv": {},
        "raw": {},
        "contract": [],
        "goals_total": 0,
        "goals_proved": 0,
        "goals_by_verdict": {},
        "smoke_tests": None,
        "console": {},
        "goals": [],
        "warnings": [],
        "library_functions_with_generated_clauses": [],
        "missing_specification": [],
        "other_warnings": [],
        "model_gaps": [],
        "assumed_properties": None,
        "precondition_witness": None,
        "contract_replay": None,
        "notes": [],
        "assumptions": [],
    }


class WpGate:
    def __init__(self, ctx: BackendContext):
        self.started = time.monotonic()
        self.ctx = ctx
        self.spec = ctx.spec
        self.wp = ctx.spec.wp
        self.target = ctx.spec.target.function
        self.snapshot = Path(os.path.realpath(ctx.snapshot_dir))
        self.raw_root = ctx.raw_dir / STAGE
        self.work = ctx.build_dir / STAGE
        self.why3_conf = self.work / "why3.conf"
        self.compile_flags = classify_wp_compile_flags(ctx.spec.compile.flags, UNQUERIED_BUILD_TARGET)
        self.details = _initial_details(ctx)
        self.invocations: list[ToolInvocation] = []
        self.diagnostics: list[Diagnostic] = []
        self.failures: list[FailureReport] = []
        self.fc: FramaC
        self.headers: dict[str, str] = {}
        self.contracts: list[TargetContract] = []
        self.enum_types = GCC_ENUM_TYPES
        self.code_gaps: list[NamedTuple] = []
        self.limits: Limits
        self.env: dict[str, str] = {}
        self.mounts = None

    def result(self, model_verdict: Verdict) -> StageResult:
        verdict = within_build_semantics(model_verdict, self.compile_flags.not_applied)
        self.details["frama_c_model_verdict"] = {"outcome": model_verdict.outcome.value, "summary": model_verdict.summary}
        self.details["assumptions"] = wp_assumptions(
            self.ctx, self.details, self.compile_flags, verdict.outcome, model_verdict.outcome
        )
        severity = "error" if verdict.outcome is Outcome.ERROR else "warning"
        self.diagnostics += [
            Diagnostic(tool=TOOL, rule_id=rule_id, severity=severity, message=verdict.summary) for rule_id in verdict.rule_ids
        ]
        return StageResult(
            stage=STAGE,
            outcome=verdict.outcome,
            status=outcome_to_status(STAGE, verdict.outcome),
            summary=verdict.summary,
            diagnostics=self.diagnostics,
            failures=self.failures,
            invocations=self.invocations,
            details=self.details,
            duration_s=round(time.monotonic() - self.started, 3),
        )

    def invoke(
        self, what: str, tool: str, argv: list[str], limits: Limits, env: dict[str, str] | None = None,
        stdin_data: bytes | None = None, cwd: Path | None = None,
    ) -> ProcResult:
        proc = self.ctx.run(
            argv, limits=limits, cwd=cwd or self.snapshot, env_extra={**self.env, **(env or {})}, stdin_data=stdin_data, mounts=self.mounts
        )
        self.record(what, tool, proc, limits.max_output_bytes)
        return proc

    def record(self, what: str, tool: str, proc: ProcResult, max_output_bytes: int) -> None:
        ctx = self.ctx
        log = self.raw_root / f"{what}.log"
        log.write_text(redact(proc.stdout + (STDERR_SEPARATOR + proc.stderr if proc.stderr else "")), encoding="utf-8")
        self.details["raw"][f"{what}_log"] = ctx.relrun(log)
        self.details["argv"][what] = list(proc.display_argv or proc.argv)
        note = f"output truncated at {max_output_bytes} bytes" if proc.output_truncated else None
        self.invocations.append(proc.to_invocation(tool, ctx.run_dir, ctx.log_name(STAGE, what), note=note))
