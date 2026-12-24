from __future__ import annotations

import pytest
from goto_pipeline_support import GOTO_CC_MACHINE, cbmc_preprocessed, run_tool, tool
from inductive_build_support import (
    INDUCTIVE_HARNESS, TALLY, TALLY_HEADER, built, skip_harness_text_comparison, tally_context, tally_spec_data,
)

from leanc.backends.cbmc.symbol_table import cprover_declarations, parse_symbol_table
from leanc.backends.inductive import build as inductive_build
from leanc.backends.inductive.line_markers import LINE_MARKER_RULE, LINE_MARKER_RULE_ID, line_marker_problems
from leanc.backends.inductive.symbols import unlocated_definitions
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

BELOW = ("tally_below",)
PREAMBLE = (
    '# 0 "harness/inductive.c"\n'
    '# 0 "<built-in>"\n'
    '# 0 "<command-line>"\n'
    '# 1 "/usr/include/stdc-predef.h" 1 3 4\n'
    '# 0 "<command-line>" 2\n'
    '# 1 "harness/inductive.c"\n'
)
PREAMBLE_LINES = PREAMBLE.count("\n")
FIRST_TEXT_LINE = PREAMBLE_LINES + 1
PROBE_UNIT = "probe.i"
PROBE_PROGRAM = "probe.goto"
REAL_UNIT_MARKER = '# 1 "probe.c"\n'
HAVOC = "__CPROVER_havoc_slice"
NARROW_HAVOC = f"void {HAVOC}(void *, unsigned char);"
HAVOC_USER = f"void wipe(char *p) {{ {HAVOC}(p, 300); }}\n"
BUILTIN_ADDITIONS = "<built-in-additions>"
DECLARING_HARNESS = "declared_cprover_havoc.c"
HEADER_DECLARATION = f'\n#line 1 "{BUILTIN_ADDITIONS}"\n{NARROW_HAVOC}\n#line 12 "{TALLY_HEADER}"\n'
COMPILE_STEP_PREFIX = "verify compile"
GCC_CHECK_STEP_PREFIX = "gcc implicit-int check"
NAMELESS = [
    ('# 1 "<reference>"', "int hidden;"),
    ('# 1 "<built-in-additions>"', NARROW_HAVOC),
    ('# 1 ""', "int hidden;"),
    ('# 1 "\\\\server"', "int hidden;"),
    ('# 1 "\\"q"', "int hidden;"),
    ('# 1 "\\074q>"', "int hidden;"),
]
UNWRITTEN_FORMS = [
    (' # 7 "<macro>"', "a # that does not start the line"),
    ('int before; # 70 "<mid>"', "a # that does not start the line"),
    ('\t#line 80 "<tab>"', "a # that does not start the line"),
    ('#lineline 90 "<ll>"', "a # line the preprocessor does not write"),
    ('#line 5 "harness/inductive.c"', "a # line the preprocessor does not write"),
    ("# 95", "a # line the preprocessor does not write"),
    ('# 96 "harness/inductive.c" x', "a # line the preprocessor does not write"),
    ('#include "tally.h"', "a # line the preprocessor does not write"),
    ('const char *s = R"x(a)x"; # 9 "<raw>"', "a # that does not start the line"),
    ("#pragmaCPROVER check push", "a # line the preprocessor does not write"),
    ("# pragma CPROVER check push", "a # line the preprocessor does not write"),
    (" #pragma CPROVER check push", "a # that does not start the line"),
]
CPROVER_PRAGMAS = [
    "#pragma CPROVER check push",
    '#pragma CPROVER check disable "bounds"',
    '#pragma CPROVER check enable "pointer"',
    "#pragma\tCPROVER check pop",
    "#pragma  CPROVER check push",
    "#pragma\x08CPROVER check push",
    "#pragma CPROVERB",
]
OTHER_PRAGMAS = [
    "#pragma GCC diagnostic push",
    "#pragma pack(1)",
    "#pragma STDC FP_CONTRACT ON",
    "#pragma cprover check push",
    "#pragma once",
]
PUSH_AND_DISABLE_BOUNDS = '#pragma CPROVER check push\n#pragma CPROVER check disable "bounds"\n'
PUSH_AND_DISABLE_BOUNDS_WITH_TABS = '#pragma\tCPROVER check push\n#pragma\tCPROVER check disable "bounds"\n'
LOWER_CASE_PUSH_AND_DISABLE = '#pragma cprover check push\n#pragma cprover check disable "bounds"\n'
QUIET_HEADER_MARKER = '# 1 "include/quiet.h" 1\n'
BACK_IN_THE_UNIT_MARKER = '# 2 "probe.c" 2\n'
READ_PAST_THE_END = "int probe(int i)\n{\n    int a[4] = {0};\n    return a[4 + (i & 0)];\n}\nint main(void)\n{\n    return probe(0);\n}\n"
BOUNDS_CHECK = "--bounds-check"
NOTHING_REPORTED = "VERIFICATION SUCCESSFUL"
VIOLATION_REPORTED = "VERIFICATION FAILED"
PRAGMA_OPERATOR_SOURCE = "operator.c"
PRAGMA_OPERATORS = '_Pragma("CPROVER check push") _Pragma("CPROVER check disable \\"bounds\\"")\nint probe;\n'
HEADER_PRAGMAS = "\n" + PUSH_AND_DISABLE_BOUNDS
HARNESS_OPERATORS = '_Pragma("CPROVER check push")\n_Pragma("CPROVER check disable \\"bounds\\"")\n'
CPROVER_PRAGMA_KIND = "a #pragma CPROVER line"
FORMS_GOTO_CC_HONOURS = [
    (' # 7 "<macro>"\nint probe;\n', "<macro>"),
    ('int before; # 70 "<mid>"\nint probe;\n', "<mid>"),
    ('\t#line 80 "<tab>"\nint probe;\n', "<tab>"),
    ('#lineline 90 "<ll>"\nint probe;\n', "<ll>"),
    ('# 98 "\\74r>"\nint probe;\n', "<r>"),
    ('# 99 "<plain>"\nint probe;\n', "<plain>"),
]


def problems(text: str) -> list[str]:
    return line_marker_problems(PREAMBLE + text)


def test_text_the_preprocessor_writes_for_an_honest_unit_is_accepted():
    text = (
        "#pragma pack(1)\n"
        '#ident "v1"\n'
        "struct s { char c; int i; };\n"
        '# 1 "include/tally.h" 1\n'
        "int tally_below(const int *a, int n, int x);\n"
        '# 4 "harness/inductive.c" 2\n'
        "\n"
        "const char *hash = \"# 1 \\\"<x>\\\"\"; char c = '#'; char q = '\"';\n"
        '# 9 "/usr/include/x86_64-linux-gnu/bits/types.h" 3 4\n'
        "typedef unsigned char __u_char;\n"
    )
    assert problems(text) == []


def test_the_preamble_alone_holds_no_text_under_its_pseudo_markers():
    assert line_marker_problems(PREAMBLE) == []
    assert line_marker_problems('# 0 "<built-in>"\n\n   \n# 1 "harness/inductive.c"\nint x;\n') == []


@pytest.mark.parametrize("marker, text", NAMELESS)
def test_text_under_a_marker_cbmc_reads_as_no_file_is_reported_once(marker, text):
    found = problems(f"{marker}\n{text}\nint second;\n# 3 \"harness/inductive.c\"\nint located;\n")
    assert found == [f"preprocessed line {FIRST_TEXT_LINE + 1}: text under {marker}: {text}"]


def test_every_marker_without_a_file_is_reported_on_its_own():
    found = problems('# 1 "<a>"\nint a;\n# 1 "<b>"\n\nint b;\n')
    assert found == [
        f'preprocessed line {FIRST_TEXT_LINE + 1}: text under # 1 "<a>": int a;',
        f'preprocessed line {FIRST_TEXT_LINE + 4}: text under # 1 "<b>": int b;',
    ]


def test_text_before_any_marker_is_reported():
    assert line_marker_problems("int early;\n") == ["preprocessed line 1: text under no line marker: int early;"]


@pytest.mark.parametrize("line, kind", UNWRITTEN_FORMS)
def test_a_marker_form_the_preprocessor_does_not_write_is_reported(line, kind):
    assert problems(f"{line}\n") == [f"preprocessed line {FIRST_TEXT_LINE}: {kind}: {line.strip()}"]


def recorded_file(tmp_path, text: str) -> str | None:
    (tmp_path / PROBE_UNIT).write_text(REAL_UNIT_MARKER + text, encoding="utf-8")
    compiled = run_tool([tool("goto-cc"), *GOTO_CC_MACHINE, "-std=gnu11", "-o", PROBE_PROGRAM, PROBE_UNIT], tmp_path)
    assert compiled.returncode == 0, compiled.stderr
    return probe_table(tmp_path)["probe"].file


def probe_table(tmp_path):
    shown = run_tool([tool("goto-instrument"), "--show-symbol-table", "--json-ui", PROBE_PROGRAM], tmp_path)
    table = parse_symbol_table(shown.stdout)
    assert not isinstance(table, str), table
    return table


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("text, file", FORMS_GOTO_CC_HONOURS)
def test_goto_cc_places_the_next_definition_at_each_form_and_the_rule_reports_the_form(tmp_path, text, file):
    assert recorded_file(tmp_path, text) == file
    assert line_marker_problems(REAL_UNIT_MARKER + text)


@pytest.mark.usefixtures("needs_cbmc")
def test_goto_cc_keeps_the_file_of_a_definition_under_a_written_marker_with_a_real_name(tmp_path):
    text = '# 5 "include/real.h"\nint probe;\n'
    assert recorded_file(tmp_path, text) == "include/real.h"
    assert line_marker_problems(REAL_UNIT_MARKER + text) == []


def declaring_unit_table(tmp_path, marker_file: str):
    text = f'{REAL_UNIT_MARKER}# 1 "{marker_file}"\n{NARROW_HAVOC}\n# 3 "probe.c"\n{HAVOC_USER}'
    (tmp_path / PROBE_UNIT).write_text(text, encoding="utf-8")
    compiled = run_tool([tool("goto-cc"), *GOTO_CC_MACHINE, "-std=gnu11", "-o", PROBE_PROGRAM, PROBE_UNIT], tmp_path)
    assert compiled.returncode == 0, compiled.stderr
    return probe_table(tmp_path), text


@pytest.mark.usefixtures("needs_cbmc")
def test_no_symbol_check_sees_a_built_in_declared_again_under_a_marker_without_a_file(tmp_path):
    table, text = declaring_unit_table(tmp_path, BUILTIN_ADDITIONS)
    assert table[HAVOC].file == BUILTIN_ADDITIONS
    assert cprover_declarations(table) == []
    assert unlocated_definitions(table) == []
    assert line_marker_problems(text) == [f'preprocessed line 3: text under # 1 "{BUILTIN_ADDITIONS}": {NARROW_HAVOC}']


@pytest.mark.usefixtures("needs_cbmc")
def test_the_same_declaration_at_a_real_file_is_seen_by_the_declaration_check(tmp_path):
    table, text = declaring_unit_table(tmp_path, "include/real.h")
    assert cprover_declarations(table) == [f"include/real.h:1: {HAVOC}"]
    assert line_marker_problems(text) == []


def compiled_or_checked(build) -> bool:
    return any(label.startswith((COMPILE_STEP_PREFIX, GCC_CHECK_STEP_PREFIX)) for label in build.argv)


@pytest.mark.usefixtures("needs_cbmc")
def test_a_harness_declaration_of_a_built_in_at_cbmc_s_own_pseudo_file_is_an_error_before_any_tool_reads_it(tmp_path):
    build = built(tally_context(tmp_path, harness=DECLARING_HARNESS, data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"the inductive harness harness/inductive.c (verify build) {LINE_MARKER_RULE}"
    assert [found.rule_id for found in build.problem.diagnostics] == [LINE_MARKER_RULE_ID]
    assert len(build.problem.details) == 1
    assert build.problem.details[0].endswith(f'text under # 1 "{BUILTIN_ADDITIONS}": {NARROW_HAVOC}')
    assert not compiled_or_checked(build)


@pytest.mark.usefixtures("needs_cbmc")
def test_the_declaring_harness_builds_without_a_message_when_the_marker_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "line_marker_problems", lambda pp: [])
    skip_harness_text_comparison(monkeypatch)
    build = built(tally_context(tmp_path, harness=DECLARING_HARNESS, data=tally_spec_data(BELOW)))
    assert build.built, build.problem


@pytest.mark.usefixtures("needs_cbmc")
def test_a_protected_header_declaring_a_built_in_under_a_line_directive_is_reported_for_the_editable_unit(tmp_path):
    header = (TALLY / TALLY_HEADER).read_text(encoding="utf-8").replace("\n#endif", HEADER_DECLARATION + "\n#endif")
    build = built(tally_context(tmp_path, data=tally_spec_data(BELOW), extra={TALLY_HEADER: header}))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"editable code or a header it includes {LINE_MARKER_RULE}"
    assert [found.rule_id for found in build.problem.diagnostics] == [LINE_MARKER_RULE_ID]
    assert len(build.problem.details) == 1
    assert build.problem.details[0].startswith("src/tally.c: preprocessed line ")
    assert build.problem.details[0].endswith(f'text under # 1 "{BUILTIN_ADDITIONS}": {NARROW_HAVOC}')
    assert not compiled_or_checked(build)


@pytest.mark.usefixtures("needs_cbmc")
def test_the_declaring_header_builds_without_a_message_when_the_marker_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "line_marker_problems", lambda pp: [])
    skip_harness_text_comparison(monkeypatch)
    header = (TALLY / TALLY_HEADER).read_text(encoding="utf-8").replace("\n#endif", HEADER_DECLARATION + "\n#endif")
    build = built(tally_context(tmp_path, data=tally_spec_data(BELOW), extra={TALLY_HEADER: header}))
    assert build.built, build.problem


@pytest.mark.parametrize("line", CPROVER_PRAGMAS)
def test_a_cprover_pragma_line_is_reported(line):
    assert problems(f"{line}\n") == [f"preprocessed line {FIRST_TEXT_LINE}: {CPROVER_PRAGMA_KIND}: {line.strip()}"]


@pytest.mark.parametrize("line", OTHER_PRAGMAS)
def test_a_pragma_cbmc_ignores_is_accepted(line):
    assert problems(f"{line}\nint after;\n") == []


def bounds_check_verdict(tmp_path, pragmas: str) -> str:
    text = REAL_UNIT_MARKER + QUIET_HEADER_MARKER + pragmas + BACK_IN_THE_UNIT_MARKER + READ_PAST_THE_END
    (tmp_path / PROBE_UNIT).write_text(text, encoding="utf-8")
    compiled = run_tool([tool("goto-cc"), *GOTO_CC_MACHINE, "-std=gnu11", "-o", PROBE_PROGRAM, PROBE_UNIT], tmp_path)
    assert compiled.returncode == 0, compiled.stderr
    checked = run_tool([tool("cbmc"), PROBE_PROGRAM, BOUNDS_CHECK], tmp_path)
    verdicts = [verdict for verdict in (NOTHING_REPORTED, VIOLATION_REPORTED) if verdict in checked.stdout]
    assert len(verdicts) == 1, checked.stdout[-2000:]
    return verdicts[0]


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("pragmas", [PUSH_AND_DISABLE_BOUNDS, PUSH_AND_DISABLE_BOUNDS_WITH_TABS])
def test_a_cprover_pragma_under_a_header_marker_silences_the_bounds_check_of_the_unit_and_the_rule_reports_it(tmp_path, pragmas):
    assert bounds_check_verdict(tmp_path, pragmas) == NOTHING_REPORTED
    found = line_marker_problems(REAL_UNIT_MARKER + QUIET_HEADER_MARKER + pragmas)
    assert len(found) == pragmas.count("\n") and all(CPROVER_PRAGMA_KIND in problem for problem in found)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("pragmas", ["", LOWER_CASE_PUSH_AND_DISABLE])
def test_cbmc_reports_the_read_past_the_end_without_a_cprover_pragma_and_the_rule_accepts_the_text(tmp_path, pragmas):
    assert bounds_check_verdict(tmp_path, pragmas) == VIOLATION_REPORTED
    assert line_marker_problems(REAL_UNIT_MARKER + QUIET_HEADER_MARKER + pragmas + BACK_IN_THE_UNIT_MARKER + READ_PAST_THE_END) == []


@pytest.mark.usefixtures("needs_cbmc")
def test_the_preprocessor_writes_a_pragma_operator_as_a_cprover_pragma_line(tmp_path):
    (tmp_path / PRAGMA_OPERATOR_SOURCE).write_text(PRAGMA_OPERATORS, encoding="utf-8")
    found = line_marker_problems(cbmc_preprocessed(tmp_path, PRAGMA_OPERATOR_SOURCE))
    assert [problem.split(": ", 1)[1] for problem in found] == [
        f"{CPROVER_PRAGMA_KIND}: #pragma CPROVER check push",
        f'{CPROVER_PRAGMA_KIND}: #pragma CPROVER check disable "bounds"',
    ]


def header_with_cprover_pragmas() -> str:
    return (TALLY / TALLY_HEADER).read_text(encoding="utf-8").replace("\n#endif", HEADER_PRAGMAS + "\n#endif")


@pytest.mark.usefixtures("needs_cbmc")
def test_a_protected_header_with_cprover_pragmas_is_reported_for_the_editable_unit_before_compiling(tmp_path):
    build = built(tally_context(tmp_path, data=tally_spec_data(BELOW), extra={TALLY_HEADER: header_with_cprover_pragmas()}))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"editable code or a header it includes {LINE_MARKER_RULE}"
    assert [found.rule_id for found in build.problem.diagnostics] == [LINE_MARKER_RULE_ID]
    assert [detail.split(": ", 2)[2] for detail in build.problem.details] == [
        f"{CPROVER_PRAGMA_KIND}: #pragma CPROVER check push",
        f'{CPROVER_PRAGMA_KIND}: #pragma CPROVER check disable "bounds"',
    ]
    assert not compiled_or_checked(build)


@pytest.mark.usefixtures("needs_cbmc")
def test_the_header_with_cprover_pragmas_builds_without_a_message_when_the_marker_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "line_marker_problems", lambda pp: [])
    build = built(tally_context(tmp_path, data=tally_spec_data(BELOW), extra={TALLY_HEADER: header_with_cprover_pragmas()}))
    assert build.built, build.problem


def harness_with_pragma_operators() -> str:
    return HARNESS_OPERATORS + (TALLY / "harness" / "branches.c").read_text(encoding="utf-8")


@pytest.mark.usefixtures("needs_cbmc")
def test_pragma_operators_in_the_harness_are_an_error_before_any_tool_reads_it(tmp_path):
    build = built(tally_context(tmp_path, data=tally_spec_data(BELOW), extra={INDUCTIVE_HARNESS: harness_with_pragma_operators()}))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"the inductive harness harness/inductive.c (verify build) {LINE_MARKER_RULE}"
    assert [found.rule_id for found in build.problem.diagnostics] == [LINE_MARKER_RULE_ID]
    assert [detail.split(": ", 1)[1] for detail in build.problem.details] == [
        f"{CPROVER_PRAGMA_KIND}: #pragma CPROVER check push",
        f'{CPROVER_PRAGMA_KIND}: #pragma CPROVER check disable "bounds"',
    ]
    assert not compiled_or_checked(build)


@pytest.mark.usefixtures("needs_cbmc")
def test_the_harness_with_pragma_operators_builds_without_a_message_when_the_marker_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "line_marker_problems", lambda pp: [])
    build = built(tally_context(tmp_path, data=tally_spec_data(BELOW), extra={INDUCTIVE_HARNESS: harness_with_pragma_operators()}))
    assert build.built, build.problem
