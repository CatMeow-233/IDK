from __future__ import annotations

from pathlib import Path

import pytest
from sanitizer_support import make_project, make_spec

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.sanitizer import run_sanitizer_tests, sanitizer_plan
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
DEPENDS_ON_THE_SWITCH = [
    (7, "struct item {\n    int value;\n#ifndef NDEBUG\n    int tag;\n#endif\n};\n"),
    (7, "#ifdef NDEBUG\n#define MOST 3\n#else\n#define MOST 9\n#endif\n"),
    (5, "#ifndef NDEBUG\n#define TRACED 1\n#endif\n#ifdef TRACED\ntypedef long count;\n#else\ntypedef int count;\n#endif\n"),
]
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
@pytest.mark.parametrize("line, header", DEPENDS_ON_THE_SWITCH)
def test_a_header_that_means_something_else_in_the_driver_is_refused(tmp_path, line, header):
    summary = _refused(_tested(tmp_path / "with", RIGHT, header=header, **SWITCH), f"{HEADER_FILE}:{line}")
    assert "not depend on NDEBUG" in summary
    assert _tested(tmp_path / "without", RIGHT, header=header).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
def test_the_assertions_of_a_header_are_no_other_meaning(tmp_path):
    driver = DRIVER.replace("    return 0;", "    CHECKED(2);\n    return checked(1) - 1;")
    assert _tested(tmp_path, RIGHT, driver, WITH_ITS_OWN_ASSERTION, **SWITCH).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
@pytest.mark.parametrize("options", [{}, SWITCH], ids=["no option", "option"])
def test_a_project_file_that_switches_the_assertions_off_is_refused(tmp_path, options):
    before = DRIVER.replace("#include <assert.h>\n#include \"f.h\"\n", "#include \"f.h\"\n#include <assert.h>\n")
    header = "#ifndef NDEBUG\n#define NDEBUG\n#endif\n"
    if options:
        _refused(_tested(tmp_path / "header", WRONG, before, header, **options), f"{HEADER_FILE}:5")
    else:
        assert "#undef NDEBUG" in _refused(_tested(tmp_path / "header", WRONG, before, header), f"{DRIVER_FILE}:5")
    assert _tested(tmp_path / "later", WRONG, DRIVER, "" if options else header, **options).outcome is Outcome.FAIL
    on_again = f"#undef NDEBUG\n{DRIVER}"
    assert _tested(tmp_path / "again", RIGHT, on_again, **options).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang", "needs_bwrap")
def test_a_driver_without_an_assertion_may_be_built_with_a_project_file_that_defines_ndebug(tmp_path):
    header = "#define NDEBUG\n"
    assert _tested(tmp_path / "wrong", WRONG, RETURNS_ITS_RESULT, header).outcome is Outcome.FAIL
    assert _tested(tmp_path / "right", RIGHT, RETURNS_ITS_RESULT, header).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_clang")
def test_a_driver_that_clang_cannot_read_or_that_takes_too_long_is_no_success(tmp_path):
    ctx = _context(tmp_path, RIGHT, "#error no driver\n", **SWITCH)

    def problem(budget_s: float) -> tuple[Outcome, str]:
        diagnostics: list = []
        program = DriverProgram(ctx, sanitizer_plan(["address"]), DRIVER_FILE, ctx.build_dir / "bin", "test", [], budget_s, {})
        found = program.assertion_problem(diagnostics)
        assert found is not None and bool(diagnostics) == (found[0] is Outcome.ERROR)
        return found

    assert problem(100.0)[0] is Outcome.ERROR and "no driver" in problem(100.0)[1]
    assert problem(0.0)[0] is Outcome.TIMEOUT


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("options", [{}, SWITCH], ids=["no option", "option"])
def test_the_build_that_traces_the_owners_reads_the_driver_alike(tmp_path, options):
    steps, _ = build_steps(_context(tmp_path, RIGHT, **options), sanitizer_plan(["address"]), tmp_path / "trace")
    compiled = {label: argv for label, argv in steps if label.startswith("compile ")}
    assert ("-UNDEBUG" in compiled[f"compile {DRIVER_FILE}"]) == bool(options)
    assert all("-UNDEBUG" not in argv for label, argv in compiled.items() if label != f"compile {DRIVER_FILE}")


@pytest.mark.usefixtures("needs_clang")
def test_a_project_without_ndebug_costs_no_run(tmp_path):
    program = DriverProgram(_context(tmp_path, RIGHT), sanitizer_plan(["address"]), DRIVER_FILE, tmp_path / "bin", "test", [], 100.0, {})
    assert program.assertion_problem([]) is None and program.invocations == []
