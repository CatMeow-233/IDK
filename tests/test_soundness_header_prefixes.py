from __future__ import annotations

from pathlib import Path

import pytest
from cbmc_support import make_cbmc_project
from integrity_support import EXAMPLE, EXAMPLES, by_rule, integrity_gate

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.preprocess import PREFIXED_LITERAL_IN_TEXT, PREFIXED_LITERAL_RULE_ID
from leanc.foundation.status import Outcome, Status
from leanc.rules.c_rules import preprocessed_violations
from leanc.backends.verifier_macros import VERIFIER_PREPROCESSORS
from leanc.rules.literal_prefixes import verified_text_prefix_violations
from leanc.specs.model import GCC_PREPROCESSED_GATES

DIVERGENCE_RULE = "TOOL_DIVERGENCE"
HEADER = "include/safe_array.h"
GUARD_END = "\n#endif\n"
BACKSLASH = chr(92)
HEADER_OBJECT = f'static const unsigned short ROCKET[] = u"{BACKSLASH}U0001F680";\n'
HEADER_INLINE = f'static inline unsigned long rocket_bytes(void) {{ return sizeof(u"{BACKSLASH}U0001F680"); }}\n'
HEADER_PASTE = '#define WIDEN(s) L ## s\nstatic const int WIDE[] = WIDEN("ab");\n'
HEADER_INERT = "/* L\"x\" u'a' */\n#if 0\nstatic const int W[] = L\"x\";\n#endif\nstatic const char NAME[] = \"L's\";\n"
PASTED_HEADER_UNIT = '# 1 "src/a.c"\n# 1 "include/h.h" 1\nstatic const int W[] = L"ab";\n# 2 "src/a.c" 2\nint x;\n'
VERIFIED_TEXT = "\n".join([
    '# 0 "harness/h.c"',
    '# 0 "<built-in>"',
    '# 1 "/usr/include/wchar.h" 1 3 4',
    "static const int SYSTEM_WIDE[] = L\"ok\";",
    '# 2 "harness/h.c" 2',
    "int plain = 1;",
    '# 1 "include/tag.h" 1',
    "static const int TAG[] = L\"ab\";",
    '# 3 "harness/h.c" 2',
    "static const unsigned long K = sizeof(u'a');",
])
DRIVER = "tests/test_safe_array_get.c"
PREFIXED_OBJECT = 'const int TAG[] = L"ab";\n'
PASTED_HARNESS_LITERAL = '#define LEANC_WIDEN(s) L ## s\nstatic const int leanc_wide[] = LEANC_WIDEN("ab");\n'


def shipped_header_with(text: str) -> str:
    shipped = (EXAMPLES / EXAMPLE / HEADER).read_text()
    assert shipped.endswith(GUARD_END)
    return shipped[: -len(GUARD_END)] + text + GUARD_END


@pytest.mark.parametrize("text", [HEADER_OBJECT, HEADER_INLINE, HEADER_PASTE])
def test_prefixed_literal_in_protected_header_fails_integrity(example_copy, needs_clang, tmp_path, text):
    result = integrity_gate(example_copy, tmp_path, extra_files={HEADER: shipped_header_with(text)})
    assert result.outcome is Outcome.FAIL, result.summary
    assert {d.location.file for d in by_rule(result, DIVERGENCE_RULE)} == {HEADER}


def test_inert_prefix_text_in_protected_header_passes(example_copy, needs_clang, tmp_path):
    result = integrity_gate(example_copy, tmp_path, extra_files={HEADER: shipped_header_with(HEADER_INERT)})
    assert by_rule(result, DIVERGENCE_RULE) == []


def test_header_lines_are_read_only_for_listed_headers():
    assert preprocessed_violations("src/a.c", PASTED_HEADER_UNIT) == []
    [only] = preprocessed_violations("src/a.c", PASTED_HEADER_UNIT, ("include/h.h",))
    assert (only.rule, only.file, only.line) == (DIVERGENCE_RULE, "include/h.h", 1)


def test_the_clang_only_test_driver_may_hold_prefixed_literals(example_copy, needs_clang, tmp_path):
    shipped = (EXAMPLES / EXAMPLE / DRIVER).read_text()
    result = integrity_gate(example_copy, tmp_path, extra_files={DRIVER: PREFIXED_OBJECT + shipped})
    assert by_rule(result, DIVERGENCE_RULE) == []


def test_the_verified_text_scan_reads_every_line_whatever_its_origin():
    found = verified_text_prefix_violations(VERIFIED_TEXT)
    assert sorted((v.file, v.line) for v in found) == [("/usr/include/wchar.h", 1), ("harness/h.c", 3), ("include/tag.h", 1)]


def test_a_line_directive_or_a_system_flag_does_not_hide_a_literal():
    moved = '# 0 "harness/h.c"\n# 1 "include/tag.h" 1\n# 1 "safe_array_tag.def"\nstatic const int TAG[] = L"ab";\n'
    flagged = '# 0 "harness/h.c"\n# 1 "include/tag.h" 1 3\nstatic const int TAG[] = L"ab";\n'
    assert [(v.file, v.line) for v in verified_text_prefix_violations(moved)] == [("safe_array_tag.def", 1)]
    assert [(v.file, v.line) for v in verified_text_prefix_violations(flagged)] == [("include/tag.h", 1)]


def test_the_prefix_rule_binds_only_specs_with_a_gcc_based_verifier(example_copy, needs_clang, tmp_path):
    edits = {"gates: [compile, static_analysis, sanitizer, cbmc]": "gates: [compile, static_analysis, sanitizer]"}
    result = integrity_gate(example_copy, tmp_path, spec_edits=edits, extra_files={HEADER: shipped_header_with(HEADER_OBJECT)})
    assert by_rule(result, DIVERGENCE_RULE) == []


def test_the_gcc_preprocessed_gates_are_the_verifier_preprocessors():
    assert GCC_PREPROCESSED_GATES == {preprocessor.gate for preprocessor in VERIFIER_PREPROCESSORS}


def test_a_literal_pasted_in_the_harness_is_an_error_for_cbmc(needs_cbmc, tmp_path: Path):
    ctx = make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get")
    harness = ctx.snapshot_dir / "harness" / "h.c"
    harness.write_text(PASTED_HARNESS_LITERAL + harness.read_text())
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert PREFIXED_LITERAL_IN_TEXT in result.summary and "harness/h.c:2" in result.summary
    assert [found.rule_id for found in result.diagnostics] == [PREFIXED_LITERAL_RULE_ID]


def test_the_verified_text_scan_reads_headers_entered_by_absolute_path():
    text = '# 0 "harness/h.c"\n# 1 "/proc/self/cwd/include/tag.h" 1\nstatic const int TAG[] = L"ab";\n# 2 "harness/h.c" 2\n'
    found = verified_text_prefix_violations(text)
    assert [(v.file, v.line) for v in found] == [("/proc/self/cwd/include/tag.h", 1)]
