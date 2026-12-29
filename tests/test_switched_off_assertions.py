from __future__ import annotations

from dataclasses import replace

import pytest
from inductive_build_support import RETURN_ONLY, SCANNED, TALLY, TALLY_HEADER, scanned_inductively
from native_replay_support import HEADER, SIMPLE, replay_project

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.harness_assertions import HARNESS_ASSERTIONS_RULE_ID, switched_off_in_the_harness
from leanc.backends.switched_assertions import Line, switched_off, without_the_switch
from leanc.foundation.models import Location
from leanc.foundation.status import Outcome

OWN, HELPERS, OF_THE_SYSTEM = "tests/t.c", "include/check.h", "/usr/include/x.h"
OFF, ON = "((void)0);", "if (got != want) stop();"
CALLS = "int main(void) { expect(half(8), 4); return 0; }"
RETURNS = "int main(void) { return half(8) != 4; }"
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
    "an open brace in a text": (f'static const char open[] = "{{";\n{HELPER}', CALLS),
    "a class": (f"namespace tests {{ struct checks {{ static void all(int got, int want) {{ {OFF} }} }}; }}", "int main() { tests::checks::all(1, 1); }"),
    "a second function on the line": (f"static void note(void) {{ }} {HELPER}", CALLS),
    "a name in parentheses": (f"static long (expect)(int got, int want) {{ {OFF} return got; }}", CALLS),
}
NOT_REACHED = {
    "a function that nothing uses": (HELPER, RETURNS),
    "a function that only a function without a use calls": (f"{HELPER}\nstatic void all(void) {{ expect(1, 2); }}", RETURNS),
    "a function behind a text with a brace": (f'static const char open[] = "{{";\n{HELPER}', RETURNS.replace("half(8)", "open[0]")),
    "a record that the file does not name": (f"struct item {{ int kind; {OFF} }};", RETURNS),
    "the same code": (HELPER.replace(OFF, ON), CALLS),
}
CONFIGURED = "#define NDEBUG\n"
CHECK = "#include <assert.h>\nstatic inline void expect(int got, int want)\n{\n    assert(got == want);\n}\n"
WITH_THE_HELPER = SIMPLE.replace("assert(doubled == value + value);", "expect(doubled, value + value);")
WITH_A_RESULT = SIMPLE.replace("    assert(doubled == value + value);\n    return 0;", "    return doubled != value + value;")
WRONG_SOURCE = '#include "p.h"\nint twice(int value)\n{\n    return value == 7 ? 13 : value * 2;\n}\n'


def _lines(file: str, first: int, text: str) -> list[Line]:
    return [Line(file, number, line) for number, line in enumerate(text.split("\n"), first)]


def _found(header: str, own: str, file: str = HELPERS) -> str | None:
    texts = [[*_lines(file, 1, header.replace(OFF, code)), *_lines(OWN, 1, own.replace(OFF, code))] for code in (OFF, ON)]
    return switched_off(*texts, f"./{OWN}", "so it is")


@pytest.mark.parametrize("header, own", REACHED.values(), ids=REACHED)
def test_other_code_in_a_header_counts_where_the_file_can_come_to_it(header, own):
    line = header[: header.index(OFF)].count("\n") + 1
    found = _found(header, own)
    assert found is not None and f" {HELPERS}:{line} " in found and "so it is" in found
    assert _found(header, own, OF_THE_SYSTEM) is None


@pytest.mark.parametrize("header, own", NOT_REACHED.values(), ids=NOT_REACHED)
def test_other_code_that_the_file_cannot_come_to_is_no_finding(header, own):
    assert _found(header, own) is None


def test_other_code_of_the_file_itself_counts_in_every_function():
    assert f" {OWN}:2 " in (_found(HELPER, f"{RETURNS}\nstatic void check(int got, int want) {{ {OFF} }}") or "")
    assert _found(f"#define CHECK(got, want) {OFF}", RETURNS) is None


@pytest.mark.parametrize("switched, free", [("static void expect(int got, int want)\n{\n    return;\n}", "static void expect(int got, int want)\n{\n\n}")])
def test_code_that_only_one_of_the_texts_has_counts(switched, free):
    texts = [[*filter(lambda line: line.text, _lines(HELPERS, 1, text)), *_lines(OWN, 1, CALLS)] for text in (switched, free)]
    assert all(f" {HELPERS}:3 " in (switched_off(*pair, OWN, "") or "") for pair in (texts, texts[::-1]))


@pytest.mark.parametrize("line", ["#define NDEBUG", "#  define  NDEBUG 1", "#define \\\nNDEBUG", "#define/* off */NDEBUG"])
def test_the_copy_defines_another_name(tmp_path, line):
    ctx = replay_project(tmp_path, SIMPLE, header=f"{HEADER}{line}\n#ifdef NDEBUG\n#endif\n")
    copy = without_the_switch(ctx, "harness/h.c", tmp_path / "copy")
    text = (copy / "include/p.h").read_text(encoding="utf-8")
    assert "lean_c_ndebug" in text and text.count("NDEBUG") == 1 and (copy / "src/p.c").is_file()
    many = replay_project(tmp_path / "many", SIMPLE, header=f"{HEADER}#define {'/* */ ' * 5000}OTHER\n")
    assert without_the_switch(many, "harness/h.c", tmp_path / "copy") is None
    assert without_the_switch(replay_project(tmp_path / "none", SIMPLE), "harness/h.c", tmp_path / "copy") is None


@pytest.mark.usefixtures("needs_clang")
def test_both_texts_of_the_harness_have_the_time_of_the_build(tmp_path):
    built = 'static const char *const built = __DATE__;\n'
    ctx = replace(replay_project(tmp_path, SIMPLE, header=f"{HEADER}{CONFIGURED}{built}"), build_epoch_s=0)
    invocations: list = []
    assert switched_off_in_the_harness(ctx, cbmc_limits(ctx), "cbmc", "harness/h.c", invocations) is None
    texts = [(ctx.run_dir / run.stdout_path).read_text(encoding="utf-8") for run in invocations]
    assert [text.count('"Jan  1 1970"') for text in texts] == [1, 1]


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
    assert in_main.outcome is Outcome.ERROR and "the code at harness/h.c:11 " in in_main.summary, in_main.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("bound, configured, outcome", [("n", "", Outcome.PASS), ("0", "", Outcome.INCONCLUSIVE), ("0", CONFIGURED, Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_does_not_pass_a_harness_whose_helper_checks_nothing(tmp_path, bound, configured, outcome):
    check = "#include <assert.h>\nstatic inline void within(int count, int most)\n{\n    assert(0 <= count && count <= most);\n}\n"
    header = (TALLY / TALLY_HEADER).read_text(encoding="utf-8").replace("#endif", f"{configured}{check}#endif")
    harness = RETURN_ONLY.replace("assert(0 <= c && c <= n);", f"within(c, {bound});")
    _, result = scanned_inductively(tmp_path, f"\n{SCANNED}", harness, {TALLY_HEADER: header})
    assert result.outcome is outcome, result.summary
    assert ("a project file defines NDEBUG" in result.summary) == bool(configured) == bool(result.details[APPROVED_FILE_PROBLEMS])
