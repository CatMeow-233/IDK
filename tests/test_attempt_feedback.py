from __future__ import annotations

from dataclasses import replace

from inductive_repair_support import (
    DECREASES_FAILURE,
    STEP_FAILURE,
    WP_FAILURES,
    inductive_stage,
    unproved,
    verification,
    wp_stage,
)

from leanc.foundation.models import (
    CounterexampleInput,
    Diagnostic,
    FailureReport,
    Location,
    PolicyDecision,
    PolicyViolation,
    RepairRound,
    StageResult,
    TraceStep,
)
from leanc.foundation.status import Outcome, Status
from leanc.llm.prompts import DEFAULT_LIMITS, render_history
from leanc.llm.prompts.rendering import (
    MAX_ATTEMPT_FAILURES,
    MAX_ATTEMPT_VIOLATIONS,
    NOTHING_NEW,
    render_attempt,
)
from leanc.pipeline.attempt_feedback import MAX_HISTORY_ITEMS, attempt_feedback, history_entry, proof_feedback

DIFF = "--- a/src/a.c\n+++ b/src/a.c\n@@ -1 +1 @@\n-int a;\n+int b;\n"
LEAN_REASON = "reason: the proof constant is not defined (lean/Proofs.lean: does not compile (1 error(s), first: omega))"
THEOREMS = ("bounds", "identity", "monotone")
ROUND = RepairRound(round=2, provider="test")


def _counterexample(name: str, value: str = "1", traced: bool = True) -> FailureReport:
    return FailureReport(
        id=f"cbmc:{name}",
        kind="counterexample",
        tool="cbmc",
        property_id=name,
        description=f"assertion {name}",
        inputs=[CounterexampleInput(name="n", value=value)],
        trace=[TraceStep(kind="assign", text=f"n = {value}")] if traced else [],
    )


def _failed_check(check: str) -> FailureReport:
    return FailureReport(
        id="sanitizer:all:test-oracle:exit-code",
        kind="test-oracle",
        tool="test-oracle",
        property_id="exit-code",
        description="test case 'all': exit code 1, expected 0",
        explanation=f"last stderr lines: FAILED: {check}",
    )


def _at_line(finding: FailureReport | Diagnostic, line: int) -> FailureReport | Diagnostic:
    return finding.model_copy(update={"location": Location(file="src/a.c", line=line)})


def _lean_failure(theorem: str) -> FailureReport:
    description = f"Lean theorem '{theorem}' is not proved by {theorem}_proof\n{LEAN_REASON}"
    return FailureReport(
        id=f"lean:unproved:{theorem}", kind="unproved", tool="lean", property_id=theorem, description=description
    )


def _lean(*failures: FailureReport) -> StageResult:
    return StageResult(stage="lean", outcome=Outcome.INCONCLUSIVE, failures=list(failures))


def test_the_attempt_shows_only_what_the_best_result_does_not_show():
    old, moved, new = _counterexample("old"), _counterexample("moved"), _counterexample("new", traced=False)
    best = verification(cbmc=Outcome.FAIL, cbmc_failures=[old, moved])
    attempt = verification(cbmc=Outcome.FAIL, cbmc_failures=[new, old, _counterexample("moved", value="7")])
    feedback = attempt_feedback(ROUND, DIFF, best, attempt)
    assert [(f.property_id, f.inputs[0].value) for f in feedback.failures] == [("moved", "7"), ("new", "1")]


def test_nothing_new_is_said_only_when_every_finding_is_the_same():
    same = verification(cbmc=Outcome.FAIL, cbmc_failures=[_failed_check("push"), _counterexample("old")])
    same.stages[1].diagnostics = [Diagnostic(tool="clang", severity="error", message="expected ';'")]
    assert NOTHING_NEW in render_attempt(attempt_feedback(ROUND, DIFF, same, same), ROUND.round + 1)


def test_another_failed_check_with_the_same_exit_code_is_shown():
    best, attempt = (verification(cbmc=Outcome.FAIL, cbmc_failures=[_failed_check(c)]) for c in ("push", "pop"))
    text = render_attempt(attempt_feedback(ROUND, DIFF, best, attempt), ROUND.round + 1)
    assert "FAILED: pop" in text and NOTHING_NEW not in text


def test_a_failure_is_new_when_its_reason_changed_but_not_when_only_its_hint_did():
    old = _lean_failure("bounds")
    other_reason = old.model_copy(update={"description": old.description.replace(LEAN_REASON, "reason: uses sorry")})
    other_hint = old.model_copy(update={"explanation": "another hint"})
    for failure, new in ((other_reason, [other_reason]), (other_hint, [])):
        assert attempt_feedback(ROUND, DIFF, verification(_lean(old)), verification(_lean(failure))).failures == new


def test_a_finding_at_another_place_is_shown_after_the_new_ones():
    old, new = _counterexample("old"), _counterexample("new", traced=False)
    best = verification(cbmc=Outcome.FAIL, cbmc_failures=[_at_line(old, 11)])
    attempt = verification(cbmc=Outcome.FAIL, cbmc_failures=[_at_line(old, 51), _at_line(new, 60)])
    known, unknown = (Diagnostic(tool="clang", severity="error", message=text) for text in ("expected ';'", "unknown"))
    best.stages[1].diagnostics = [_at_line(known, 11)]
    attempt.stages[1].diagnostics = [_at_line(known, 51), _at_line(known, 11), _at_line(unknown, 12)]
    feedback = attempt_feedback(ROUND, DIFF, best, attempt)
    assert feedback.failures == [_at_line(new, 60), _at_line(old, 51)]
    assert feedback.errors == [_at_line(unknown, 12), _at_line(known, 51)]


def test_a_repeated_failure_is_shown_when_it_occurs_more_often():
    twice = [_counterexample("old"), _counterexample("old")]
    best = verification(cbmc=Outcome.FAIL, cbmc_failures=twice[:1])
    attempt = verification(cbmc=Outcome.FAIL, cbmc_failures=twice)
    assert len(attempt_feedback(ROUND, DIFF, best, attempt).failures) == 1


def test_the_attempt_shows_new_errors_and_the_summary_of_every_gate_that_ran_without_a_verdict():
    stopped = "Frama-C failed: unexpected token 'loop'"
    known, new = (Diagnostic(tool="clang", severity="error", message=text) for text in ("known", "new"))
    warning = Diagnostic(tool="clang", severity="warning", message="unused")
    best = verification(wp_stage(Outcome.INCONCLUSIVE))
    best.stages[1].diagnostics = [known]
    not_run = StageResult(stage="lean", outcome=Outcome.SKIPPED, summary="skipped: compilation did not succeed")
    failed = StageResult(stage="wp", outcome=Outcome.ERROR, summary=stopped)
    attempt = verification(failed, not_run, cbmc=Outcome.TIMEOUT)
    attempt.stages[1].diagnostics = [known, warning, new]
    feedback = attempt_feedback(ROUND, DIFF, best, attempt)
    assert feedback.errors == [new]
    assert feedback.gates_without_verdict == ["cbmc TIMEOUT: ", f"wp ERROR: {stopped}"]
    assert f"- wp ERROR: {stopped}" in render_attempt(feedback, ROUND.round + 1)
    assert NOTHING_NEW not in render_attempt(replace(feedback, errors=[]), ROUND.round + 1)


def test_a_judged_proof_gate_is_shown_through_its_failures():
    attempt = verification(wp_stage(Outcome.INCONCLUSIVE))
    feedback = attempt_feedback(ROUND, DIFF, verification(wp_stage(Outcome.INCONCLUSIVE, [])), attempt)
    assert feedback.gates_without_verdict == [] and feedback.failures == list(WP_FAILURES)


def test_a_lean_file_that_does_not_compile_is_one_entry_that_names_every_theorem():
    other = unproved("sorry_left", "not proved\nreason: uses sorry", tool="lean")
    attempt = verification(_lean(*map(_lean_failure, THEOREMS), other))
    first, second = attempt_feedback(ROUND, DIFF, verification(_lean()), attempt).failures
    assert first.description == f"{_lean_failure('bounds').description}\nthe same reason holds for: identity, monotone"
    assert second == other


def test_failures_of_other_tools_with_the_same_second_line_stay_apart():
    failures = [_counterexample(name).model_copy(update={"description": f"{name}\nin f()"}) for name in ("first", "second")]
    attempt = verification(cbmc=Outcome.FAIL, cbmc_failures=failures)
    assert attempt_feedback(ROUND, DIFF, verification(), attempt).failures == failures


def test_a_candidate_rejected_by_policy_shows_its_diff_and_violations_only():
    decision = PolicyDecision(allowed=False, violations=[PolicyViolation(rule="ASSERT_REMOVED", message="one less")])
    record = ROUND.model_copy(update={"policy": decision})
    text = render_attempt(attempt_feedback(record, DIFF, verification(), None), ROUND.round + 1)
    assert "round 2 (NOT accepted" in text and DIFF in text and "- ASSERT_REMOVED: one less" in text
    assert "gates that" not in text and "failures" not in text and "later round" not in text


def test_the_attempt_section_is_bounded_and_says_what_it_leaves_out():
    violations = [PolicyViolation(rule="CPROVER_BUILTIN", message=str(n)) for n in range(MAX_ATTEMPT_VIOLATIONS + 2)]
    rejected = ROUND.model_copy(update={"policy": PolicyDecision(allowed=False, violations=violations)})
    assert "2 more violation(s) omitted" in render_attempt(attempt_feedback(rejected, DIFF, verification(), None), 3)
    many = [_counterexample(f"p{number}") for number in range(MAX_ATTEMPT_FAILURES + 3)]
    attempt = verification(cbmc=Outcome.FAIL, cbmc_failures=many)
    text = render_attempt(attempt_feedback(ROUND, DIFF + "+x\n" * 20_000, verification(), attempt), ROUND.round + 3)
    assert text.count("- id: ") == MAX_ATTEMPT_FAILURES and "3 more failure(s) omitted" in text
    assert "[diff truncated:" in text and "The later round(s) 3, 4 gave no other candidate" in text


def test_a_history_entry_keeps_its_note_and_counts_what_it_leaves_out():
    codes = proof_feedback(verification(inductive_stage(Outcome.INCONCLUSIVE, [STEP_FAILURE, DECREASES_FAILURE])))
    keys = [f"cbmc:unproved:lower_bound.overflow@src/iset.c:lower_bound [{'overflow ' * 30}{n}]" for n in range(20)]
    record = RepairRound(
        round=1,
        provider="test",
        status_after=Status.UNKNOWN,
        reverted=True,
        note=f"reverted: UNKNOWN is not an improvement over UNKNOWN{codes}",
        root_cause="the loop has no contract " * 40,
        fixed_failures=keys,
        introduced_failures=keys,
    )
    entry = history_entry(record)
    left_out = f"... {len(keys) - MAX_HISTORY_ITEMS} more"
    assert entry["fixed"][-1] == entry["introduced"][-1] == left_out
    assert "policy_violations" not in entry and "files_changed" not in entry
    text = render_history([entry], DEFAULT_LIMITS)
    assert record.note in text and text.index('"introduced"') < text.index('"fixed"')
