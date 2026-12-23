from __future__ import annotations

import json
from pathlib import Path

import pytest
from cbmc_replay_support import fixture_messages, replaying_cbmc
from cbmc_support import _fake_tools, make_cbmc_project, rewrite_protected

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.assertion_reach import HarnessAssertion, judge_assertions
from leanc.backends.cbmc.assumptions import CONSTANT_FALSE_LIMIT, MAX_LISTED_PLACES, UNREFERENCED_STATIC_LIMIT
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
LISTED_ERROR = '[{"messageType": "ERROR", "messageText": "broken"}, {"properties": []}]'
SOLVER_ERROR = {"messageText": "SAT checker ran out of memory", "messageType": "ERROR"}

DEAD_BRANCH = "    if (len > MAX_LEN) {\n        assert(out_cell == out_before + 1);\n    }\n"
DEAD_DEFAULT = "    switch (rc) {\n    case 0: case -1: case -2: break;\n    default: assert(out_cell == out_before);\n    }\n"
SAME_LINE_TWIN = "    if (len > MAX_LEN) assert(rc <= 0); else assert(rc <= 0);\n"
SAME_LINE_PAIR = "    assert(rc <= 0); assert(rc >= -2);\n"
UNCALLED_HELPER = "void check_later(int rc)\n{\n    assert(rc == 0);\n}\n"
HIDDEN_HELPER = "static void check_hidden(int rc)\n{\n    __CPROVER_HIDE:;\n    assert(rc <= 0);\n}\n"
HEADER_CHECK = (
    "\n#ifdef __CPROVER__\n#include <assert.h>\n"
    "static inline void check_result(int rc, int seen) { if (rc == 77) assert(seen == 1); }\n#endif\n"
)
HEADER_REQUIRE = "\n#include <assert.h>\nstatic inline void require(int holds) { assert(holds); }\n"
CONSTANT_FALSE_FORMS = (
    "0", "(0)", "false", "!1", '!"text"', '0 && "text"', '0 && "one" " two"', '"text" && 0', '((void)"text", 0)', "(_Bool)0",
)
CONSTANT_FALSE_STATEMENTS = (
    *(f"assert({form});" for form in CONSTANT_FALSE_FORMS),
    *(f'__CPROVER_assert({form}, "undocumented \\"rc\\"\\n");' for form in CONSTANT_FALSE_FORMS),
    '__CPROVER_assert(false,\n                         "undocumented "\n                         "return code");',
)
MEANT_UNREACHABLE = "    if (rc > 0) {\n" + "\n".join(CONSTANT_FALSE_STATEMENTS) + "\n    }\n"
REQUIRE_MACRO = "#define require(c) do { if (!(c)) __CPROVER_assert(0, #c); } while (0)\n"
UNREFERENCED_HELPER = "static void check_later(int rc)\n{\n    assert(rc == 77);\n}\n"
USE_MALLOC = "    int *copy = malloc(sizeof *copy);\n    if (copy != NULL) {\n        *copy = rc;\n        assert(*copy <= 0);\n    }\n"
ELSEWHERE = "spec-checks.h"
FIRST_CHECK_THERE = "static void check_first(size_t len, int rc) { if (len > MAX_LEN) assert(rc <= 0); }\n"
SECOND_CHECK_THERE = "static void check_second(size_t len, int rc) { if (len <= MAX_LEN) assert(rc <= 0); }\n"
CALL_FIRST = "    check_first(len, rc);\n"
CALL_BOTH = CALL_FIRST + "    check_second(len, rc);\n"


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


def _placed(file: str, *helpers: str) -> list[tuple[str, str]]:
    relocated = "".join(f'#line 1 "{file}"\n{helper}' for helper in helpers)
    return [(MAIN, f'{relocated}#line 12 "{HARNESS}"\n{MAIN}')]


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
    "a message that reads like a constant-false assertion": (
        _before_return('    if (len > MAX_LEN) __CPROVER_assert(rc == 77, "assertion 0");\n'), "assertion 0",
    ),
    "a real condition beside a constant-false one": (
        _before_return('    if (rc > 0) { __CPROVER_assert(0, "m"); __CPROVER_assert(rc == 7, "m"); }\n'), "m",
    ),
    "a CBMC precondition": (_before_return('    if (len > MAX_LEN) __CPROVER_precondition(rc == 77, "m");\n'), "m"),
    **{
        f"a helper placed in {file!r}": (
            {HARNESS: [*_placed(file, FIRST_CHECK_THERE), (LAST_CHECK, CALL_FIRST + LAST_CHECK)]}, "assertion rc <= 0",
        )
        for file in (ELSEWHERE, SOURCE, "")
    },
    "one of two helpers placed on the same line": (
        {HARNESS: [*_placed(ELSEWHERE, FIRST_CHECK_THERE, SECOND_CHECK_THERE), (LAST_CHECK, CALL_BOTH + LAST_CHECK)]}, "assertion rc <= 0",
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


def test_constant_false_assertions_are_exempt_and_named(example_copy, tmp_path, needs_cbmc):
    result = _verified(example_copy, tmp_path, _before_return(MEANT_UNREACHABLE))
    assert result.outcome is Outcome.PASS, result.summary
    places = result.details["vacuity"]["assertions"]["constant_false"]
    assert len(places) == len(CONSTANT_FALSE_STATEMENTS)
    statement = _assertion_statement(result)
    assert f"{len(places)} with a constant-false condition ({places[0]}, " in statement
    assert f"(+{len(places) - MAX_LISTED_PLACES} more)): {CONSTANT_FALSE_LIMIT}" in statement


def test_checks_through_a_failing_branch_are_not_said_to_be_checked(example_copy, tmp_path, needs_cbmc):
    edits = {HARNESS: [("    assert(", "    require("), (MAIN, REQUIRE_MACRO + MAIN)]}
    result = _verified(example_copy, tmp_path, edits)
    assert result.outcome is Outcome.PASS, result.summary
    statement = _assertion_statement(result)
    assert statement.startswith(f"assertions of {HARNESS}: none is reached by an execution; 7 with a constant-false condition (")
    assert CONSTANT_FALSE_LIMIT in statement and "only the property classes" not in statement


def test_an_unreferenced_static_helper_is_no_part_of_the_program_and_the_statement_says_so(example_copy, tmp_path, needs_cbmc):
    result = _verified(example_copy, tmp_path, {HARNESS: [(MAIN, UNREFERENCED_HELPER + MAIN)]})
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["vacuity"]["assertions"]["reached"] == 7
    assert UNREFERENCED_STATIC_LIMIT in _assertion_statement(result)


def test_a_constant_false_assertion_that_is_reached_stays_a_counterexample(example_copy, tmp_path, needs_cbmc):
    result = _verified(example_copy, tmp_path, _before_return('    if (rc < 0) __CPROVER_assert(0, "error path");\n'))
    assert result.outcome is Outcome.FAIL, result.summary


def test_the_statement_counts_reached_assertions_and_names_the_implication_gap(example_copy, tmp_path, needs_cbmc):
    implication = "    assert(!(len > MAX_LEN) ||\n           out_cell == out_before + 1);\n"
    result = _verified(example_copy, tmp_path, _before_return(implication + SAME_LINE_PAIR + USE_MALLOC))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["vacuity"]["assertions"] == {"reached": 11, "constant_false": [], "unreached": []}
    assert _assertion_statement(result) == (
        f"assertions of {HARNESS}: 11 are each reached by at least one execution; whether the premise of an implication "
        "inside an assertion ever holds is not checked; assertions in a static function that nothing refers to are not counted"
    )


def test_a_header_assertion_only_editable_code_uses_is_no_harness_assertion(example_copy, tmp_path, needs_cbmc):
    dead_use = [("    *out = arr[idx];\n", "    if (idx > 100)\n        require(len > 100);\n    *out = arr[idx];\n")]
    result = _verified(example_copy, tmp_path, {HEADER: [(HEADER_END, HEADER_REQUIRE + HEADER_END)], SOURCE: dead_use})
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["vacuity"]["assertions"]["reached"] == 7


def test_a_harness_without_assertions_says_so(tmp_path, needs_cbmc):
    ctx = make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get")
    lines = (ctx.snapshot_dir / "harness/h.c").read_text().splitlines(keepends=True)
    rewrite_protected(ctx, "harness/h.c", "".join(line for line in lines if "assert(" not in line))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    assert _assertion_statement(result) == (
        "assertions of harness/h.c: none is reached by an execution, so only the property classes above were checked; "
        "assertions in a static function that nothing refers to are not counted"
    )


def _replayed(tmp_path: Path, vacuity: list[dict], list_assertions: str) -> StageResult:
    ctx = make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get")
    verify = fixture_messages("arr_get_ok.verify.json")
    _fake_tools(ctx, cbmc=replaying_cbmc(tmp_path / "fake", verify, vacuity, list_assertions))
    return run_cbmc(ctx)


def test_an_assertion_the_solver_did_not_decide_is_an_error(tmp_path, silent_gcc):
    vacuity = fixture_messages("arr_get_ok.vacuity.json")
    (goals,) = [message["goals"] for message in vacuity if "goals" in message]
    assertion = next(goal for goal in goals if goal["description"].startswith("assertion "))
    listing = tmp_path / "fake" / "listed.json"
    listing.parent.mkdir()
    listing.write_text(json.dumps([{"properties": [{**assertion, "expression": "rc == 0"}]}]))
    assertion["status"] = UNSATISFIED_GOAL
    result = _replayed(tmp_path, [*vacuity, SOLVER_ERROR], f"cat {listing}")
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert "could not decide whether an execution reaches the harness assertion(s) harness/h.c:" in result.summary
    assert "SAT checker ran out of memory" in result.summary


@pytest.mark.parametrize(
    "list_assertions,reason",
    [
        ("exit 6", "failed with exit code 6"),
        ("echo nope", "is not valid JSON"),
        ("echo '[]'", "expected one properties list, found 0"),
        ("""echo '[{"properties": {}}]'""", "expected one properties list, found 1"),
        (f"echo '{LISTED_ERROR}'", "run reported errors: ['broken']"),
        ("""echo '[{"properties": [3]}]'""", "listed a property that is no JSON object"),
    ],
)
def test_without_the_list_of_harness_assertions_there_is_no_verdict(tmp_path, silent_gcc, list_assertions, reason):
    result = _replayed(tmp_path, fixture_messages("arr_get_ok.vacuity.json"), list_assertions)
    assert result.outcome is Outcome.ERROR, result.summary
    assert reason in result.summary


def _entry(line: int, status: str = "", expression: str = "x", file: str = "harness/h.c") -> dict:
    location = {"file": file, "line": str(line), "function": "main"}
    return {"description": "assertion x", "status": status, "expression": expression, "sourceLocation": location}


def _item(line: int, file: str = "harness/h.c") -> HarnessAssertion:
    return HarnessAssertion(file, line, "assertion x")


def test_every_copy_the_harness_lists_needs_a_reached_goal():
    assertions = [_entry(3), _entry(4), _entry(5), _entry(5), _entry(7), _entry(7), _entry(9, file="include/a.h")]
    covered = [
        _entry(4, UNDECIDED_GOAL),
        _entry(5, PROPERTY_VIOLATED),
        _entry(5, PROPERTY_HOLDS),
        _entry(7, PROPERTY_VIOLATED),
        _entry(7, PROPERTY_VIOLATED),
        _entry(9, PROPERTY_HOLDS, file="include/a.h"),
        _entry(9, PROPERTY_VIOLATED, file="include/a.h"),
    ]
    reach = judge_assertions(assertions, covered)
    assert reach.unreached == (_item(3), _item(5)) and reach.undecided == (_item(4),)
    assert reach.reached == 4 and reach.constant_false == ()


@pytest.mark.parametrize("expression", ["c == 7", "0 != 0 || c != 0", "c > 9 && 0 != 0", '0 != 0 && f("text")', "1 != 0", "!(0 != 0)", ""])
def test_only_a_constant_false_condition_is_exempt(expression):
    assert judge_assertions([_entry(3, expression=expression)], []).unreached == (_item(3),)


def test_constant_false_copies_excuse_only_as_many_unreached_copies():
    false = _entry(3, expression="0 != 0")
    assert judge_assertions([false, _entry(3)], [_entry(3, PROPERTY_VIOLATED)]).constant_false == (_item(3),)
    assert judge_assertions([false, false], []).constant_false == (_item(3), _item(3))
    assert judge_assertions([false, _entry(3)], []).unreached == (_item(3),)
