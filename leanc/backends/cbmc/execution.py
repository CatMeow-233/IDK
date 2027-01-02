from __future__ import annotations

import os
import signal
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import chain, count
from pathlib import Path
from typing import Any, Literal, NamedTuple

from leanc.backends.cbmc.argv import APPROVED_BOUNDS, COVER_MODES, Mode, build_cbmc_argv
from leanc.backends.cbmc.cost import SOLVING, where_it_stopped
from leanc.backends.cbmc.output import CbmcOutput, interpret_output
from leanc.backends.cbmc.second_solver import how_it_ran, second_solver
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.backends.termination import OUT_OF_MEMORY_SIGNALS, trusted_tool_terminating_signal
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.reasons import WAY_OUT
from leanc.foundation.run_ahead import Beside
from leanc.foundation.runner import MIB, Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.specs.model import VerificationConfig
from leanc.toolchain.context import BackendContext

STAGE = "cbmc"
TOOL = "cbmc"
MAX_OUTPUT_BYTES = 256 * MIB
MAX_LISTED_ITEMS = 3
GATE_WALL_SECONDS_PER_CPU_SECOND = 8
OUT_OF_MEMORY_MARKERS = ("out of memory", "bad_alloc", "cannot allocate memory", "memory exhausted")
SIGNALS_HINTING_OUT_OF_MEMORY = tuple(OUT_OF_MEMORY_SIGNALS)
INVARIANT_REPORT_BEGIN = "--- begin invariant violation report ---"
INVARIANT_REPORT_END = "--- end invariant violation report ---"
INVARIANT_FAILED_MARKER = "Invariant check failed"
INVARIANT_REPORT_FIELDS = ("File:", "Condition:", "Reason:")
MAX_INVARIANT_FIELD_CHARS = 300
CBMC_ERROR_RULE = "cbmc-error"
OUT_OF_MEMORY_RULE = "out-of-memory"
INTERNAL_ERROR_RULE = "cbmc-internal-error"
STOPPED_RUN_RULE = "cbmc-stopped-run"
FAULTS_OF_CBMC = frozenset({CBMC_ERROR_RULE, OUT_OF_MEMORY_RULE, INTERNAL_ERROR_RULE, STOPPED_RUN_RULE})
MEMORY_REMEDY = (
    "use fewer or shorter nondet_ inputs in the harness or a smaller unwind, then raise memory_mb. Four things cost most, where the program "
    "does them: a copy whose size or place is no constant into an object of more than a few hundred bytes (verify with a smaller size "
    "constant); such a copy into a buffer that grows, while the program makes heap records behind a condition or more than 8 of them (make "
    "them without a condition, or as variables); a text that snprintf() or sprintf() writes into a heap block whose size is no constant "
    "(give the block room for the longest text, as in malloc(48)); and a goto back out of a loop, which multiplies the rounds of both "
    "(write one loop, or give one of the two its own bound in verification.unwindset)"
)

TIME_REMEDY = (
    "the solver took the time: let the harness choose from smaller ranges, choose fewer values or claim less, then raise timeout_s. A product, a "
    "quotient or a remainder of values that the harness leaves open costs most, `seconds / 3600` too"
)
RUNS_WITH_THEIR_OWN_REMEDY = frozenset({"pointers"})

ExpectedSection = Literal["result", "goals"]


class FrontendFailure(NamedTuple):
    marker: str
    kind: str
    rule: str


TOO_MANY_OBJECTS = "too many addressed objects"
FRONTEND_FAILURES = (
    FrontendFailure("PARSING ERROR", "could not parse the program (PARSING ERROR)", "parsing-error"),
    FrontendFailure(
        "CONVERSION ERROR", "could not type-check / convert the program (CONVERSION ERROR)", "conversion-error"
    ),
    FrontendFailure(TOO_MANY_OBJECTS, "needs a larger verification.object_bits in the spec (8 if not set)", "object-bits"),
)
FRONTEND_ERROR_MARKERS = tuple(failure.marker for failure in FRONTEND_FAILURES)

_SIGNAL_NAMES = {member.value: member.name for member in signal.Signals}


@dataclass
class CbmcRun:
    mode: str
    argv: list[str]
    proc: ProcResult
    raw_path: Path
    raw_ref: str
    output: CbmcOutput
    invocation: ToolInvocation
    smaller: Mapping[str, int] = field(default_factory=dict)


@dataclass
class ToolProblem:
    outcome: Outcome
    summary: str
    diagnostics: list[Diagnostic] = field(default_factory=list)
    unit: str | None = None


def refusal(rule_id: str, summary: str, outcome: Outcome = Outcome.ERROR, location: Location | None = None) -> ToolProblem:
    severity = "error" if outcome is Outcome.ERROR else "warning"
    return ToolProblem(outcome, summary, [Diagnostic(tool=TOOL, rule_id=rule_id, severity=severity, message=summary, location=location)])


def cbmc_limits(ctx: BackendContext) -> Limits:
    verification = ctx.spec.verification
    timeout_s = ctx.timeout(verification.timeout_s)
    return Limits(
        timeout_s=timeout_s,
        busy_until=time.monotonic() + GATE_WALL_SECONDS_PER_CPU_SECOND * timeout_s,
        memory_mb=verification.memory_mb,
        max_output_bytes=MAX_OUTPUT_BYTES,
    )


def new_raw_file(ctx: BackendContext, stem: str) -> Path:
    numbers = chain([""], (f"-{number}" for number in count(2)))
    return next(path for number in numbers if not (path := ctx.raw_dir / f"{stem}{number}.json").exists())


def snapshot_cwd(ctx: BackendContext) -> Path:
    return Path(os.path.abspath(ctx.snapshot_dir))


def analysis_options(ctx: BackendContext, mode: Mode, limits: Limits) -> dict[str, Any]:
    second_try = None if mode in COVER_MODES else second_solver(ctx)
    return {"limits": replace(limits, drops_indentation=True), "cwd": snapshot_cwd(ctx), "second_try": second_try}


def execute_cbmc(
    ctx: BackendContext,
    mode: Mode,
    limits: Limits,
    inputs: Sequence[str],
    log_name: str,
    selected: Sequence[str] = (),
    smaller: Mapping[str, int] = APPROVED_BOUNDS,
    beside: Beside | None = None,
    needs_every_check: bool = True,
) -> CbmcRun:
    argv = build_cbmc_argv(ctx, mode=mode, inputs=inputs, selected=selected, smaller=smaller, needs_every_check=needs_every_check)
    proc = ctx.run(argv, beside=beside, **analysis_options(ctx, mode, limits))
    raw_path = new_raw_file(ctx, f"cbmc-{mode}")
    raw_path.write_text(proc.stdout, encoding="utf-8")
    raw_ref = ctx.relrun(raw_path)
    note = f"output truncated at {limits.max_output_bytes} bytes" if proc.output_truncated else how_it_ran(ctx, proc)
    return CbmcRun(
        mode=mode,
        argv=list(proc.display_argv),
        proc=proc,
        raw_path=raw_path,
        raw_ref=raw_ref,
        output=interpret_output(proc.stdout),
        invocation=proc.to_invocation(TOOL, ctx.run_dir, log_name, note, stdout_path=raw_ref),
        smaller=dict(smaller),
    )


def auxiliary_run_problem(what: str, proc: ProcResult, limits: Limits) -> ToolProblem | None:
    if proc.error:
        return ToolProblem(Outcome.ERROR, f"{what} could not be started: {proc.error}")
    if proc.timed_out:
        return ToolProblem(Outcome.TIMEOUT, f"{what} timed out after {proc.time_limit}; no verdict")
    if proc.output_truncated:
        return ToolProblem(Outcome.ERROR, f"{what} output exceeded {limits.max_output_bytes} bytes and was truncated")
    if proc.exit_code != 0:
        excerpt = "; ".join(line.strip() for line in proc.stderr.strip().splitlines()[-MAX_LISTED_ITEMS:] if line.strip())
        return ToolProblem(Outcome.ERROR, f"{what} failed with exit code {proc.exit_code}" + (f": {excerpt}" if excerpt else ""))
    return None


def _signal_name(number: int) -> str:
    return _SIGNAL_NAMES.get(number, f"signal {number}")


def _meaningful_errors(output: CbmcOutput) -> list[tuple[str, dict]]:
    errors = []
    for message in output.errors:
        text = str(message.get("messageText", "")).strip()
        if text and text not in FRONTEND_ERROR_MARKERS:
            errors.append((text, message))
    return errors


def error_diagnostics(output: CbmcOutput, rule: str) -> list[Diagnostic]:
    return [
        Diagnostic(
            tool=TOOL,
            rule_id=rule,
            severity="error",
            message=text,
            location=location_from_cbmc(message.get("sourceLocation")),
        )
        for text, message in _meaningful_errors(output)
    ]


def messages_excerpt(output: CbmcOutput, stderr: str, limit: int = MAX_LISTED_ITEMS) -> str:
    items = []
    for text, message in _meaningful_errors(output):
        location = location_from_cbmc(message.get("sourceLocation"))
        items.append(f"{location.short()}: {text}" if location and location.file else text)
    if not items and stderr.strip():
        items = [line.strip() for line in stderr.strip().splitlines()[-limit:] if line.strip()]
    more = f" (+{len(items) - limit} more)" if len(items) > limit else ""
    return "; ".join(items[:limit]) + more


def ran_out_of_memory(run: CbmcRun) -> bool:
    texts = " ".join([*run.output.error_texts(), run.proc.stderr]).lower()
    return any(marker in texts for marker in OUT_OF_MEMORY_MARKERS)


def stopped_by_a_limit(run: CbmcRun) -> bool:
    proc = run.proc
    too_many_objects = TOO_MANY_OBJECTS in " ".join(run.output.error_texts())
    return proc.timed_out or proc.output_truncated or too_many_objects or ran_out_of_memory(run)


def _invariant_report(text: str) -> str | None:
    begin = text.find(INVARIANT_REPORT_BEGIN)
    if begin < 0:
        begin = text.find(INVARIANT_FAILED_MARKER)
    if begin < 0:
        return None
    end = text.find(INVARIANT_REPORT_END, begin)
    return text[begin:] if end < 0 else text[begin:end]


def invariant_violation_excerpt(*texts: str) -> str | None:
    for text in texts:
        report = _invariant_report(text)
        if report is None:
            continue
        fields = [
            line.strip()[:MAX_INVARIANT_FIELD_CHARS]
            for line in report.splitlines()
            if line.strip().startswith(INVARIANT_REPORT_FIELDS)
        ]
        return "; ".join(fields) or INVARIANT_FAILED_MARKER
    return None


def _internal_error_problem(what: str, excerpt: str, signal_number: int | None) -> ToolProblem:
    ending = f", killed by {_signal_name(signal_number)}" if signal_number is not None else ""
    return ToolProblem(
        Outcome.ERROR,
        f"{what} failed with a CBMC internal error (invariant violation{ending}): {excerpt}; no verdict",
        [Diagnostic(tool=TOOL, rule_id=INTERNAL_ERROR_RULE, severity="error", message=excerpt)],
    )


def _killed_problem(
    what: str, signal_number: int, out_of_memory: bool, verification: VerificationConfig, output: CbmcOutput
) -> ToolProblem:
    hint = ""
    if out_of_memory or signal_number in SIGNALS_HINTING_OUT_OF_MEMORY:
        hint = f" (possibly out of memory: verification.memory_mb={verification.memory_mb})"
    return ToolProblem(
        Outcome.ERROR, f"{what} was killed by {_signal_name(signal_number)}{hint}", error_diagnostics(output, CBMC_ERROR_RULE)
    )


def _verdicts_unusable(output: CbmcOutput, section: list[dict] | None) -> bool:
    return bool(output.parse_error) or section is None


def _frontend_failure(output: CbmcOutput) -> FrontendFailure | None:
    texts = " ".join(output.error_texts())
    return next((failure for failure in FRONTEND_FAILURES if failure.marker in texts), None)


def _with_excerpt(summary: str, excerpt: str) -> str:
    return summary + (f": {excerpt}" if excerpt else "")


def _missing_section_problem(what: str, run: CbmcRun, expect: ExpectedSection) -> ToolProblem:
    frontend = _frontend_failure(run.output)
    if frontend is not None:
        kind, rule = frontend.kind, frontend.rule
    else:
        kind, rule = f"produced no {expect} (exit code {run.proc.exit_code})", CBMC_ERROR_RULE
    return ToolProblem(
        Outcome.ERROR,
        _with_excerpt(f"{what} {kind}", messages_excerpt(run.output, run.proc.stderr)),
        error_diagnostics(run.output, rule),
    )


def tool_problem(run: CbmcRun, limits: Limits, ctx: BackendContext, *, expect: ExpectedSection) -> ToolProblem | None:
    proc, output = run.proc, run.output
    verification = ctx.spec.verification
    what = f"CBMC ({run.mode} run)"
    if proc.error:
        return ToolProblem(Outcome.ERROR, f"{what} could not be started: {proc.error}")
    if proc.timed_out:
        place = where_it_stopped(output)
        in_the_solver = place.startswith(SOLVING) and run.mode not in RUNS_WITH_THEIR_OWN_REMEDY
        stopped = "; ".join(filter(None, (f"{what} was stopped {place}", how_it_ran(ctx, proc))))
        return ToolProblem(
            Outcome.TIMEOUT,
            f"{what} timed out after {proc.time_limit} (verification.timeout_s={verification.timeout_s:g}, "
            f"timeout scale {ctx.options.timeout_scale:g}); no verdict" + (f"; {WAY_OUT}{TIME_REMEDY}" if in_the_solver else ""),
            [Diagnostic(tool=TOOL, rule_id=STOPPED_RUN_RULE, message=stopped)],
        )
    if proc.output_truncated:
        return ToolProblem(
            Outcome.ERROR,
            f"{what} output exceeded {limits.max_output_bytes} bytes and was truncated; "
            "the result cannot be interpreted",
        )
    out_of_memory = ran_out_of_memory(run)
    signal_number = trusted_tool_terminating_signal(proc)
    section = output.results if expect == "result" else output.goals
    if signal_number is not None or _verdicts_unusable(output, section):
        invariant = invariant_violation_excerpt(proc.stderr, *output.error_texts())
        if invariant is not None:
            return _internal_error_problem(what, invariant, signal_number)
    if signal_number is not None:
        return _killed_problem(what, signal_number, out_of_memory, verification, output)
    if out_of_memory and _verdicts_unusable(output, section):
        return ToolProblem(
            Outcome.ERROR,
            f"{what} ran out of memory (verification.memory_mb={verification.memory_mb}); {MEMORY_REMEDY}: "
            f"{messages_excerpt(output, proc.stderr)}",
            error_diagnostics(output, OUT_OF_MEMORY_RULE),
        )
    if output.parse_error:
        return ToolProblem(
            Outcome.ERROR,
            _with_excerpt(
                f"{what} produced unparsable JSON output ({output.parse_error}; exit code {proc.exit_code})",
                messages_excerpt(output, proc.stderr),
            ),
            error_diagnostics(output, CBMC_ERROR_RULE),
        )
    if section is None:
        return _missing_section_problem(what, run, expect)
    return None
