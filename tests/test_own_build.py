from __future__ import annotations

from pathlib import Path

import pytest
from own_build_support import translated_as
from sanitizer_support import DRIVER, GOOD_SRC, make_project, make_spec

from leanc.backends.clang import object_path, run_compile
from leanc.backends.sanitizer import run_sanitizer_tests
from leanc.backends.sanitizer.own_build import IN_THE_OWN_BUILD, LACKS_AN_INSTRUCTION, OWN_BUILD_EXPLANATION, TIMES_AS_LONG_WITHOUT_OPTIMISATION
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome, Status
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

CASE = {"name": "case", "args": ["10"], "expect_stdout": "r=42\n"}
WRONG_SOURCE = GOOD_SRC.replace("n + 32", "n + 31")
ENDLESS_SOURCE = GOOD_SRC.replace("return n + 32;", "volatile int left = n;\n    while (left) { }\n    return n + 32;")
CRASHING_SOURCE = '#include "f.h"\n#include <stdlib.h>\nint f(int n)\n{\n    if (n == 10) abort();\n    return n + 32;\n}\n'
INLINE_SOURCE = '#include "f.h"\ninline int more(int n)\n{\n    return n + 32;\n}\nint f(int n)\n{\n    return more(n);\n}\n'
SWITCHED_OFF_DRIVER = '#include <assert.h>\n#include "f.h"\nint main(void)\n{\n    assert(f(10) == 42);\n    return 0;\n}\n'
SANITIZER_DRIVER = DRIVER.replace("#include <stdio.h>", "#include <sanitizer/lsan_interface.h>\n#include <stdio.h>").replace(
    "return r ==", "if (__lsan_do_recoverable_leak_check() != 0) return 2;\n    return r =="
)
ROOT_DRIVER = DRIVER.replace("#include <stdio.h>", "#include <math.h>\n#include <stdio.h>").replace("return r == 42", "return sqrt(r) == sqrt(42)")
NAMED_DRIVER = DRIVER.replace("#include <stdio.h>", "#include <stdio.h>\n#include <string.h>").replace(
    "return r ==", 'return strcmp(strrchr(argv[0], \'/\') + 1, "test_bin") == 0 && r =='
)
UNKNOWN_INSTRUCTION = GOOD_SRC.replace("return n", '__asm__("ud2");\n    return n')
LEANC_HEADER_DRIVER = DRIVER.replace("#include <stdio.h>", '#include "leanc.h"\n#include <stdio.h>')
LARGE_BLOCK_DRIVER = DRIVER.replace("return r ==", "char *large = malloc((size_t)2 << 30);\n    if (large == NULL) return 3;\n    free(large);\n    return r ==")


def context(tmp_path: Path, src: str = GOOD_SRC, driver: str = DRIVER, *, flags: tuple[str, ...] = (), defines: tuple[str, ...] = (), **tests) -> BackendContext:
    root = make_project(tmp_path / "proj", src, driver)
    data = make_spec([CASE], **tests).model_dump(mode="json")
    data["compile"] |= {"flags": list(flags), "defines": list(defines)}
    return make_context(Spec.model_validate(data), root, tmp_path / "run")


def own_cases(result: StageResult) -> list[dict]:
    return result.details["own_build"]["cases"]


def test_a_wrong_translation_fails_the_tests_although_the_build_with_sanitizers_passes(tmp_path, needs_clang, needs_bwrap):
    result = run_sanitizer_tests(translated_as(context(tmp_path, flags=("-O2",)), WRONG_SOURCE))
    assert (result.outcome, result.status) == (Outcome.FAIL, Status.RUNTIME_TEST_FAILED)
    assert result.summary == f"1 of 1 test case(s) failed: case{IN_THE_OWN_BUILD} (test oracle)"
    assert [failure.property_id for failure in result.failures] == ["own-build-exit-code", "own-build-stdout"]
    assert result.failures[0].description == f"test case 'case'{IN_THE_OWN_BUILD}: exit code 1, expected 0"
    assert result.failures[0].explanation.endswith(OWN_BUILD_EXPLANATION)
    assert result.failures[0].raw_ref == "raw/sanitizer/own_build-00-case.stderr.txt"
    assert [case["status"] for case in result.details["cases"]] == ["pass"] and [case["status"] for case in own_cases(result)] == ["fail"]
    assert result.details["counts"] == {"cases": 1, "passed": 0, "failed": 1, "timed_out": 0, "errors": 0, "findings": 0}


@pytest.mark.parametrize(
    "source, tests, outcome, said",
    [
        (CRASHING_SOURCE, {}, Outcome.FAIL, "(terminated by SIGABRT), expected 0"),
        (UNKNOWN_INSTRUCTION, {}, Outcome.FAIL, "(terminated by SIGILL), expected 0"),
        (ENDLESS_SOURCE, {"timeout_s": 1}, Outcome.TIMEOUT, "did not finish within 1s"),
    ],
    ids=["crash", "unknown instruction", "no end"],
)
def test_the_end_of_the_own_build_is_judged_like_that_of_the_other(source, tests, outcome, said, tmp_path, needs_clang, needs_bwrap):
    result = run_sanitizer_tests(translated_as(context(tmp_path, flags=("-O2",), **tests), source))
    assert result.outcome is outcome and f"case{IN_THE_OWN_BUILD}" in result.summary, result.summary
    failure = result.failures[0]
    assert said in failure.description and failure.property_id.startswith("own-build-")
    assert OWN_BUILD_EXPLANATION in failure.explanation and ("tests.timeout_s" in failure.explanation) == (outcome is Outcome.TIMEOUT)
    assert (LACKS_AN_INSTRUCTION in failure.explanation) == (source is UNKNOWN_INSTRUCTION)


@pytest.mark.parametrize("flags, times", [((), TIMES_AS_LONG_WITHOUT_OPTIMISATION), (("-O0",), TIMES_AS_LONG_WITHOUT_OPTIMISATION), (("-O2",), 1)])
def test_a_program_without_optimisation_gets_more_time_than_the_faster_one_with_sanitizers(flags, times, tmp_path, needs_clang, needs_bwrap):
    result = run_sanitizer_tests(context(tmp_path, flags=flags, timeout_s=7))
    assert result.outcome is Outcome.PASS and result.details["cases"][0]["timeout_s"] == 7, result.summary
    assert own_cases(result)[0]["timeout_s"] == times * 7


def test_the_program_has_the_same_name_in_both_builds(tmp_path, needs_clang, needs_bwrap):
    result = run_sanitizer_tests(context(tmp_path, driver=NAMED_DRIVER))
    assert result.outcome is Outcome.PASS, result.summary


def test_the_own_build_links_the_objects_of_the_compile_gate(tmp_path, needs_clang, needs_bwrap):
    ctx = context(tmp_path, flags=("-O2",), defines=("LIMIT=3",))
    assert run_compile(ctx).outcome is Outcome.PASS
    (rel,) = ctx.spec.sources.editable
    compiled = object_path(ctx, rel).stat().st_mtime_ns
    result = run_sanitizer_tests(ctx)
    assert result.outcome is Outcome.PASS and IN_THE_OWN_BUILD in result.summary, result.summary
    argv = result.details["own_build"]["argv"]
    assert str(object_path(ctx, rel)) in argv and rel not in argv and object_path(ctx, rel).stat().st_mtime_ns == compiled
    assert {f"-std={ctx.spec.language.standard}", "-O2", "-DLIMIT=3", "-Iinclude", "tests/driver.c"} <= set(argv)
    assert not [option for option in argv if option.startswith(("-fsanitize", "-fno-builtin", "-O1", "-g"))]
    assert [run.tool for run in result.invocations].count("sanitizer-test") == 2


def test_the_own_build_is_not_run_when_the_tests_have_failed_already(tmp_path, needs_clang, needs_bwrap):
    result = run_sanitizer_tests(context(tmp_path, WRONG_SOURCE))
    assert result.outcome is Outcome.FAIL and "own_build" not in result.details
    assert {failure.property_id for failure in result.failures} == {"exit-code", "stdout"}


def test_a_function_that_only_the_optimiser_makes_linkable_is_a_build_failure(tmp_path, needs_clang, needs_bwrap):
    result = run_sanitizer_tests(context(tmp_path / "plain", INLINE_SOURCE))
    assert (result.outcome, result.status) == (Outcome.FAIL, Status.COMPILE_ERROR), result.summary
    assert "do not link as the project builds them" in result.summary and "undefined reference to `more'" in result.summary
    remedied = run_sanitizer_tests(context(tmp_path / "remedy", INLINE_SOURCE.replace("inline", "static inline")))
    assert remedied.outcome is Outcome.PASS, remedied.summary


def test_an_assertion_of_the_driver_counts_in_the_own_build_of_a_release(tmp_path, needs_clang, needs_bwrap):
    data = context(tmp_path / "right", driver=SWITCHED_OFF_DRIVER, defines=("NDEBUG",)).spec.model_dump(mode="json")
    data["tests"]["cases"] = [{"name": "case", "args": []}]
    root = make_project(tmp_path / "proj", GOOD_SRC, SWITCHED_OFF_DRIVER)
    results = [
        run_sanitizer_tests(translated_as(make_context(Spec.model_validate(data), root, tmp_path / name), source))
        for name, source in (("same", GOOD_SRC), ("wrong", WRONG_SOURCE))
    ]
    assert [result.outcome for result in results] == [Outcome.PASS, Outcome.FAIL], [result.summary for result in results]
    assert IN_THE_OWN_BUILD in results[1].summary


@pytest.mark.parametrize(
    "driver, has_the_runtime",
    [(ROOT_DRIVER, False), (LEANC_HEADER_DRIVER, False), (SANITIZER_DRIVER, True)],
    ids=["math library", "header of Lean C", "sanitizer runtime"],
)
def test_a_driver_that_needs_what_the_sanitizers_bring_still_passes(driver, has_the_runtime, tmp_path, needs_clang, needs_bwrap):
    result = run_sanitizer_tests(context(tmp_path / "right", driver=driver))
    assert result.outcome is Outcome.PASS, result.summary
    assert ("-fsanitize=address,undefined" in result.details["own_build"]["argv"]) == has_the_runtime
    wrong = run_sanitizer_tests(translated_as(context(tmp_path / "wrong", driver=driver), WRONG_SOURCE))
    assert wrong.outcome is Outcome.FAIL and IN_THE_OWN_BUILD in wrong.summary, wrong.summary


@pytest.mark.parametrize("driver, memory_mb", [(DRIVER, 512), (SANITIZER_DRIVER, None)], ids=["alone", "sanitizer runtime"])
def test_a_case_of_the_own_build_has_the_limits_of_its_program(driver, memory_mb, tmp_path, monkeypatch, needs_clang, needs_bwrap):
    given = {}
    run = BackendContext.run
    monkeypatch.setattr(BackendContext, "run", lambda ctx, argv, **options: (given.update({argv[0]: options}), run(ctx, argv, **options))[1])
    result = run_sanitizer_tests(context(tmp_path, driver=driver, memory_mb=512))
    assert result.outcome is Outcome.PASS, result.summary
    (own,) = [options for program, options in given.items() if program.endswith("own_build/test_bin")]
    assert own["limits"].memory_mb == memory_mb and "detect_leaks=0" in own["env_extra"]["ASAN_OPTIONS"]


def test_the_own_build_is_not_linked_ahead_of_the_objects_it_needs(tmp_path, needs_clang, needs_bwrap):
    ready = context(tmp_path)
    result = run_sanitizer_tests(make_context(ready.spec, tmp_path / "proj", tmp_path / "other", VerifyOptions(jobs=4)))
    assert result.outcome is Outcome.PASS and "-fsanitize=address,undefined" not in result.details["own_build"]["argv"], result.summary


def test_the_memory_limit_bounds_the_address_space_of_the_own_build(tmp_path, needs_clang, needs_bwrap):
    result = run_sanitizer_tests(context(tmp_path / "default", driver=LARGE_BLOCK_DRIVER))
    assert result.outcome is Outcome.FAIL and "exit code 3" in result.failures[0].description
    assert "tests.memory_mb" in result.failures[0].explanation
    remedied = run_sanitizer_tests(context(tmp_path / "remedy", driver=LARGE_BLOCK_DRIVER, memory_mb=4096))
    assert remedied.outcome is Outcome.PASS, remedied.summary


@pytest.mark.parametrize("flag", ["-O2", "-O3", "-Os", "-march=native", "-fPIC", "-Werror", "--coverage", "-lresolv", "-save-temps=obj"])
def test_a_right_program_passes_with_the_options_of_a_project(flag, tmp_path, needs_clang, needs_bwrap):
    result = run_sanitizer_tests(context(tmp_path, flags=(flag,)))
    assert result.outcome is Outcome.PASS, result.summary
