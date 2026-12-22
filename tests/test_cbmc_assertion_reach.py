from __future__ import annotations

from pathlib import Path

import pytest
from cbmc_replay_support import fixture_messages, replaying_cbmc
from cbmc_support import _fake_tools, make_cbmc_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.assertion_reach import HarnessAssertion, HarnessUnit, judge_assertions
from leanc.backends.cbmc.coverage import UNDECIDED_GOAL, UNSATISFIED_GOAL
from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome, Status
from leanc.specs.loader import load_spec
from leanc.toolchain.context import make_context

HARNESS = "harness/safe_array_get_harness.c"
HEADER = "include/safe_array.h"
SOURCE = "src/safe_array.c"
LAST_CHECK = "    return 0;\n}\n"
MAIN = "int main(void)\n"
HEADER_END = "\n#endif\n"
UNREACHED = "on lines that no execution is shown to reach"
SOLVER_ERROR = {"messageText": "SAT checker ran out of memory", "messageType": "ERROR"}

DEAD_BRANCH = "    if (len > MAX_LEN) {\n        assert(out_cell == out_before + 1);\n    }\n"
DEAD_DEFAULT = "    switch (rc) {\n    case 0: case -1: case -2: break;\n    default: assert(out_cell == out_before);\n    }\n"
SAME_LINE_TWIN = "    if (len > MAX_LEN) assert(rc <= 0); else assert(rc <= 0);\n"
UNCALLED_HELPER = "void check_later(int rc)\n{\n    assert(rc == 0);\n}\n"
HIDDEN_HELPER = "static void check_hidden(int rc)\n{\n    __CPROVER_HIDE:;\n    assert(rc <= 0);\n}\n"
HEADER_CHECK = (
    "\n#ifdef __CPROVER__\n#include <assert.h>\n"
    "static inline void check_result(int rc, int seen) { if (rc == 77) assert(seen == 1); }\n#endif\n"
)
HEADER_REQUIRE = "\n#include <assert.h>\nstatic inline void require(int holds) { assert(holds); }\n"
CONSTANT_FALSE_FORMS = (
    "0", "false", '!"undocumented return code"', '0 && "undocumented return code"',
)
MEANT_UNREACHABLE = "    if (rc > 0) {{\n        {statement}\n    }}\n"
CONSTANT_FALSE_STATEMENTS = [
    *(f"assert({form});" for form in CONSTANT_FALSE_FORMS),
    *(f'__CPROVER_assert({form}, "undocumented \\"rc\\"");' for form in CONSTANT_FALSE_FORMS),
    '__CPROVER_assert(false,\n                         "undocumented "\n                         "return code");',
]


def _verified(example_copy, tmp_path: Path, edits: dict[str, list[tuple[str, str]]]) -> StageResult:
    root = example_copy("safe_array_get")
    for path, replacements in edits.items():
        text = (root / path).read_text()
        for old, new in replacements:
            assert old in text, old
            text = text.replace(old, new)
        (root / path).write_text(text)
    return run_cbmc(make_context(load_spec(root / "spec.yaml"), root, tmp_path / "reach-run"))


def _before_return(statements: str) -> dict[str, list[tuple[str, str]]]:
    return {HARNESS: [(LAST_CHECK, statements + LAST_CHECK)]}


def _assertion_statement(result: StageResult) -> str:
    (statement,) = [text for text in result.details["assumptions"] if text.startswith("assertions of ")]
    return statement


REFUSED = {
    "a branch the assumptions exclude": (_before_return(DEAD_BRANCH), "assertion out_cell == out_before + 1"),
    "a default no return value reaches": (_before_return(DEAD_DEFAULT), "assertion out_cell == out_before"),
    "one of two equal assertions of a line": (_before_return(SAME_LINE_TWIN), "assertion rc <= 0"),
    "a helper main never calls": ({HARNESS: [(MAIN, UNCALLED_HELPER + MAIN)]}, "assertion rc == 0"),
    "a function CBMC does not instrument": (
        {HARNESS: [(MAIN, HIDDEN_HELPER + MAIN), (LAST_CHECK, "    check_hidden(rc);\n" + LAST_CHECK)]}, "assertion rc <= 0",
    ),
    "a helper of a protected header": (
        {HEADER: [(HEADER_END, HEADER_CHECK + HEADER_END)], **_before_return("    check_result(rc, out_cell);\n")}, "assertion seen == 1",
    ),
}


@pytest.mark.parametrize("edits,description", REFUSED.values(), ids=REFUSED.keys())
def test_a_harness_assertion_no_execution_reaches_is_a_vacuous_harness(example_copy, tmp_path, needs_cbmc, edits, description):
    result = _verified(example_copy, tmp_path, edits)
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    assert f"1 harness assertion(s) {UNREACHED}" in result.summary and f"({description})" in result.summary
    assert result.details["vacuity"]["status"] == "vacuous"
    (failure,) = result.failures
    assert failure.kind == "vacuity" and description in failure.description
    assert result.details["vacuity"]["assertions"]["unreached"] == [failure.location.short()]


@pytest.mark.parametrize("statement", CONSTANT_FALSE_STATEMENTS)
def test_a_constant_false_assertion_marks_a_line_meant_to_be_unreachable(example_copy, tmp_path, needs_cbmc, statement):
    result = _verified(example_copy, tmp_path, _before_return(MEANT_UNREACHABLE.format(statement=statement)))
    assert result.outcome is Outcome.PASS, result.summary
    (place,) = result.details["vacuity"]["assertions"]["meant_unreachable"]
    assert f"1 constant-false assertion(s) ({place}) mark lines that no execution reaches" in _assertion_statement(result)


def test_a_constant_false_assertion_that_is_reached_stays_a_counterexample(example_copy, tmp_path, needs_cbmc):
    result = _verified(example_copy, tmp_path, _before_return('    if (rc < 0) __CPROVER_assert(0, "error path");\n'))
    assert result.outcome is Outcome.FAIL, result.summary


def test_the_statement_counts_reached_lines_and_names_the_implication_gap(example_copy, tmp_path, needs_cbmc):
    implication = "    assert(!(len > MAX_LEN) ||\n           out_cell == out_before + 1);\n"
    result = _verified(example_copy, tmp_path, _before_return(implication))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["vacuity"]["assertions"] == {"reached": 8, "meant_unreachable": [], "unreached": []}
    assert _assertion_statement(result) == (
        f"assertions of {HARNESS}: 8 line(s) are each reached by at least one execution; whether the "
        "premise of an implication inside an assertion ever holds is not checked"
    )


def test_a_header_assertion_only_editable_code_uses_is_no_harness_assertion(example_copy, tmp_path, needs_cbmc):
    dead_use = [("    *out = arr[idx];\n", "    if (idx > 100)\n        require(len > 100);\n    *out = arr[idx];\n")]
    result = _verified(example_copy, tmp_path, {HEADER: [(HEADER_END, HEADER_REQUIRE + HEADER_END)], SOURCE: dead_use})
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["vacuity"]["assertions"]["reached"] == 7


def test_a_harness_without_assertions_says_so(tmp_path, needs_cbmc):
    ctx = make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get")
    harness = ctx.snapshot_dir / "harness/h.c"
    kept = [line for line in harness.read_text().splitlines(keepends=True) if "assert(" not in line]
    harness.write_text("".join(kept))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    assert _assertion_statement(result) == (
        "assertions of harness/h.c: none is reached by an execution, so only the property classes above were checked"
    )


def test_an_assertion_the_solver_did_not_decide_is_an_error(tmp_path, silent_gcc):
    ctx = make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get")
    vacuity = fixture_messages("arr_get_ok.vacuity.json")
    (goals,) = [message["goals"] for message in vacuity if "goals" in message]
    assertion = next(goal for goal in goals if goal["description"].startswith("assertion "))
    assertion["status"] = UNSATISFIED_GOAL
    _fake_tools(ctx, cbmc=replaying_cbmc(tmp_path / "fake", fixture_messages("arr_get_ok.verify.json"), [*vacuity, SOLVER_ERROR]))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert "could not decide whether an execution reaches the harness assertion(s) harness/h.c:" in result.summary
    assert "SAT checker ran out of memory" in result.summary


def _result(file: str, line: int, function: str, status: str) -> dict:
    location = {"file": file, "line": str(line), "function": function}
    return {"property": f"{function}.assertion.1", "description": "assertion x", "status": status, "sourceLocation": location}


def test_an_assertion_without_a_goal_is_unreached_and_one_copy_of_a_header_assertion_suffices():
    unit = HarnessUnit("harness/h.c", frozenset({"include/a.h"}), frozenset({"main", "check"}), "")
    listed = [
        _result("harness/h.c", 3, "main", PROPERTY_HOLDS),
        _result("harness/h.c", 4, "main", PROPERTY_HOLDS),
        _result("include/a.h", 5, "check", PROPERTY_HOLDS),
        _result("include/a.h", 5, "check$link1", PROPERTY_HOLDS),
        _result("include/a.h", 9, "editable_only", PROPERTY_HOLDS),
        _result("src/a.c", 6, "main", PROPERTY_HOLDS),
    ]
    covered = [
        _result("harness/h.c", 4, "main", UNDECIDED_GOAL),
        _result("include/a.h", 5, "check", PROPERTY_HOLDS),
        _result("include/a.h", 5, "check$link1", PROPERTY_VIOLATED),
    ]
    reach = judge_assertions(listed, covered, unit)
    assert reach.unreached == (HarnessAssertion("harness/h.c", 3, "assertion x"),)
    assert reach.undecided == (HarnessAssertion("harness/h.c", 4, "assertion x"),)
    assert reach.reached == (HarnessAssertion("include/a.h", 5, "assertion x"),)
