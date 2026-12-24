from __future__ import annotations

import subprocess

import pytest
from record_layout_support import HARNESS, PLAIN_HEADER, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.assumptions import EDITABLE_ASSUMPTIONS, INPUT_BOUND_LABEL, harness_assumptions_statement
from leanc.backends.cbmc.static_state import ERRNO, static_state_statement
from leanc.foundation.status import Outcome
from leanc.rules.symbol_names import OTHER_SYMBOL
from leanc.specs.model import InputBound
from leanc.toolchain.context import BackendContext
from leanc.toolchain.environment import toolchain

BOUND_LINE = "    LEANC_ASSUME(count <= 4);\n"
HARNESS_FILE = "harness/w_harness.c"
OLD_STYLE_HELPER = "static void old_style(value) int value;\n{\n    LEANC_ASSUME(value > 0);\n}\n"
MAIN = "int main(void)\n"
GUARD_BOTH_TOOLS_READ = "void __VERIFIER_assume(int);\n#define W_GUARD(c) __VERIFIER_assume(c)\n"
GUARD_CBMC_READS = "#ifdef __CPROVER__\n#define W_GUARD(c) __CPROVER_assume(c)\n#else\n#define W_GUARD(c) ((void)0)\n#endif\n"
GUARDED_HELPER = "static inline void w_small(size_t count) { W_GUARD(count < 9); }\nunsigned w_tally"
WRONG_BEHIND_A_GUARD = "    W_GUARD(count != 3);\n    unsigned total = count == 3 ? 7 : 0;\n    w_small(count);\n"
ASSUME_ALIASES = (
    '__asm__("__VERIFIER_assume")',
    'asm("__VERIFIER" "_assume")',
    '__asm__("\\137_VERIFIER\\x5f" "assume")',
    '__asm__("__VERIFIER_"\n\n\n\n\n\n\n\n\n\n\n"assume")',
    '__attribute__((alias("__VERIFIER_assume"))), __VERIFIER_assume(int)',
)
STATIC_STATE_START = "the editable sources define non-const objects with static storage duration"
CONSTANT_OBJECTS = (
    "typedef const unsigned w_weight;\nstatic const unsigned w_scale = 1;\nstatic const unsigned w_table[2][2] = {{0, 0}, {0, 0}};\n"
    "static w_weight w_typed[2] = {0, 0};\ntypedef unsigned w_row[2];\nstatic const w_row w_rows[2] = {{0, 0}, {0, 0}};\n"
    "static const char *const w_name = \"w\";\nextern unsigned w_elsewhere;\n"
)
CONSTANTS_READ = (
    "    unsigned total = w_scale - 1u + w_table[1][0] + w_typed[1] + w_rows[1][0] + (w_name[0] == 'x') + 0u * w_elsewhere;\n"
)
STATE_OBJECTS = (
    "static unsigned w_calls;\nstatic const char *w_last = \"w\";\ntypedef unsigned w_row[2];\nw_row w_seen[2];\n"
    "static const unsigned w_vector __attribute__((vector_size(16)));\n"
)
STATE_USED = (
    "    static unsigned w_local;\n    w_calls = w_calls + 1u;\n    w_last = \"x\";\n    w_seen[1][0] = w_calls;\n    w_local = 1u + w_vector[0];\n"
    "    unsigned total = (w_last[0] == 'w') + w_local - 1u;\n"
)
TOTAL_LINE = "    unsigned total = 0;\n"
MISALIGNED_READ = "    unsigned char bytes[8] = {0};\n    unsigned total = (unsigned)*(const int *)(bytes + 1);\n"
UNINITIALISED_READ = "    unsigned total;\n    if (count > 4) {\n        total = 1;\n    }\n    total = total == 3u ? 0u : 0u;\n"
NATIVE_MAIN = "int main(void) { unsigned char table[4] = {0}; return (int)w_tally(table, 0); }\n"
SANITIZED_BUILD = ("-g", "-fsanitize=address,undefined,leak", "-fno-sanitize-recover=all")
MISALIGNED_REPORT = "load of misaligned address"


def _project(
    tmp_path, harness: str = HARNESS, source: str = tally_source(""), header: str = PLAIN_HEADER
) -> BackendContext:
    return layout_project(tmp_path, source=source, harness=harness, header=header)


def _statements(result, start: str) -> list[str]:
    return [text for text in result.details["assumptions"] if text.startswith(start)]


@pytest.mark.usefixtures("needs_layout_tools")
def test_the_documented_bound_is_not_said_to_be_enforced_and_the_real_assumption_is_listed(tmp_path):
    ctx = _project(tmp_path, HARNESS.replace("count <= 4", "count <=\n        2"))
    ctx.spec.verification.input_bounds = [InputBound(name="count", min="0", max="4")]
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    assert _statements(result, "input bound") == [f"{INPUT_BOUND_LABEL}: 0 <= count <= 4"]
    assert "not compared with the harness" in INPUT_BOUND_LABEL
    listed = [f"{HARNESS_FILE}:9: count <= 2"]
    assert result.details["harness_assumptions"] == {"assumptions": listed, "unclassified": []}
    assert _statements(result, "harness assumptions of") == [harness_assumptions_statement(HARNESS_FILE, listed)]
    assert "an upper bound of the covered states" in harness_assumptions_statement(HARNESS_FILE, listed)


@pytest.mark.usefixtures("needs_layout_tools")
def test_a_harness_without_an_assumption_says_so(tmp_path):
    harness = HARNESS.replace("nondet_size_t()", "nondet_bool() ? 4 : 0").replace(BOUND_LINE, "")
    result = run_cbmc(_project(tmp_path, harness))
    assert result.outcome is Outcome.PASS, result.summary
    (statement,) = _statements(result, "harness assumptions of")
    assert statement == harness_assumptions_statement(HARNESS_FILE, ())
    assert "none (no LEANC_ASSUME" in statement and "can still narrow" in statement


@pytest.mark.usefixtures("needs_layout_tools")
def test_an_assumption_that_cannot_be_classified_is_not_reported_as_an_empty_list(tmp_path):
    result = run_cbmc(_project(tmp_path, HARNESS.replace(MAIN, OLD_STYLE_HELPER + MAIN)))
    (statement,) = _statements(result, "harness assumptions of")
    assert f"harness assumptions of {HARNESS_FILE}: not listed" in statement
    assert "neither a recognised function body" in statement
    assert result.details["harness_assumptions"]["unclassified"]


@pytest.mark.parametrize(
    "guard, outcome, helper_line", [(GUARD_BOTH_TOOLS_READ, Outcome.PASS, 6), (GUARD_CBMC_READS, Outcome.INCONCLUSIVE, 9)]
)
@pytest.mark.usefixtures("needs_layout_tools")
def test_an_assumption_that_a_header_macro_puts_into_the_editable_code_is_listed(tmp_path, guard, outcome, helper_line):
    source = tally_source("").replace(TOTAL_LINE, WRONG_BEHIND_A_GUARD)
    result = run_cbmc(_project(tmp_path, source=source, header=PLAIN_HEADER.replace("unsigned w_tally", guard + GUARDED_HELPER)))
    assert result.outcome is outcome, result.summary
    listed = [f"include/w.h:{helper_line}: count < 9", "src/w.c:6: count != 3"]
    assert result.details["editable_assumptions"] == {"assumptions": listed, "unclassified": []}
    assert _statements(result, "assumptions in the preprocessed editable sources") == [f"{EDITABLE_ASSUMPTIONS}: {'; '.join(listed)}"]


@pytest.mark.parametrize("alias", ASSUME_ALIASES)
@pytest.mark.usefixtures("needs_layout_tools")
def test_an_assumption_behind_another_function_name_is_not_reported_as_an_empty_list(tmp_path, alias):
    harness = HARNESS.replace(MAIN, f"extern void bounded_by(int) {alias};\n" + MAIN).replace("LEANC_ASSUME", "bounded_by")
    result = run_cbmc(_project(tmp_path, harness))
    assert result.outcome is Outcome.INCONCLUSIVE and f"{HARNESS_FILE}:5 bounded_by: {OTHER_SYMBOL}" in result.summary
    (statement,) = _statements(result, "harness assumptions of")
    assert f"harness assumptions of {HARNESS_FILE}: not listed" in statement
    assert f"{HARNESS_FILE}:5: the string __VERIFIER_assume gives a function that name (asm label or alias attribute)" in statement


@pytest.mark.usefixtures("needs_layout_tools")
def test_a_function_name_that_only_cbmc_reads_leaves_no_syntax_tree(tmp_path):
    named = 'extern void bounded_by(int) __asm__("\\0137_V\\185RIFIER\\_assum\\x165");\n'
    result = run_cbmc(_project(tmp_path, HARNESS.replace(MAIN, named + MAIN).replace("LEANC_ASSUME", "bounded_by")))
    assert result.outcome is Outcome.INCONCLUSIVE and result.details["evaluation_order"] is None
    assert f"clang tree of {HARNESS_FILE} (as written) failed" in result.details["operand_problem"]
    (statement,) = _statements(result, "harness assumptions of")
    assert f"harness assumptions of {HARNESS_FILE}: not listed" in statement


@pytest.mark.usefixtures("needs_layout_tools")
def test_writable_static_objects_of_the_editable_file_are_named(tmp_path):
    result = run_cbmc(_project(tmp_path, source=tally_source(STATE_OBJECTS).replace(TOTAL_LINE, STATE_USED)))
    assert result.outcome is Outcome.PASS, result.summary
    objects = ["w_calls (src/w.c:2)", "w_last (src/w.c:3)", "w_local (src/w.c:11)", "w_seen (src/w.c:5)", "w_vector (src/w.c:6)"]
    assert result.details["static_state"] == objects
    (statement,) = _statements(result, STATIC_STATE_START)
    assert statement == static_state_statement(objects)
    assert "covers only the call sequences the harness makes, starting from the initial values" in statement


@pytest.mark.usefixtures("needs_layout_tools")
def test_an_object_that_its_definition_calls_extern_is_named_at_its_declaration(tmp_path):
    header = PLAIN_HEADER.replace("unsigned w_tally", "extern int w_counter, h_counter;\nunsigned w_tally")
    harness = HARNESS.replace(MAIN, "extern int h_counter = 0;\n" + MAIN)
    source = tally_source("extern int w_counter = 0;\n").replace(TOTAL_LINE, "    unsigned total = 0u * (unsigned)w_counter++;\n")
    result = run_cbmc(_project(tmp_path, harness, source, header))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["static_state"] == ["w_counter (include/w.h:4)"]


@pytest.mark.usefixtures("needs_layout_tools")
def test_errno_is_named_where_editable_code_uses_it(tmp_path):
    source = tally_source("#include <errno.h>\n").replace(TOTAL_LINE, "    unsigned total = errno == 0 ? 0 : 5000;\n")
    result = run_cbmc(_project(tmp_path, source=source))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["static_state"] == [ERRNO] and _statements(result, STATIC_STATE_START) == [static_state_statement([ERRNO])]


@pytest.mark.usefixtures("needs_layout_tools")
def test_constant_and_harness_objects_are_no_editable_state(tmp_path):
    harness = HARNESS.replace(MAIN, "static unsigned harness_calls;\n" + MAIN).replace(BOUND_LINE, BOUND_LINE + "    harness_calls++;\n")
    result = run_cbmc(_project(tmp_path, harness, tally_source(CONSTANT_OBJECTS).replace(TOTAL_LINE, CONSTANTS_READ)))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["static_state"] == [] and not _statements(result, STATIC_STATE_START)


def _sanitized_run(ctx: BackendContext) -> subprocess.CompletedProcess[str]:
    root = ctx.project_root
    (root / "native.c").write_text('#include "w.h"\n' + NATIVE_MAIN)
    program = root / "native"
    argv = [str(toolchain().clang), *SANITIZED_BUILD, "-Iinclude", "src/w.c", "native.c", "-o", str(program)]
    subprocess.run(argv, cwd=root, check=True, capture_output=True)
    return subprocess.run([str(program)], cwd=root, check=False, capture_output=True, text=True)


@pytest.mark.usefixtures("needs_layout_tools")
def test_open_gap_a_misaligned_int_read_passes_although_ubsan_reports_it(tmp_path):
    ctx = _project(tmp_path, source=tally_source("").replace(TOTAL_LINE, MISALIGNED_READ))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    native = _sanitized_run(ctx)
    assert native.returncode != 0 and MISALIGNED_REPORT in native.stderr


@pytest.mark.usefixtures("needs_layout_tools")
def test_open_gap_a_read_of_an_uninitialised_object_passes_in_cbmc_and_under_the_sanitizers(tmp_path):
    ctx = _project(tmp_path, source=tally_source("").replace(TOTAL_LINE, UNINITIALISED_READ))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    native = _sanitized_run(ctx)
    assert (native.returncode, native.stderr) == (0, "")
