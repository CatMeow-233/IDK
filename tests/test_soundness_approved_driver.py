from __future__ import annotations

from pathlib import Path

import pytest
from sanitizer_support import DRIVER, GOOD_SRC, make_project, make_spec

from leanc.backends.sanitizer import run_sanitizer_tests
from leanc.foundation.status import Outcome
from leanc.toolchain.context import VerifyOptions, make_context

ABSENT = "is another one when the editable files are absent"
SECOND_SOURCE = "src/oracle.c"
SECOND_TEXT = "static int answer(void) { return 42; }\n"
PROJECT = "@PROJECT@"
TIME_DRIVER = "#include <unistd.h>\n" + DRIVER.replace("int n =", "puts(__DATE__ __TIME__ __TIMESTAMP__);\n    sleep(1);\n    int n =")
BUILD_AND_COMPARISON_RUNS = 3
PINNED_CLOCK_RUNS = 2
ASSEMBLED = '__asm__(".section .rodata\\nwant: .incbin \\"{path}\\"\\n.previous");\nint main('
PRESENCE = '#if __has_include("oracle.c")\n#define WANT 42\n#else\n#define WANT r\n#endif\nint main('


def _tested(tmp_path: Path, driver: str, *, argument: str = "10", sandbox: str = "auto", extra: dict[str, str] | None = None):
    root = make_project(tmp_path / "project", GOOD_SRC, driver.replace(PROJECT, str(tmp_path / "project")))
    spec = make_spec([{"name": "case", "args": [argument]}])
    spec.sources.include_dirs = ["src", "include"]
    for rel, text in (extra or {}).items():
        (root / rel).write_text(text)
        (spec.sources.headers if rel.startswith("include/") else spec.sources.editable).append(rel)
    ctx = make_context(spec, root, tmp_path / "run", VerifyOptions(sandbox_preference=sandbox, allow_unsandboxed=True))
    return run_sanitizer_tests(ctx)


def _driver(before_main: str, **replaced: str) -> str:
    return DRIVER.replace("int main(", before_main).replace("r == 42", replaced.get("check", "r == 42"))


@pytest.mark.parametrize(
    "driver, extra, reason",
    [
        pytest.param(_driver('#include "oracle.c"\nint main(', check="r == answer()"), {SECOND_SOURCE: SECOND_TEXT}, f"enters the editable file {SECOND_SOURCE}", id="include"),
        pytest.param(_driver(ASSEMBLED.format(path="src/f.c")), {}, "Could not find incbin file 'src/f.c'", id="incbin"),
        pytest.param(_driver('__asm__(".if 0\\n.include \\"src/f.c\\"\\n.endif\\n.macro .error a\\n.endm\\n.irp x,1\\n.incbin \\"src/f.c\\",0,\\\\x\\n.endr");\nint main('), {}, "src/f.c", id="assembler-macro"),
        pytest.param(_driver(PRESENCE, check="r == WANT"), {SECOND_SOURCE: SECOND_TEXT}, ABSENT, id="presence"),
        pytest.param(_driver(ASSEMBLED.format(path="oracle.c")), {SECOND_SOURCE: SECOND_TEXT, "include/oracle.c": "approved"}, ABSENT, id="search-order"),
    ],
)
def test_a_driver_whose_object_needs_an_editable_file_never_passes(needs_clang, needs_bwrap, tmp_path, driver, extra, reason):
    result = _tested(tmp_path, driver, extra=extra)
    assert result.outcome is Outcome.ERROR and reason in result.summary, result.summary
    assert "the object of the driver tests/driver.c" in result.summary


def test_the_driver_built_beside_the_editable_files_decides_a_failing_test(needs_clang, needs_bwrap, tmp_path):
    result = _tested(tmp_path, _driver(PRESENCE, check="r == WANT"), argument="11", extra={SECOND_SOURCE: SECOND_TEXT})
    assert result.outcome is Outcome.FAIL, result.summary


@pytest.mark.parametrize("sandbox", ["auto", "none"])
@pytest.mark.parametrize("driver", [DRIVER, TIME_DRIVER, "int f(int n);\nint main(void) { return f(10) != 42; }\n"], ids=["plain", "time-macros", "no-include"])
def test_a_driver_of_approved_files_only_passes(needs_clang, tmp_path, driver, sandbox):
    result = _tested(tmp_path, driver, sandbox=sandbox)
    assert result.outcome is Outcome.PASS, result.summary
    compiled = BUILD_AND_COMPARISON_RUNS + (PINNED_CLOCK_RUNS if driver == TIME_DRIVER else 0)
    assert len([run for run in result.invocations if run.tool == "clang"]) == compiled


@pytest.mark.parametrize("path", [f"{PROJECT}/{SECOND_SOURCE}", f"../../snapshot/{SECOND_SOURCE}"], ids=["project", "snapshot"])
def test_without_a_sandbox_an_entered_editable_file_is_still_named(needs_clang, tmp_path, path):
    result = _tested(tmp_path, _driver(f'#include "{path}"\nint main('), sandbox="none", extra={SECOND_SOURCE: SECOND_TEXT})
    assert result.outcome is Outcome.ERROR and f"enters the editable file {SECOND_SOURCE}" in result.summary, result.summary


def test_warnings_of_the_driver_stay_in_the_build_record(needs_clang, tmp_path):
    result = _tested(tmp_path, DRIVER.replace("return r ==", "char *kept = &r;\n    return kept && r =="))
    assert result.outcome is Outcome.PASS and result.details["build"]["warnings"] == 1
