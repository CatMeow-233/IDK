from __future__ import annotations

import os
import re
from dataclasses import replace

import pytest
from inductive_iset_support import CONTRACTS, SOURCE, SPEC_FILE, iset_project
from inductive_repair_support import STEP_FAILURE, inductive_stage, verification

from leanc.backends.inductive.findings import unproved_failure
from leanc.foundation.models import CounterexampleInput, Diagnostic, FailureReport, Location, PathStep, TraceStep
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.llm.base import AttemptFeedback, RepairRequest
from leanc.llm.prompts import DEFAULT_LIMITS, build_repair_prompt, render_failures
from leanc.llm.prompts.rendering import MAX_ATTEMPT_FAILURES, render_attempt
from leanc.llm.prompts.repair import REPAIR_ANSWER_INSTRUCTION
from leanc.specs.loader import load_spec, spec_to_yaml

HARNESS_TEXT = "int main(void) { return 7171; }\n"
DRIVER_TEXT = "int main(void) { return 7272; }\n"
HEADER_TEXT = "int header_marker(void);\n"
CONTEXT_TEXT = "int inductive_harness_marker(void);\n"
RULE = "RULE_MARKER: refused"
FIRST_SOURCE, SECOND_SOURCE = "int first_round(void);\n", "int second_round(void);\n"


@pytest.fixture
def spec(tmp_path):
    return load_spec(iset_project(tmp_path, "fixed", with_contracts=False) / SPEC_FILE)


def _counterexample(number: int, steps: int = 3, **over) -> FailureReport:
    fields = {
        "id": f"cbmc:f.assertion.{number}",
        "kind": "counterexample",
        "tool": "cbmc",
        "property_id": f"f.assertion.{number}",
        "description": f"assertion number {number}",
        "location": Location(file=SOURCE, line=number),
        "inputs": [CounterexampleInput(name="n", value="1")],
        "trace": [TraceStep(kind="assignment", text=f"x = {step}") for step in range(steps)],
        "explanation": f"explanation of {number}",
    }
    return FailureReport(**{**fields, **over})


def _request(spec, **over) -> RepairRequest:
    fields = {
        "requirement": spec.requirement,
        "spec": spec,
        "spec_yaml": spec_to_yaml(spec),
        "round": 1,
        "sources": {SOURCE: FIRST_SOURCE},
        "headers": {"include/iset.h": HEADER_TEXT},
        "harness": HARNESS_TEXT,
        "tests": DRIVER_TEXT,
        "diagnostics": [],
        "failures": [_counterexample(1)],
        "history": [],
        "protected_context": {"harness/inductive.c": CONTEXT_TEXT},
        "code_rules": (RULE,),
    }
    return RepairRequest(**{**fields, **over})


def _later_round(spec) -> RepairRequest:
    return _request(
        spec,
        round=3,
        sources={SOURCE: SECOND_SOURCE, CONTRACTS: "{}\n"},
        failures=[_counterexample(2)],
        diagnostics=[Diagnostic(tool="clang", message="unused")],
        history=[{"round": 2, "note": "reverted"}],
        contracts_only=True,
        last_attempt=AttemptFeedback(round=2, diff="+int x;\n"),
        reason_codes=verification(inductive_stage(Outcome.INCONCLUSIVE, [STEP_FAILURE])).reason_codes,
    )


def test_everything_that_stays_the_same_in_a_session_comes_first(spec):
    first, later = build_repair_prompt(_request(spec)), build_repair_prompt(_later_round(spec))
    prefix = os.path.commonprefix([first.user, later.user])
    assert first.system == later.system
    for constant in (HARNESS_TEXT, DRIVER_TEXT, HEADER_TEXT, CONTEXT_TEXT, RULE, "## Interface", "## Inductive loop contracts"):
        assert constant in prefix, constant
    for changing in (FIRST_SOURCE, SECOND_SOURCE, "THIS ROUND", "assertion number", "(cbmc)"):
        assert changing not in prefix, changing
    assert first.user.rstrip().endswith(REPAIR_ANSWER_INSTRUCTION)


def test_a_prompt_over_the_cap_loses_trusted_context_before_sources_and_evidence(spec):
    request = replace(_later_round(spec), harness=HARNESS_TEXT + "/* filler */\n" * 1_000)
    full = build_repair_prompt(request).user
    limits = replace(DEFAULT_LIMITS, max_prompt_chars=len(full) - 5_000)
    cut = build_repair_prompt(request, limits).user
    assert len(cut) <= limits.max_prompt_chars and "session context truncated" in cut
    round_part = full[full.index("## Repair round 3") :]
    assert cut.endswith(round_part)


def _diagnostic(failure: FailureReport, **over) -> Diagnostic:
    message = f"{failure.description} [{failure.property_id}]"
    fields = {"tool": failure.tool, "severity": "error", "rule_id": "assertion", "message": message, "location": failure.location}
    return Diagnostic(**{**fields, **over})


def _prompt(spec, failures: list[FailureReport], diagnostics: list[Diagnostic]) -> str:
    return build_repair_prompt(_request(spec, failures=failures, diagnostics=diagnostics)).user


def test_a_finding_past_the_printed_failures_stays_in_the_diagnostics(spec):
    count = DEFAULT_LIMITS.max_failures + 3
    failures = [_counterexample(number) for number in range(1, count + 1)]
    prompt = _prompt(spec, failures, [_diagnostic(failure) for failure in failures])
    for number in range(1, count + 1):
        assert prompt.count(f"assertion number {number}\n") + prompt.count(f"assertion number {number} [") == 1, number
    assert "3 more failure(s) omitted" in prompt


@pytest.mark.parametrize(
    "over",
    [
        {"location": Location(file=SOURCE, line=99)},
        {"tool": "clang"},
        {"message": "assertion number 1 and more"},
        {"rule_id": "another-rule"},
        {"path": [PathStep(location=Location(file=SOURCE, line=5), message="frame #0")]},
    ],
)
def test_a_diagnostic_that_says_more_than_the_failure_is_kept(spec, over):
    failure = _counterexample(1)
    kept = _diagnostic(failure, **over)
    assert f"- [{kept.tool}] error {kept.rule_id}" in _prompt(spec, [failure], [kept])
    assert "- [cbmc]" not in _prompt(spec, [failure], [_diagnostic(failure)])


def test_a_path_is_dropped_only_when_the_failure_prints_the_same_steps(spec):
    def finding(steps: int) -> tuple[FailureReport, Diagnostic]:
        path = [PathStep(location=Location(file=SOURCE, line=n), message=f"step {n}") for n in range(1, steps + 1)]
        trace = [TraceStep(kind="path", location=step.location, text=step.message) for step in path]
        failure = _counterexample(1, trace=trace)
        return failure, _diagnostic(failure, path=path)

    for steps, dropped in ((3, True), (DEFAULT_LIMITS.max_trace_steps + 1, False)):
        failure, diagnostic = finding(steps)
        prompt = _prompt(spec, [failure], [diagnostic])
        assert ("- [cbmc]" not in prompt) is dropped and "step 1\n" in prompt


def _steps_in(text: str) -> list[int]:
    return [int(line.rsplit(" ", 1)[1]) for line in text.splitlines() if line.startswith("    [assignment]")]


def _entries(failures: list[FailureReport]) -> list[str]:
    return render_failures(failures).split("- id: ")[1:]


def _named_steps(entry: str, target: FailureReport) -> list[int]:
    named = re.search(rf"\(steps (\d+) to (\d+) are the same as for {re.escape(target.id)} above in this list\)", entry)
    return [] if named is None else list(range(int(named.group(1)) - 1, int(named.group(2))))


def test_steps_that_an_earlier_failure_prints_are_named_instead_of_repeated():
    first, second = _counterexample(1, 30), _counterexample(2, 35)
    one, two = _entries([first, second])
    assert _steps_in(one) == list(range(30)) and "trace (steps 1 to 30 of 30)" in one
    assert _named_steps(two, first) == list(range(30)) and _steps_in(two) == list(range(30, 35))


@pytest.mark.parametrize("lengths", [(60, 55), (60, 70), (47, 41), (100, 90), (45, 45), (81, 41)])
def test_no_step_of_a_long_trace_is_lost(lengths):
    window = DEFAULT_LIMITS.max_trace_steps
    first, second = (_counterexample(number, steps) for number, steps in enumerate(lengths, start=1))
    second.trace[-1] = TraceStep(kind="failure", text="FAILURE")
    one, two = _entries([first, second])
    named = _named_steps(two, first)
    assert set(named) <= set(_steps_in(one)) and set(named).isdisjoint(_steps_in(two))
    assert sorted([*named, *_steps_in(two)]) == list(range(max(0, lengths[1] - window), lengths[1] - 1)) and "FAILURE" in two


@pytest.mark.parametrize("changed", [{"text": "x = 999"}, {"location": Location(file=SOURCE, line=7)}, {"kind": "output"}])
def test_steps_are_named_only_up_to_the_first_difference(changed):
    first, second = _counterexample(1, 20), _counterexample(2, 20)
    second.trace[12] = second.trace[12].model_copy(update=changed)
    two = _entries([first, second])[1]
    assert _named_steps(two, first) == list(range(12)) and two.count("\n    [") == 8


def test_a_trace_that_refers_back_is_never_the_target_of_a_reference():
    fork = [TraceStep(kind="assignment", text=f"y = {step}") for step in range(100, 110)]
    first, second, third = _counterexample(1, 10), _counterexample(2, 10), _counterexample(3, 10)
    second.trace.extend(fork)
    third.trace.extend(fork[:5])
    last = _entries([first, second, third])[2]
    assert _named_steps(last, first) == list(range(10)) and _steps_in(last) == list(range(100, 105))


def test_two_inductive_reasons_keep_both_explanations_and_a_repeated_one_is_named():
    reasons = (Reason.INDUCTIVE_STEP_FAILED, Reason.SUSPECTED_NON_TERMINATION, Reason.SUSPECTED_NON_TERMINATION)
    failures = [
        unproved_failure({"property": f"f.{number}", "description": f"d{number}"}, reason, None)
        for number, reason in enumerate(reasons)
    ]
    text = render_failures(failures)
    assert len({failure.explanation for failure in failures}) == 2
    assert all(text.count(failure.explanation) == 1 for failure in failures)
    assert f"explanation: the same as for {failures[1].id} above in this list" in text.split("- id: ")[3]


def test_a_short_text_is_repeated_rather_than_referred_to():
    text = render_failures([_counterexample(1, explanation="short"), _counterexample(2, explanation="short")])
    assert text.count("inputs: n=1") == 2 and text.count("explanation: short") == 2


def test_the_last_attempt_names_a_finding_once_and_keeps_those_it_does_not_print():
    failures = [_counterexample(number) for number in range(1, MAX_ATTEMPT_FAILURES + 2)]
    attempt = AttemptFeedback(round=1, diff="+x\n", errors=[_diagnostic(failure) for failure in failures], failures=failures)
    text = render_attempt(attempt, 2)
    assert text.count("- [cbmc]") == 1 and f"assertion number {MAX_ATTEMPT_FAILURES + 1} [" in text
    assert "new errors" not in render_attempt(replace(attempt, errors=attempt.errors[:1]), 2)


def test_a_reference_in_the_last_attempt_means_its_own_list_not_the_same_id_before_it(spec):
    def inputs(first: int) -> list[CounterexampleInput]:
        return [CounterexampleInput(name=f"param value_{n}", value=str(first * n)) for n in range(1, 4)]

    current = _counterexample(1, 6, inputs=inputs(1))
    changed = _counterexample(1, 9, inputs=inputs(100))
    attempt = AttemptFeedback(round=1, diff="+x\n", failures=[changed, _counterexample(2, 9, inputs=inputs(100))])
    prompt = build_repair_prompt(_request(spec, round=2, failures=[current], last_attempt=attempt)).user
    assert prompt.count(f"- id: {current.id}\n") == 2
    assert prompt.count(f"the same as for {current.id} above in this list") == 2
    assert prompt.count(f"the same as for {current.id}") == 2
