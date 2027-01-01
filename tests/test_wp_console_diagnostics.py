from __future__ import annotations

import pytest
from wp_support import ADD_C, ADD_H, GOOD_CONTRACT, PASS_CONSOLE, PASSING, fake_framac, fake_goal, make_project

from leanc.backends.wp import run_wp
from leanc.backends.wp.console import parse_console
from leanc.backends.wp.failures import located_error_diagnostics
from leanc.foundation.models import VerificationResult
from leanc.foundation.status import Outcome, Status
from leanc.llm.prompts import render_diagnostics
from leanc.reports.markdown.evidence_sections import findings_section

MISSING_ASSIGNS = "[wp] src/impl.c:9: Warning: Missing assigns clause (assigns 'everything' instead)\n"
MISSING_DECREASES = (
    "[wp] src/impl.c:4: Warning: \n  Missing decreases clause on recursive function add, call must be unreachable\n"
)
ABORTED = "[kernel] Frama-C aborted: invalid user input.\n"
FAILED_CONSOLES = {
    "annotation syntax": (
        "[kernel:annot-error] src/impl.c:9: Failure: unexpected token 'loop'\n"
        "[kernel] User Error: warning annot-error treated as fatal error.\n",
        "annot-error", 9, "unexpected token 'loop'",
    ),
    "annotation typing": (
        "[kernel:annot-error] src/impl.c:3: Failure: \n  unbound logic function size_of. Ignoring code annotation\n"
        "[kernel] User Error: warning annot-error treated as fatal error.\n",
        "annot-error", 3, "unbound logic function size_of. Ignoring code annotation",
    ),
    "undeclared function": (
        "[kernel:typing:implicit-function-declaration] src/impl.c:5: Failure: \n"
        "  Calling undeclared function g. Old style K&R code?\n",
        "typing:implicit-function-declaration", 5, "Calling undeclared function g. Old style K&R code?",
    ),
    "typing": (
        "[kernel] src/impl.c:4: User Error: \n  Cannot find field a in type struct s\n",
        "kernel", 4, "Cannot find field a in type struct s",
    ),
    "annotation that precedes no loop": (
        "[kernel] src/impl.c:5: \n  syntax error:\n  Location: \"src/impl.c\", line 5, before or at token: return\n",
        "kernel", 5, "syntax error: Location: \"src/impl.c\", line 5, before or at token: return",
    ),
}
BROKEN_ANNOTATION = ADD_C.replace(
    "    return a + b;", "    /*@ assert a <= 1000\n        && b <= 1000 */\n    return a + b;"
)


def _report_and_prompt(res) -> tuple[str, str]:
    result = VerificationResult(run_id="r1", status=res.status or Status.UNKNOWN, stages=[res])
    return "\n".join(findings_section(result)), render_diagnostics(res.diagnostics)


@pytest.mark.parametrize(("console", "rule", "line", "message"), FAILED_CONSOLES.values(), ids=FAILED_CONSOLES)
def test_a_located_error_of_frama_c_is_a_diagnostic(fake_framac, console, rule, line, message):
    res = run_wp(fake_framac(PASSING, console + ABORTED, exit_code=1))
    assert res.outcome is Outcome.ERROR and f"src/impl.c:{line}: {message}" in res.summary
    assert res.summary.count(message) == 1 and "Frama-C aborted" in res.summary
    (diagnostic,) = res.diagnostics
    assert (diagnostic.severity, diagnostic.rule_id, diagnostic.message) == ("error", rule, message)
    assert (diagnostic.location.file, diagnostic.location.line) == ("src/impl.c", line)
    report, prompt = _report_and_prompt(res)
    assert f"src/impl.c:{line}" in report and f"src/impl.c:{line}: {message}" in prompt


def test_other_located_messages_are_no_errors():
    console = parse_console(MISSING_ASSIGNS + "[kernel] src/impl.c:4: Warning: \n  syntax of an old style\n" + ABORTED)
    assert located_error_diagnostics(console.messages) == []


def test_missing_clauses_are_reported_once_beside_the_open_goals(fake_framac):
    open_goal = [fake_goal("ensures", passed=False, verdict="timeout"), *PASSING[1:]]
    console = MISSING_DECREASES + MISSING_ASSIGNS * 2 + PASS_CONSOLE.replace("6 / 6", "5 / 6")
    res = run_wp(fake_framac(open_goal, console))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    missing = [d for d in res.diagnostics if d.rule_id == "missing-clause"]
    assert [(d.severity, d.location.line) for d in missing] == [("warning", 4), ("warning", 9)]
    report, prompt = _report_and_prompt(res)
    for text in ("Missing decreases clause on recursive function add", "Missing assigns clause (assigns 'everything' instead)"):
        assert text in report and text in prompt


@pytest.mark.parametrize(("verdict", "is_advised"), [("timeout", True), ("unknown", False)])
def test_a_goal_that_reached_the_time_limit_names_what_the_spec_can_change(fake_framac, verdict, is_advised):
    goals = [fake_goal("ensures", passed=False, verdict=verdict), *PASSING[1:]]
    res = run_wp(fake_framac(goals, PASS_CONSOLE.replace("6 / 6", "5 / 6")))
    (failure,) = res.failures
    assert ("cvc5 in wp.provers, raise wp.prover_timeout_s" in failure.explanation) is is_advised


def test_a_proof_with_a_missing_clause_reports_no_finding(fake_framac):
    res = run_wp(fake_framac(PASSING, MISSING_ASSIGNS + PASS_CONSOLE))
    assert res.outcome is Outcome.PASS and not res.diagnostics
    assert res.details["warnings"] == [MISSING_ASSIGNS.strip()]


def test_a_broken_annotation_is_named_with_file_and_line(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=BROKEN_ANNOTATION))
    assert res.outcome is Outcome.ERROR and res.status is Status.TOOL_ERROR, res.summary
    (diagnostic,) = res.diagnostics
    assert diagnostic.rule_id == "annot-error" and diagnostic.location.file == "src/impl.c"
    assert diagnostic.location.line in (5, 6) and diagnostic.location.short() in res.summary
