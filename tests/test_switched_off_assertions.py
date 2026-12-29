from __future__ import annotations

import pytest
from inductive_build_support import RETURN_ONLY, SCANNED, TALLY, TALLY_HEADER, scanned_inductively
from native_replay_support import HEADER, SIMPLE, replay_project

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.harness_assertions import HARNESS_ASSERTIONS_RULE_ID
from leanc.backends.switched_assertions import CHECKED, SWITCHED_OFF, Line, switched_off_assertion
from leanc.foundation.models import Location
from leanc.foundation.status import Outcome

OWN, HELPERS, OF_THE_SYSTEM = "tests/t.c", "include/check.h", "/usr/include/x.h"
OFF, ON = f"{SWITCHED_OFF}(got == want);", f"{CHECKED}(got == want);"
CALLS = "int main(void) { expect(half(8), 4); return 0; }"
HELPER = f"static inline void expect(int got, int want) {{ {OFF} }}"
REACHED = {
    "a call": (HELPER, CALLS),
    "a brace of its own line": (f"static inline void\nexpect(int got,\n       int want)\n{{\n    {OFF}\n}}", CALLS),
    "an attribute in front": (f"__attribute__((unused)) static void expect(int got, int want) {{ if (got) {{ {OFF} }} }}", CALLS),
    "a call through another helper": (f"static void same(int got, int want) {{ {OFF} }}\nstatic void expect(int a, int b) {{ same(a, b); }}", CALLS),
    "a call in front of the definition": (f"void same(int, int);\nvoid expect(int a, int b) {{ same(a, b); }}\nvoid same(int got, int want) {{ {OFF} }}", CALLS),
    "an address": (HELPER, "void (*check)(int, int) = expect;"),
    "a table of the header": (f"{HELPER}\nstatic void (*const checks[])(int, int) = {{expect}};", "int main(void) { checks[0](half(8), 4); return 0; }"),
    "a brace in a text": (f'static const char open[] = "{{";\n{HELPER}\nstatic const char closed = \'}}\';', CALLS),
    "a class": (f"namespace tests {{ struct checks {{ static void all(int got, int want) {{ {OFF} }} }}; }}", "int main() { tests::checks::all(1, 1); }"),
    "a second function on the line": (f"static void note(void) {{ }} {HELPER}", CALLS),
}
NOT_REACHED = {
    "a function that nothing uses": (HELPER, "int main(void) { return half(8) != 4; }"),
    "a function that only a function without a use calls": (f"{HELPER}\nstatic void all(void) {{ expect(1, 2); }}", "int main(void) { return half(8) != 4; }"),
    "a kept assertion": (HELPER.replace(OFF, ON), CALLS),
    "no assertion": ("static inline void expect(int got, int want) { if (got != want) abort(); }", CALLS),
}
CONFIGURED = "#define NDEBUG\n"
CHECK = "#include <assert.h>\nstatic inline void expect(int got, int want)\n{\n    assert(got == want);\n}\n"
WITH_THE_HELPER = SIMPLE.replace("assert(doubled == value + value);", "expect(doubled, value + value);")
WITH_A_RESULT = SIMPLE.replace("    assert(doubled == value + value);\n    return 0;", "    return doubled != value + value;")
WRONG_SOURCE = '#include "p.h"\nint twice(int value)\n{\n    return value == 7 ? 13 : value * 2;\n}\n'


def _lines(file: str, first: int, text: str) -> list[Line]:
    return [Line(file, number, line) for number, line in enumerate(text.split("\n"), first)]


def _found(header: str, own: str, file: str = HELPERS) -> str | None:
    return switched_off_assertion([*_lines(file, 1, header), *_lines(OWN, 1, own)], f"./{OWN}", "so it is")


@pytest.mark.parametrize("header, own", REACHED.values(), ids=REACHED)
def test_a_switched_off_assertion_of_a_header_counts_where_the_file_can_come_to_it(header, own):
    line = header[: header.index(SWITCHED_OFF)].count("\n") + 1
    found = _found(header, own)
    assert found is not None and f" {HELPERS}:{line} " in found and "so it is" in found
    assert _found(header, own, OF_THE_SYSTEM) is None


@pytest.mark.parametrize("header, own", NOT_REACHED.values(), ids=NOT_REACHED)
def test_an_assertion_that_the_file_cannot_come_to_or_that_is_kept_is_no_finding(header, own):
    assert _found(header, own) is None


def test_a_switched_off_assertion_of_the_file_itself_counts_in_every_function():
    assert f" {OWN}:2 " in (_found(HELPER, f"int main(void) {{ return 0; }}\nstatic void check(int got, int want) {{ {OFF} }}") or "")
    assert _found("#define CHECK(a, b) lean_c_no_assertion(a == b)", "int main(void) { return 0; }") is None


@pytest.mark.usefixtures("needs_toolchain")
def test_the_bounded_gate_does_not_pass_a_harness_whose_helper_checks_nothing(tmp_path):
    result = run_cbmc(replay_project(tmp_path / "off", WITH_THE_HELPER, WRONG_SOURCE, f"{HEADER}{CONFIGURED}{CHECK}"))
    assert result.outcome is Outcome.INCONCLUSIVE and " include/p.h:6 " in result.summary, result.summary
    [found] = [item for item in result.diagnostics if item.rule_id == HARNESS_ASSERTIONS_RULE_ID]
    assert found.location == Location(file="harness/h.c") and result.details[APPROVED_FILE_PROBLEMS] == [found.message]
    assert run_cbmc(replay_project(tmp_path / "wrong", WITH_THE_HELPER, WRONG_SOURCE, f"{HEADER}{CHECK}")).outcome is Outcome.FAIL
    right = run_cbmc(replay_project(tmp_path / "right", WITH_THE_HELPER, header=f"{HEADER}{CHECK}"))
    assert right.outcome is Outcome.PASS, right.summary
    not_called = run_cbmc(replay_project(tmp_path / "not-called", WITH_A_RESULT, header=f"{HEADER}{CONFIGURED}{CHECK}"))
    assert not_called.outcome is Outcome.PASS, not_called.summary
    in_main = run_cbmc(replay_project(tmp_path / "in-main", SIMPLE, header=f"{HEADER}{CONFIGURED}{CHECK}"))
    assert in_main.outcome is Outcome.ERROR and " harness/h.c:11 checks nothing" in in_main.summary, in_main.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("bound, configured, outcome", [("n", "", Outcome.PASS), ("0", "", Outcome.INCONCLUSIVE), ("0", CONFIGURED, Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_does_not_pass_a_harness_whose_helper_checks_nothing(tmp_path, bound, configured, outcome):
    check = "#include <assert.h>\nstatic inline void within(int count, int most)\n{\n    assert(0 <= count && count <= most);\n}\n"
    header = (TALLY / TALLY_HEADER).read_text(encoding="utf-8").replace("#endif", f"{configured}{check}#endif")
    harness = RETURN_ONLY.replace("assert(0 <= c && c <= n);", f"within(c, {bound});")
    _, result = scanned_inductively(tmp_path, f"\n{SCANNED}", harness, {TALLY_HEADER: header})
    assert result.outcome is outcome, result.summary
    assert ("checks nothing" in result.summary) == bool(configured) == bool(result.details[APPROVED_FILE_PROBLEMS])
