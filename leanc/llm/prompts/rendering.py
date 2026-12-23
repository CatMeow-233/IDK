from __future__ import annotations

import json
from dataclasses import replace
from itertools import takewhile

from leanc.foundation.models import (
    OWNERSHIP_TRACE_LABEL,
    Diagnostic,
    FailureReport,
    Location,
    PolicyViolation,
    TraceStep,
    VerificationResult,
)
from leanc.llm.base import AttemptFeedback
from leanc.llm.prompts.text import (
    DEFAULT_LIMITS,
    PromptLimits,
    fence,
    numbered_excerpt,
    truncate,
)
from leanc.specs.model import Spec

MAX_DIAGNOSTIC_PATH_STEPS = 10
MAX_TRACE_STEP_CHARS = 300
MAX_ATTEMPT_DIFF_CHARS = 12_000
MAX_ATTEMPT_FAILURES = 4
MAX_ATTEMPT_ERRORS = 10
MAX_ATTEMPT_VIOLATIONS = 10
MIN_SHARED_STEPS = 3
SAME_AS = "the same as for {id} above in this list"
CODE_RULES_HEADING = "## Rules for the code (an answer that breaks one is refused before any test or proof runs)"
LAST_ATTEMPT_HEADING = (
    "## The last candidate that was checked: round {number} (NOT accepted: the sources above do not contain it, and "
    "the line numbers below are its own)"
)
NOTHING_NEW = (
    "Every error and failure the tools reported for it is also reported, at the same place, for the sources above."
)
ATTEMPT_ERRORS_HEAD = "errors the tools reported for it that are new or at another place:\n"
ATTEMPT_FAILURES_HEAD = "its failures that are new, have new evidence or are at another place:\n"
NO_CANDIDATE_SINCE = "The later round(s) {numbers} gave no other candidate to check; their notes above say why."


def _enum_text(value: object) -> str:
    return value.value if hasattr(value, "value") else str(value)


def render_location(loc: Location | None) -> str:
    return loc.short() if loc is not None else "?"


def render_diagnostic(d: Diagnostic, limits: PromptLimits = DEFAULT_LIMITS) -> str:
    rule = f" {d.rule_id}" if d.rule_id else ""
    where = f" at {render_location(d.location)}" if d.location else ""
    text = f"- [{d.tool}] {d.severity}{rule}{where}: {d.message}"
    for step in d.path[:MAX_DIAGNOSTIC_PATH_STEPS]:
        text += f"\n    path: {render_location(step.location)}: {step.message}"
    if len(d.path) > MAX_DIAGNOSTIC_PATH_STEPS:
        text += f"\n    path: ... {len(d.path) - MAX_DIAGNOSTIC_PATH_STEPS} more step(s)"
    return truncate(text, limits.max_item_chars, label="diagnostic")


def _text_or_reference(text: str, first_with_it: FailureReport | None) -> str:
    return min(text, SAME_AS.format(id=first_with_it.id), key=len) if first_with_it is not None else text


def _inputs_line(f: FailureReport, limits: PromptLimits, earlier: list[FailureReport]) -> str:
    shown = f.inputs[: limits.max_inputs]
    inputs = ", ".join(f"{i.name}={i.value}" for i in shown)
    if len(f.inputs) > len(shown):
        inputs += f", ... ({len(f.inputs) - len(shown)} more)"
    same = next((other for other in earlier if other.inputs == f.inputs), None)
    return f"  inputs: {_text_or_reference(truncate(inputs, limits.max_item_chars, label='inputs'), same)}"


def _explanation_line(f: FailureReport, limits: PromptLimits, earlier: list[FailureReport]) -> str:
    same = next((other for other in earlier if other.explanation == f.explanation), None)
    explanation = truncate(f.explanation, limits.max_item_chars, label="explanation")
    return f"  explanation: {_text_or_reference(explanation, same)}"


def _window_start(f: FailureReport, limits: PromptLimits) -> int:
    return max(0, len(f.trace) - limits.max_trace_steps)


def _steps_printed_before(f: FailureReport, earlier: list[FailureReport], limits: PromptLimits) -> tuple[int, int, str]:
    longest = nothing = (_window_start(f, limits), _window_start(f, limits), "")
    for position, other in enumerate(earlier):
        if _steps_printed_before(other, earlier[:position], limits)[2]:
            continue
        pairs = zip(other.trace, f.trace, strict=False)
        equal = sum(1 for _ in takewhile(lambda pair: pair[0] == pair[1], pairs))
        printed_in_both = (max(_window_start(f, limits), _window_start(other, limits)), equal, other.id)
        longest = max(longest, printed_in_both, key=lambda span: span[1] - span[0])
    return longest if longest[1] - longest[0] >= MIN_SHARED_STEPS else nothing


def _step_line(step: TraceStep) -> str:
    where = f" {render_location(step.location)}" if step.location else ""
    return f"    [{step.kind}]{where} {truncate(step.text, MAX_TRACE_STEP_CHARS, label='step')}".rstrip()


def _trace_lines(f: FailureReport, limits: PromptLimits, earlier: list[FailureReport]) -> list[str]:
    start, total = _window_start(f, limits), len(f.trace)
    first, after, other = _steps_printed_before(f, earlier, limits)
    reference = [f"    (steps {first + 1} to {after} are {SAME_AS.format(id=other)})"] if other else []
    return [
        f"  trace (steps {start + 1} to {total} of {total}):",
        *map(_step_line, f.trace[start:first]),
        *reference,
        *map(_step_line, f.trace[after:]),
    ]


def _code_excerpt_lines(f: FailureReport, sources: dict[str, str] | None) -> list[str]:
    if not (sources and f.location and f.location.file in sources and f.location.line):
        return []
    excerpt = numbered_excerpt(sources[f.location.file], f.location.line)
    if not excerpt:
        return []
    return [f"  code at {f.location.file}:{f.location.line}:", *("    " + x for x in excerpt.splitlines())]


def render_failure(
    f: FailureReport,
    limits: PromptLimits = DEFAULT_LIMITS,
    sources: dict[str, str] | None = None,
    printed_before: list[FailureReport] | None = None,
) -> str:
    earlier = printed_before or []
    lines = [f"- id: {f.id}", f"  kind: {f.kind}; detected by: {f.tool}"]
    if f.property_id:
        lines.append(f"  property: {f.property_id}")
    lines.append(f"  description: {truncate(f.description, limits.max_item_chars, label='description')}")
    if f.location:
        lines.append(f"  location: {render_location(f.location)}")
    if f.inputs:
        lines.append(_inputs_line(f, limits, earlier))
    if f.call_stack:
        lines.append(f"  call stack: {' -> '.join(f.call_stack)}")
    if f.trace:
        lines.extend(_trace_lines(f, limits, earlier))
    if f.explanation:
        lines.append(_explanation_line(f, limits, earlier))
    if f.ownership_trace is not None:
        evidence = truncate(f.ownership_trace.describe(), limits.max_item_chars, label="ownership trace")
        lines.append(f"  {OWNERSHIP_TRACE_LABEL}: {evidence}")
    lines.extend(_code_excerpt_lines(f, sources))
    return "\n".join(lines)


def render_failures(
    failures: list[FailureReport], limits: PromptLimits = DEFAULT_LIMITS, sources: dict[str, str] | None = None
) -> str:
    if not failures:
        return "(none)"
    shown = failures[: limits.max_failures]
    out = [render_failure(f, limits, sources, shown[:position]) for position, f in enumerate(shown)]
    if len(failures) > len(shown):
        out.append(f"- ... {len(failures) - len(shown)} more failure(s) omitted")
    return "\n".join(out)


def _repeats(d: Diagnostic, f: FailureReport, limits: PromptLimits) -> bool:
    path = [(step.location, step.message) for step in d.path]
    trace = [(step.location, step.text) for step in f.trace]
    return (
        (d.tool, d.location) == (f.tool, f.location)
        and d.message in (f.description, f"{f.description} [{f.property_id}]")
        and (d.rule_id in (None, f.kind) or d.rule_id in (f.property_id or ""))
        and (not path or (path == trace and len(trace) <= limits.max_trace_steps))
    )


def diagnostics_beyond_failures(
    diags: list[Diagnostic], failures: list[FailureReport], limits: PromptLimits = DEFAULT_LIMITS
) -> list[Diagnostic]:
    printed = failures[: limits.max_failures]
    return [d for d in diags if not any(_repeats(d, f, limits) for f in printed)]


def render_diagnostics(diags: list[Diagnostic], limits: PromptLimits = DEFAULT_LIMITS) -> str:
    if not diags:
        return "(none)"
    shown = diags[: limits.max_diagnostics]
    out = [render_diagnostic(d, limits) for d in shown]
    if len(diags) > len(shown):
        out.append(f"- ... {len(diags) - len(shown)} more diagnostic(s) omitted")
    return "\n".join(out)


def render_history(history: list[dict], limits: PromptLimits = DEFAULT_LIMITS) -> str:
    if not history:
        return "(this is the first round)"
    shown = history[-limits.max_history :]
    out = []
    if len(history) > len(shown):
        out.append(f"- ... {len(history) - len(shown)} earlier round(s) omitted")
    for entry in shown:
        entry_json = json.dumps(entry, ensure_ascii=False, default=str)
        out.append("- " + truncate(entry_json, limits.max_item_chars, label="round"))
    return "\n".join(out)


def _violation_lines(violations: list[PolicyViolation]) -> str:
    lines = [f"- {v.rule}: {v.message}" for v in violations[:MAX_ATTEMPT_VIOLATIONS]]
    if len(violations) > len(lines):
        lines.append(f"- ... {len(violations) - len(lines)} more violation(s) omitted")
    return "\n".join(lines)


def render_attempt(attempt: AttemptFeedback, current_round: int, limits: PromptLimits = DEFAULT_LIMITS) -> str:
    limits = replace(limits, max_failures=MAX_ATTEMPT_FAILURES, max_diagnostics=MAX_ATTEMPT_ERRORS)
    parts = [LAST_ATTEMPT_HEADING.format(number=attempt.round)]
    if attempt.round + 1 < current_round:
        numbers = ", ".join(str(number) for number in range(attempt.round + 1, current_round))
        parts.append(NO_CANDIDATE_SINCE.format(numbers=numbers))
    if not (attempt.violations or attempt.gates_without_verdict or attempt.errors or attempt.failures):
        parts.append(NOTHING_NEW)
    parts.append("its diff:\n" + fence(truncate(attempt.diff, MAX_ATTEMPT_DIFF_CHARS, label="diff"), "diff"))
    if attempt.violations:
        parts.append("policy violations:\n" + _violation_lines(attempt.violations))
    if attempt.gates_without_verdict:
        shown = (truncate(gate, limits.max_item_chars, label="gate") for gate in attempt.gates_without_verdict)
        parts.append("gates that reached no complete verdict on it:\n" + "\n".join(f"- {gate}" for gate in shown))
    errors = diagnostics_beyond_failures(attempt.errors, attempt.failures, limits)
    if errors:
        parts.append(ATTEMPT_ERRORS_HEAD + render_diagnostics(errors, limits))
    if attempt.failures:
        parts.append(ATTEMPT_FAILURES_HEAD + render_failures(attempt.failures, limits))
    return "\n".join(parts)


def render_verification(result: VerificationResult, limits: PromptLimits = DEFAULT_LIMITS) -> str:
    head = f"status: {_enum_text(result.status)}"
    if result.spec_id:
        head += f"\nspec: {result.spec_id}" + (f" v{result.spec_version}" if result.spec_version else "")
    lines = [head]
    if result.reasons:
        lines.append("reasons:")
        lines.extend(f"- {truncate(r, limits.max_item_chars, label='reason')}" for r in result.reasons)
    if result.stages:
        lines.append("stages:")
        for stage in result.stages:
            optional = "" if stage.required else " (optional)"
            summary = f": {truncate(stage.summary, limits.max_item_chars, label='summary')}" if stage.summary else ""
            lines.append(f"- {stage.stage}{optional}: {_enum_text(stage.outcome)}{summary}")
    failures = result.all_failures()
    lines.append(f"failures ({len(failures)}):")
    lines.append(render_failures(failures, limits))
    if result.assumptions:
        lines.append("assumptions (scope of a bounded result):")
        lines.extend(f"- {a}" for a in result.assumptions)
    if result.limitations:
        lines.append("limitations:")
        lines.extend(f"- {x}" for x in result.limitations)
    return "\n".join(lines)


def render_code_rules(rules: tuple[str, ...]) -> str | None:
    return "\n- ".join([CODE_RULES_HEADING, *rules]) if rules else None


def interface_summary(spec: Spec) -> str:
    target = spec.target
    lines = [f"function: {target.function}", f"signature: {target.signature}"]
    for p in target.params:
        lines.append(f"param {p.name}: {p.type}" + (f" - {p.description}" if p.description else ""))
    returns = target.returns
    lines.append(f"returns: {returns.type}" + (f" - {returns.description}" if returns.description else ""))
    for v in returns.values:
        lines.append(f"  {v.value}: {v.meaning}")
    contract = spec.contract
    for label, items in (("pre", contract.preconditions), ("post", contract.postconditions)):
        for cond in items:
            lines.append(f"{label} {cond.id}: {cond.text}")
    for s in contract.safety:
        lines.append(f"safety {s.id}: {s.text}")
    for frame in contract.frame:
        lines.append(f"frame: {frame}")
    return "\n".join(lines)
