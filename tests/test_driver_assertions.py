from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from sanitizer_support import make_project, make_spec

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.sanitizer import driver_assertions, run_sanitizer_tests, sanitizer_plan
from leanc.backends.sanitizer.driver_assertions import DRIVER_ASSERTIONS_RULE_ID
from leanc.backends.sanitizer.driver_program import DriverProgram
from leanc.backends.sanitizer.ownership_build import build_steps
from leanc.foundation.models import Location, StageResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

DRIVER_FILE, HEADER_FILE = "tests/driver.c", "include/f.h"
DRIVER = '#include <assert.h>\n#include "f.h"\nint main(void)\n{\n    assert(f(10) == 42);\n    return 0;\n}\n'
RETURNS_ITS_RESULT = '#include "f.h"\nint main(void)\n{\n    return f(10) != 42;\n}\n'
RIGHT, WRONG = ('#include "f.h"\nint f(int n)\n{\n    return n + %d;\n}\n' % added for added in (32, 33))
KEEPS_ITS_CHECK = '#include <assert.h>\n#include "f.h"\nint f(int n)\n{\n    assert(n != 10);\n    return n + 32;\n}\n'
SWITCH, SWITCH_AS_AN_OPTION = {"defines": ["NDEBUG"]}, {"flags": ["-DNDEBUG=1"]}
WITH_AND_WITHOUT = pytest.mark.parametrize("options", [SWITCH, SWITCH_AS_AN_OPTION], ids=["defines", "flags"])
DEPENDS_ON_THE_SWITCH = {
    "a member": (7, "struct item {\n    int value;\n#ifndef NDEBUG\n    int tag;\n#endif\n};\n"),
    "a type behind a macro": (8, "#ifndef NDEBUG\n#define TRACED 1\n#endif\n#ifdef TRACED\ntypedef long count;\n#else\ntypedef int count;\n#endif\n"),
    "a pragma": (5, "#ifndef NDEBUG\n#pragma pack(1)\n#endif\nstruct item { char kind; int value; };\n"),
    "a declaration at the end": (5, "#ifndef NDEBUG\nextern int traced;\n#endif\n"),
    "a macro in a function of the header": (9, "#ifdef NDEBUG\n#define MOST 3\n#else\n#define MOST 9\n#endif\nstatic inline int most(void) { return MOST; }\n"),
}
MACROS_OF_THE_SWITCH = """#ifdef NDEBUG
#define MOST 3
#define LOG(...) ((void)0)
#else
#define MOST 9
#define TRACED 1
#define LOG(...) printf(__VA_ARGS__)
#endif
#define SPARE 1
#ifdef NDEBUG
#undef SPARE
#endif
#define LIMIT (MOST + 1)
#define NAMED(first, last) first##last
"""
USES_OF_A_MACRO = {
    "an array": "    int seen[MOST] = {0};\n    return seen[0];",
    "a macro that uses it": "    return LIMIT == 0;",
    "a name in two parts": "    return NAMED(MO, ST) == 0;",
    "a branch": "#ifdef TRACED\n    (void)f(1);\n#endif\n    return 0;",
    "a call": "    LOG(\"%d\", f(2));\n    return 0;",
}
SWITCHED_OFF_BY_THE_HEADER = "#ifndef NDEBUG\n#define NDEBUG\n#endif\n"
OWN_CHECK = f"""{SWITCHED_OFF_BY_THE_HEADER}#include <stdlib.h>
#ifdef NDEBUG
#define EXPECT(holds) ((void)0)
#else
#define EXPECT(holds) do {{ if (!(holds)) abort(); }} while (0)
#endif
"""
WITH_A_HELPER = f"""{SWITCHED_OFF_BY_THE_HEADER}#include <assert.h>
static inline void expect(int got, int want)
{{
    assert(got == want);
}}
"""
CALLS_THE_HELPER = '#include "f.h"\nint main(void)\n{\n    expect(f(10), 42);\n    return 0;\n}\n'
WITH_ITS_OWN_ASSERTION = "#include <assert.h>\nstatic inline int checked(int n)\n{\n    assert(n > -5);\n    return n;\n}\n#define CHECKED(n) assert(checked(n) == (n))\n"


def _context(tmp_path: Path, source: str, driver: str = DRIVER, header: str = "", **compile_options) -> BackendContext:
    root = make_project(tmp_path / "project", source, driver)
    (root / HEADER_FILE).write_text(f"#ifndef F_H\n#define F_H\nint f(int n);\n{header}#endif\n")
    spec = make_spec([{"name": "case", "args": []}])
    spec = type(spec).model_validate({**spec.model_dump(mode="json"), "compile": compile_options})
    return make_context(spec, root, tmp_path / "run", VerifyOptions(allow_unsandboxed=True))


def _tested(tmp_path: Path, source: str, driver: str = DRIVER, header: str = "", **compile_options) -> StageResult:
    return run_sanitizer_tests(_context(tmp_path, source, driver, header, **compile_options))


def _refused(result: StageResult, place: str) -> str:
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    [found] = result.diagnostics
    assert (found.rule_id, found.location, found.message) == (DRIVER_ASSERTIONS_RULE_ID, Location(file=DRIVER_FILE), result.summary)
    assert result.details[APPROVED_FILE_PROBLEMS] == [result.summary] and f" {place} " in result.summary
    return result.summary


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
@WITH_AND_WITHOUT
def test_the_assertions_of_the_driver_hold_with_ndebug_in_the_options(tmp_path, options):
    assert _tested(tmp_path / "wrong", WRONG, **options).outcome is Outcome.FAIL
    right = _tested(tmp_path / "right", RIGHT, **options)
    assert right.outcome is Outcome.PASS and right.details["build"]["driver_argv"].count("-UNDEBUG") == 1, right.summary
    assert "-UNDEBUG" not in right.details["build"]["argv"]


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
def test_the_editable_files_keep_the_options_of_the_project(tmp_path):
    assert _tested(tmp_path / "with", KEEPS_ITS_CHECK, **SWITCH).outcome is Outcome.PASS
    assert _tested(tmp_path / "without", KEEPS_ITS_CHECK).outcome is Outcome.FAIL


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
@pytest.mark.parametrize("line, header", DEPENDS_ON_THE_SWITCH.values(), ids=DEPENDS_ON_THE_SWITCH)
def test_a_header_that_means_something_else_in_the_driver_is_refused(tmp_path, line, header):
    summary = _refused(_tested(tmp_path / "with", RIGHT, header=header, **SWITCH), f"{HEADER_FILE}:{line}")
    assert "not depend on NDEBUG" in summary
    assert _tested(tmp_path / "without", RIGHT, header=header).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
@pytest.mark.parametrize("use", USES_OF_A_MACRO.values(), ids=USES_OF_A_MACRO)
def test_a_macro_of_a_header_that_the_switch_changes_is_refused_where_the_driver_uses_it(tmp_path, use):
    driver = DRIVER.replace("    return 0;", use)
    line = 7 if "#ifdef" in use else 6
    summary = _refused(_tested(tmp_path / "with", RIGHT, driver, MACROS_OF_THE_SWITCH, **SWITCH), f"{DRIVER_FILE}:{line}")
    assert "(NDEBUG changes the macro(s) LOG, MOST, SPARE, TRACED of the headers)" in summary
    assert _tested(tmp_path / "without", RIGHT, f"#include <stdio.h>\n{driver}", MACROS_OF_THE_SWITCH).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
def test_a_macro_that_the_switch_changes_and_the_driver_does_not_use_is_no_other_meaning(tmp_path):
    of_its_own = f"#ifndef NDEBUG\n#define CALLS 2\n#else\n#define CALLS 1\n#endif\n{DRIVER}".replace("return 0;", "return f(CALLS) != 34;")
    assert _tested(tmp_path / "wrong", WRONG, header=MACROS_OF_THE_SWITCH, **SWITCH).outcome is Outcome.FAIL
    assert _tested(tmp_path / "right", RIGHT, header=MACROS_OF_THE_SWITCH, **SWITCH).outcome is Outcome.PASS
    assert _tested(tmp_path / "own", RIGHT, of_its_own, **SWITCH).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
def test_the_assertions_of_a_header_are_no_other_meaning(tmp_path):
    driver = DRIVER.replace("    return 0;", "    CHECKED(2);\n    return checked(1) - 1;")
    assert _tested(tmp_path, RIGHT, driver, WITH_ITS_OWN_ASSERTION, **SWITCH).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
@pytest.mark.parametrize("options", [{}, SWITCH], ids=["no option", "option"])
def test_a_project_file_that_switches_the_assertions_off_is_refused(tmp_path, options):
    before = DRIVER.replace("#include <assert.h>\n#include \"f.h\"\n", "#include \"f.h\"\n#include <assert.h>\n")
    header = SWITCHED_OFF_BY_THE_HEADER
    assert "#undef NDEBUG" in _refused(_tested(tmp_path / "header", WRONG, before, header, **options), f"{DRIVER_FILE}:5")
    _refused(_tested(tmp_path / "itself", WRONG, f"#define NDEBUG\n{DRIVER}", **options), f"{DRIVER_FILE}:6")
    assert _tested(tmp_path / "later", WRONG, DRIVER, header, **options).outcome is Outcome.FAIL
    on_again = f"#undef NDEBUG\n{DRIVER}"
    assert _tested(tmp_path / "again", RIGHT, on_again, **options).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
@pytest.mark.parametrize("options", [{}, SWITCH], ids=["no option", "option"])
def test_a_helper_of_a_header_whose_assertion_is_switched_off_is_refused_where_the_driver_calls_it(tmp_path, options):
    _refused(_tested(tmp_path / "called", WRONG, CALLS_THE_HELPER, WITH_A_HELPER, **options), f"{HEADER_FILE}:10")
    assert _tested(tmp_path / "not called", RIGHT, RETURNS_ITS_RESULT, WITH_A_HELPER, **options).outcome is Outcome.PASS
    checks = WITH_A_HELPER.removeprefix(SWITCHED_OFF_BY_THE_HEADER)
    assert _tested(tmp_path / "wrong", WRONG, CALLS_THE_HELPER, checks, **options).outcome is Outcome.FAIL
    assert _tested(tmp_path / "right", RIGHT, CALLS_THE_HELPER, checks, **options).outcome is Outcome.PASS
    on_again = WITH_A_HELPER.replace("#include <assert.h>", "#undef NDEBUG\n#include <assert.h>")
    assert _tested(tmp_path / "again", WRONG, CALLS_THE_HELPER, on_again, **options).outcome is Outcome.FAIL


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
@pytest.mark.parametrize("check", ["    EXPECT(f(10) == 42);", "#ifndef NDEBUG\n    if (f(10) != 42)\n        return 1;\n#endif", "#ifdef NDEBUG\n    return 0;\n#endif"])
def test_another_check_that_a_project_file_switches_off_is_refused(tmp_path, check):
    driver = f'#include "f.h"\nint main(void)\n{{\n{check}\n    return f(10) != 42;\n}}\n'
    _refused(_tested(tmp_path / "off", WRONG, driver, OWN_CHECK), f"{DRIVER_FILE}:{4 if 'EXPECT' in check else 5}")
    assert _tested(tmp_path / "on", RIGHT, driver, OWN_CHECK.removeprefix(SWITCHED_OFF_BY_THE_HEADER)).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
def test_a_driver_without_an_assertion_may_be_built_with_a_project_file_that_defines_ndebug(tmp_path):
    header = "#define NDEBUG\n"
    assert _tested(tmp_path / "wrong", WRONG, RETURNS_ITS_RESULT, header).outcome is Outcome.FAIL
    assert _tested(tmp_path / "right", RIGHT, RETURNS_ITS_RESULT, header).outcome is Outcome.PASS


def _read(ctx: BackendContext, budget_s: float = 100.0) -> tuple[DriverProgram, tuple[Outcome, str] | None]:
    program = DriverProgram(ctx, sanitizer_plan(["address"]), DRIVER_FILE, ctx.build_dir / "bin", "test", [], budget_s, {})
    diagnostics: list = []
    found = program.assertion_problem(diagnostics)
    assert bool(diagnostics) == (found is not None and found[0] is not Outcome.TIMEOUT)
    return program, found


@pytest.mark.usefixtures("needs_clang")
def test_a_driver_that_clang_cannot_read_or_that_takes_too_long_is_no_success(tmp_path):
    ctx = _context(tmp_path, RIGHT, "#error no driver\n", **SWITCH)
    _, (outcome, why) = _read(ctx)
    assert outcome is Outcome.ERROR and "no driver" in why
    assert _read(ctx, 0.0)[1][0] is Outcome.TIMEOUT


@pytest.mark.usefixtures("needs_clang")
def test_a_long_text_of_the_driver_is_read_and_one_beyond_the_limit_is_named(tmp_path, monkeypatch):
    ctx = _context(tmp_path, RIGHT, header="extern int seen_by_every_file_of_the_project;\n" * 120_000, **SWITCH)
    assert _read(ctx)[1] is None
    monkeypatch.setattr(driver_assertions, "MAX_TEXT_BYTES", 5_000)
    outcome, why = _read(ctx)[1]
    assert outcome is Outcome.ERROR and why.endswith("it printed more than 64 MiB")


@pytest.mark.usefixtures("needs_clang")
def test_both_texts_of_the_driver_have_the_time_of_the_build(tmp_path):
    ctx = replace(_context(tmp_path, RIGHT, header="static const char *const built = __DATE__;\n", **SWITCH), build_epoch_s=0)
    program, found = _read(ctx)
    texts = [(ctx.run_dir / run.stdout_path).read_text(encoding="utf-8") for run in program.invocations]
    assert found is None and [text.count('"Jan  1 1970"') for text in texts] == [1, 1]


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("options", [{}, SWITCH], ids=["no option", "option"])
def test_the_build_that_traces_the_owners_reads_the_driver_alike(tmp_path, options):
    steps, _ = build_steps(_context(tmp_path, RIGHT, **options), sanitizer_plan(["address"]), tmp_path / "trace")
    compiled = {label: argv for label, argv in steps if label.startswith("compile ")}
    assert ("-UNDEBUG" in compiled[f"compile {DRIVER_FILE}"]) == bool(options)
    assert all("-UNDEBUG" not in argv for label, argv in compiled.items() if label != f"compile {DRIVER_FILE}")


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("header", ["", "#undef NDEBUG\n#ifdef NDEBUG\n#endif\n"], ids=["nothing", "a question"])
def test_a_project_that_does_not_define_ndebug_costs_no_run(tmp_path, header):
    program, found = _read(_context(tmp_path, RIGHT, header=header))
    assert found is None and program.invocations == []
