from __future__ import annotations

import shutil

import pytest
from cbmc_support import EXECUTABLE, make_cbmc_project

from leanc.backends.cbmc import implicit_int, run_cbmc
from leanc.backends.cbmc.implicit_int import (
    GCC_NOT_FOUND,
    IMPLICIT_INT_RULE_ID,
    UNPARSED_RULE_ID,
    gcc_check_text,
    parse_gcc_diagnostics,
)
from leanc.foundation.status import Outcome, Status

TYPELESS_HARNESS = "mul_div_implicit_int_harness"
SPELLINGS_HARNESS = "mul_div_implicit_int_spellings_harness"
PRAGMA_HARNESS = "mul_div_implicit_int_pragma_harness"
EXPLICIT_INT_HARNESS = "mul_div_explicit_int_harness"
DECLARED_HARNESS = "mul_div_declared_nondet_harness"
GCC_REJECTED_HARNESSES = (
    "mul_div_contract_then_main_harness",
    "mul_div_loop_invariant_harness",
    "mul_div_alignas_harness",
)
KR_PARAMETER_HARNESS = "mul_div_kr_parameter_harness"
TYPED_PARAMETER_HARNESS = "mul_div_typed_parameter_harness"
GNU89 = ["-std=gnu89"]
NO_CONVERSION_CHECK = ["unsigned-overflow"]
SYSTEM_HEADER = "cbmc_fx_system_header"
HEADER_FILE = "include/cbmc_fx.h"
UNPARSED_HEAD = "gcc reported"
FAKE_GCC_TIMEOUT_S = 8
WIDE_BUG = "mul_div_wide_bug"
SMALL_BUG = "mul_div_small_bug"
HARNESS_FILE = "harness/h.c"
REASON_HEAD = "the verified program has"
FAKE_GCC_DIR = "fake-gcc"
GCC_MISSING = shutil.which("gcc") is None
needs_gcc = pytest.mark.skipif(GCC_MISSING, reason="gcc not installed")


def _run(tmp_path, *, src: str, harness: str, **options):
    return run_cbmc(make_cbmc_project(tmp_path, src=src, harness=harness, function="mul_div", **options))


def _counterexamples(res) -> list:
    return [f for f in res.failures if f.kind == "counterexample"]


def _flagged(res) -> list[tuple[str | None, int | None]]:
    return [(d.location.file, d.location.line) for d in res.diagnostics if d.rule_id == IMPLICIT_INT_RULE_ID and d.location]


def _fake_gcc(tmp_path, body: str) -> str:
    path = tmp_path / FAKE_GCC_DIR / "gcc"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(path.stat().st_mode | EXECUTABLE)
    return str(path)


@pytest.mark.parametrize(
    "line, location, severity",
    [
        ("h.c:6:8: warning: type defaults to 'int' in declaration of 'nondet_wide' [-Wimplicit-int]", "h.c:6:8", "warning"),
        ("h.c:6:8: error: type defaults to 'int' in declaration of 'nondet_wide' [-Wimplicit-int]", "h.c:6:8", "error"),
        ("h.c:6:8: error: type defaults to 'int' in declaration of 'x' [-Werror=implicit-int]", "h.c:6:8", "error"),
        ("cc1: warning: something odd [-Wimplicit-int]", "unlocated", "warning"),
        ("h.c:8:34: warning: type of 'v' defaults to 'int' [-Wmissing-parameter-type]", "h.c:8:34", "warning"),
    ],
)
def test_every_tagged_line_is_a_finding(line, location, severity):
    parsed = parse_gcc_diagnostics(line + "\n")
    assert [(item.where(), item.severity) for item in parsed.implicit_int] == [(location, severity)]
    assert parsed.errors == ()


def test_located_errors_and_unrecoverable_markers_are_told_apart():
    parsed = parse_gcc_diagnostics(
        "h.c:1:1: error: unknown type name '__CPROVER_bool'\n"
        "h.c:2:24: warning: implicit declaration of function '__CPROVER_r_ok' [-Wimplicit-function-declaration]\n"
    )
    assert parsed.implicit_int == () and len(parsed.errors) == 1 and not parsed.unrecoverable
    assert parse_gcc_diagnostics("h.c:3:1: internal compiler error: Segmentation fault\n").unrecoverable


def test_an_error_located_by_line_only_is_an_accepted_error():
    parsed = parse_gcc_diagnostics("h.c:4: error: expected '{' at end of input\n")
    assert parsed.errors == ("h.c:4: error: expected '{' at end of input",) and not parsed.unrecoverable


def test_an_error_without_a_source_location_is_unrecoverable():
    parsed = parse_gcc_diagnostics("cc1: error: unrecognized command-line option '-fbogus'\n")
    assert parsed.errors == () and parsed.unrecoverable


def test_check_text_drops_diagnostic_pragmas_and_system_header_flags():
    text = (
        '# 1 "include/wide.h" 1 3 4\n'
        '#pragma GCC diagnostic ignored "-Wimplicit-int"\n'
        "extern nondet_wide();\n"
        '# 7 "harness/h.c" 2 3\n'
        '  #  pragma   GCC diagnostic push\n'
        '#pragma pack(1)\n'
    )
    assert gcc_check_text(text) == (
        '# 1 "include/wide.h" 1\n\nextern nondet_wide();\n# 7 "harness/h.c" 2\n\n#pragma pack(1)\n'
    )


def test_check_text_splits_on_newlines_only():
    text = 'const char *s = "a\x0cb\u2028c\x85d";\nextern nondet_wide();\n'
    assert gcc_check_text(text) == text


@needs_gcc
def test_typeless_nondet_input_never_passes(tmp_path, needs_cbmc):
    res = _run(tmp_path, src=WIDE_BUG, harness=TYPELESS_HARNESS)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert res.status is Status.UNKNOWN
    assert res.summary.startswith("CBMC verdict inconclusive: " + REASON_HEAD)
    assert [item["location"] for item in res.details["implicit_int"]] == [f"{HARNESS_FILE}:6:8"]
    assert _flagged(res) == [(HARNESS_FILE, 6)]


@needs_gcc
def test_counterexample_beside_typeless_input_stays_a_counterexample(tmp_path, needs_cbmc):
    res = _run(tmp_path, src=SMALL_BUG, harness=TYPELESS_HARNESS)
    assert res.outcome is Outcome.FAIL, res.summary
    assert _counterexamples(res)
    assert f"In addition, {REASON_HEAD}" in res.summary
    assert len(res.details["implicit_int"]) == 1


@needs_gcc
def test_declared_input_reaches_the_wide_bug(tmp_path, needs_cbmc):
    res = _run(tmp_path, src=WIDE_BUG, harness=DECLARED_HARNESS)
    assert res.outcome is Outcome.FAIL, res.summary
    assert _counterexamples(res)
    assert res.details["implicit_int"] == []
    assert res.details["implicit_int_check"]["gcc_errors"] == []


@needs_gcc
def test_explicit_int_declaration_narrows_by_design(tmp_path, needs_cbmc):
    res = _run(tmp_path, src=WIDE_BUG, harness=EXPLICIT_INT_HARNESS)
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["implicit_int"] == []


@needs_gcc
def test_every_implicit_int_spelling_is_reported(tmp_path, needs_cbmc):
    res = _run(tmp_path, src=WIDE_BUG, harness=SPELLINGS_HARNESS)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    messages = " ".join(item["message"] for item in res.details["implicit_int"])
    for name in ("'nondet_b'", "'nondet_c'", "'nondet_d'", "'e'"):
        assert name in messages
    assert sorted(line for _, line in _flagged(res)) == [6, 7, 11, 12]


@needs_gcc
def test_diagnostic_pragma_in_the_harness_does_not_hide_the_declaration(tmp_path, needs_cbmc):
    res = _run(tmp_path, src=WIDE_BUG, harness=PRAGMA_HARNESS)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert _flagged(res) == [(HARNESS_FILE, 7)]


def test_missing_gcc_is_an_error(tmp_path, needs_cbmc, monkeypatch):
    monkeypatch.setattr(implicit_int, "find_tool", lambda name: None)
    res = _run(tmp_path, src=WIDE_BUG, harness=DECLARED_HARNESS)
    assert res.outcome is Outcome.ERROR
    assert res.summary == GCC_NOT_FOUND


@pytest.mark.parametrize(
    "body",
    [
        "exit 1",
        "echo 'h.c:3:1: internal compiler error: Segmentation fault' >&2\nexit 4",
        "echo 'h.c:1:1: fatal error: cannot continue' >&2\necho 'compilation terminated.' >&2\nexit 1",
        "kill -SEGV $$",
    ],
)
def test_gcc_failure_without_a_complete_parse_is_an_error(tmp_path, needs_cbmc, monkeypatch, body):
    gcc = _fake_gcc(tmp_path, body)
    monkeypatch.setattr(implicit_int, "find_tool", lambda name: gcc)
    res = _run(tmp_path, src=WIDE_BUG, harness=DECLARED_HARNESS)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "implicit-int" in res.summary


UNTAGGED_ERROR = "echo \"h.c:1:1: error: unknown type name '__CPROVER_bool'\" >&2\nexit 1"


def test_located_gcc_errors_keep_counterexamples(tmp_path, needs_cbmc, monkeypatch):
    gcc = _fake_gcc(tmp_path, UNTAGGED_ERROR)
    monkeypatch.setattr(implicit_int, "find_tool", lambda name: gcc)
    res = _run(tmp_path, src=WIDE_BUG, harness=DECLARED_HARNESS)
    assert res.outcome is Outcome.FAIL, res.summary
    assert _counterexamples(res)
    assert f"In addition, {UNPARSED_HEAD}" in res.summary
    assert res.details["implicit_int_check"]["gcc_errors"]


def test_located_gcc_errors_never_pass(tmp_path, needs_cbmc, monkeypatch):
    gcc = _fake_gcc(tmp_path, UNTAGGED_ERROR)
    monkeypatch.setattr(implicit_int, "find_tool", lambda name: gcc)
    res = _run(tmp_path, src=WIDE_BUG, harness=EXPLICIT_INT_HARNESS)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert res.status is Status.UNKNOWN
    assert res.summary.startswith("CBMC verdict inconclusive: " + UNPARSED_HEAD)
    assert [d.location.short() for d in res.diagnostics if d.rule_id == UNPARSED_RULE_ID] == ["h.c:1:1"]


@needs_gcc
@pytest.mark.parametrize("harness", GCC_REJECTED_HARNESSES)
def test_a_construct_gcc_rejects_never_passes(tmp_path, needs_cbmc, harness):
    res = _run(tmp_path, src=WIDE_BUG, harness=harness)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert res.details["implicit_int"] == []
    assert res.details["implicit_int_check"]["gcc_errors"]
    assert any(d.rule_id == UNPARSED_RULE_ID for d in res.diagnostics)
    assert UNPARSED_HEAD in res.summary


@needs_gcc
def test_system_header_protected_header_does_not_hide_the_declaration(tmp_path, needs_cbmc):
    res = _run(tmp_path, src=WIDE_BUG, harness=EXPLICIT_INT_HARNESS, header=SYSTEM_HEADER)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert _flagged(res) == [(HEADER_FILE, 6)]


def test_gcc_timeout_is_a_timeout(tmp_path, needs_cbmc, monkeypatch):
    gcc = _fake_gcc(tmp_path, "exec sleep 30")
    monkeypatch.setattr(implicit_int, "find_tool", lambda name: gcc)
    res = _run(tmp_path, src=WIDE_BUG, harness=DECLARED_HARNESS, timeout_s=FAKE_GCC_TIMEOUT_S)
    assert res.outcome is Outcome.TIMEOUT, res.summary
    assert res.status is Status.TIMEOUT


def test_tagged_errors_with_exit_one_are_findings_and_keep_counterexamples(tmp_path, needs_cbmc, monkeypatch):
    tagged = "h.c:6:8: error: type defaults to 'int' in declaration of 'nondet_wide' [-Wimplicit-int]"
    gcc = _fake_gcc(tmp_path, f'echo "{tagged}" >&2\nexit 1')
    monkeypatch.setattr(implicit_int, "find_tool", lambda name: gcc)
    res = _run(tmp_path, src=WIDE_BUG, harness=DECLARED_HARNESS)
    assert res.outcome is Outcome.FAIL, res.summary
    assert _counterexamples(res)
    assert f"In addition, {REASON_HEAD}" in res.summary
    assert [item["severity"] for item in res.details["implicit_int"]] == ["error"]


@needs_gcc
def test_untyped_kr_parameter_under_gnu89_never_passes(tmp_path, needs_cbmc):
    res = _run(tmp_path, src=WIDE_BUG, harness=KR_PARAMETER_HARNESS, compile_flags=GNU89, checks=NO_CONVERSION_CHECK)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert res.summary.startswith("CBMC verdict inconclusive: " + REASON_HEAD)
    assert _flagged(res) == [(HARNESS_FILE, 8)]
    assert res.details["implicit_int_check"]["gcc_errors"] == []


@needs_gcc
def test_typed_parameter_under_gnu89_reaches_the_wide_bug(tmp_path, needs_cbmc):
    res = _run(tmp_path, src=WIDE_BUG, harness=TYPED_PARAMETER_HARNESS, compile_flags=GNU89, checks=NO_CONVERSION_CHECK)
    assert res.outcome is Outcome.FAIL, res.summary
    assert _counterexamples(res)
    assert res.details["implicit_int"] == []
    assert res.details["implicit_int_check"]["gcc_errors"] == []
