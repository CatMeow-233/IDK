from __future__ import annotations

import re
import time
from dataclasses import replace
from pathlib import Path

import pytest
from cbmc_support import make_cbmc_project
from record_layout_support import HARNESS as HARNESS_OF_THE_PLACED, SOURCE_FILE, layout_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.argv import MODES, MODES_WITH_THE_TEXT_SCANS, VACUITY_MODES
from leanc.backends.cbmc.library_models import array_check_model, for_the_probes, library_models, model_sections
from leanc.backends.cbmc.listed_blocks import without_hidden_zeros
from leanc.backends.cbmc.preprocess import NOT_UTF8_OUTPUT, PREPROCESSED_TEXT_RULE_ID, SILENT_PREPROCESSING_FAILURE
from leanc.backends.cbmc.program_inputs import (
    BUILD_SUBDIR, CONVERTED_SUFFIX, LIBRARY_UNIT, ProgramInputs, _collision, _target, _Unit, texts_that_note_sizes, with_library_models,
)
from leanc.backends.cbmc.symbol_table import CPROVER_DECLARATION_RULE
from leanc.backends.cbmc.vacuity_sites import SITE_ID_INFIX
from leanc.foundation.status import Outcome, Status
from leanc.rules.array_check_functions import ARRAY_TAKEN, NOTES_FOR_THE_CHECKS, POINTER_TAKEN
from leanc.rules.library_models import TEXT_ENDS
from leanc.toolchain.context import BackendContext

pytestmark = pytest.mark.usefixtures("needs_cbmc")

ENOUGH_UNWIND = 10
RAW_VERIFY_OUTPUT = "../../raw/cbmc-verify.json"
PINNED_DATE_TIME = '"Jan  1 1970" " " "00:00:00"'
SECOND_DAY_EPOCH_S = 86400 + 3600
SECOND_DAY_DATE_TIME = '"Jan  2 1970" " " "01:00:00"'
PREPROCESSED_HARNESS = "harness/h.i"
VACUITY_HARNESS_WITH_UNIONS = f"vacuity{CONVERTED_SUFFIX}/{PREPROCESSED_HARNESS}"
SHADOW_FORMS = ["param", "local", "function_param", "file_scope", "file_object"]
MODE_DIRS = {"verify": "verify", "vacuity": "vacuity", "coverage": "verify"}
EDITABLE = "src/impl.c"
HARNESS = "harness/h.c"
ABSENT_HEADER = "leanc_absent_project_header.h"
MISSING_TAIL_INCLUDE = f'#include "{ABSENT_HEADER}"\n'.encode()
ERROR_DIRECTIVE = b"#error leanc stops here\n"
LATIN1_LITERAL = b'static const char leanc_tag[] = "\xe9";\n'
SHADOWING_STRING_H = "#include_next <string.h>\n#define __CPROVER_precondition(c, m) ((void)0)\n"
OVERLAPPING_COPY = (
    '#include <string.h>\n#include "cbmc_fx.h"\n\n'
    "int add(int a, int b)\n{\n    char buf[8] = {0};\n    memcpy(buf + 1, buf, 4);\n    return (a & 1) + (b & 1) + buf[0];\n}\n"
)
OVERLAPPING_COPY_LINE = 7
ADDED_CHECK_RE = re.compile(r"^_Bool (__VERIFIER_\w+)\([^)]*\)\n\{\n(.*?)^\}$", re.M | re.S)
HOLDS = "__CPROVER_HIDE:;\n    return 1;\n"
NOTE_RE = re.compile(r"^void (__VERIFIER_\w+)\([^)]*\)\n\{\n(.*?)^\}$", re.M | re.S)
WRITTEN_RE = re.compile(r"^ +(\w+)(?:\[\w+\]|\.\w+)* =", re.M)
STATE_OF_THE_CHECKS = "__CPROVER_lean_c_"
ARRAY_CHECKS = "+array_checks"
PLACED = (
    '#include "w.h"\n#include <string.h>\nstruct line { char name[4], full[8]; };\n'
    "static char *place(struct line *line, int is_full)\n{\n    return is_full ? line->full : line->name;\n}\n"
    "static void put(char *to, const unsigned char *from, size_t size)\n{\n    memcpy(to, from, size);\n}\n"
    "unsigned w_tally(const unsigned char *table, size_t count)\n{\n    struct line line = {{0}, {0}};\n"
    "    put(place(&line, count == 1), table, count);\n    if (line.full[0] != (count == 1 ? (char)table[0] : 0)) {\n"
    "        return 9999;\n    }\n    return count;\n}\n"
)
NEVER_REACHED = PLACED[: PLACED.index("return 9999")].count("\n") + 1


def _context(tmp_path: Path, harness: str, **verification) -> BackendContext:
    return make_cbmc_project(
        tmp_path, src="count_zeros", harness=harness, function="count_zeros", unwind=ENOUGH_UNWIND, **verification
    )


def _units(argv: list[str]) -> list[str]:
    return [arg for arg in argv if arg.endswith(".i")]


def _preprocessed_harnesses(ctx: BackendContext) -> list[str]:
    found = [list((ctx.build_dir / BUILD_SUBDIR).glob(f"{mode}*/{PREPROCESSED_HARNESS}")) for mode in ("verify", "vacuity")]
    assert all(found), found
    return [path.read_text(encoding="utf-8") for paths in found for path in paths]


def test_every_cbmc_run_reads_only_the_preprocessed_units_of_its_mode(tmp_path):
    ctx = _context(tmp_path, "count_zeros_harness", coverage=True)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    root = (ctx.build_dir / BUILD_SUBDIR).resolve()
    for mode, argv in result.details["argv"].items():
        directory, of_a_unit_with_unions = root / MODE_DIRS[mode], root / f"{MODE_DIRS[mode]}{CONVERTED_SUFFIX}"
        assert _units(argv) == [str(directory / "src/impl.i"), str(of_a_unit_with_unions / PREPROCESSED_HARNESS), str(root / LIBRARY_UNIT)], mode
        assert "src/impl.c" not in argv and "harness/h.c" not in argv
    vacuity_harness = (root / VACUITY_HARNESS_WITH_UNIONS).read_text(encoding="utf-8")
    assert '__CPROVER_assert(0, "leanc_reach:" "after_call")' in vacuity_harness
    assert "leanc_reach" not in (root / "verify" / PREPROCESSED_HARNESS).read_text(encoding="utf-8")


def test_only_the_verify_runs_and_the_search_for_bounds_scan_the_texts_that_the_calls_check(tmp_path):
    ctx = _context(tmp_path, "count_zeros_harness")
    prepared = ProgramInputs(as_preprocessed=(), verify=("verify.i",), vacuity=("vacuity.i",), sites=(), library=("other.i",))
    for functions, reads_another_text in (({"puts", TEXT_ENDS}, True), ({"puts"}, False)):
        text = library_models(functions, (), malloc_may_fail=False, objects=lambda: None).text
        inputs = with_library_models(ctx, prepared, text)
        texts = {mode: [Path(unit).read_text(encoding="utf-8") for unit in inputs.for_mode(mode)[2:]] for mode in MODES}
        assert {mode: inputs.for_mode(mode)[:2] for mode in MODES} == {mode: ("vacuity.i" if mode in VACUITY_MODES else "verify.i", "other.i") for mode in MODES}
        assert all((text in read) == (mode in MODES_WITH_THE_TEXT_SCANS or not reads_another_text) for mode, read in texts.items())
        assert {_with_the_checks_of(text, read) for [read] in texts.values()} == {text}


def test_inputs_that_are_put_back_read_the_models_of_the_present_blocks(tmp_path):
    ctx = _context(tmp_path, "count_zeros_harness")
    prepared = ProgramInputs(as_preprocessed=(), verify=("verify.i",), vacuity=("vacuity.i",), sites=())
    cleared, plain = (library_models({name}, (), malloc_may_fail=False, objects=lambda: None).text for name in ("calloc", "malloc"))
    earlier = with_library_models(ctx, prepared, cleared)
    for text in (cleared, plain, cleared):
        assert with_library_models(ctx, replace(earlier, zeros_are_known=True), text).zeros_are_known is None
        for zeros_are_known, expected in ((None, text), (False, text), (True, without_hidden_zeros(text))):
            models = {replace(earlier, zeros_are_known=zeros_are_known).for_mode(mode)[-1] for mode in MODES}
            assert {Path(path).read_text(encoding="utf-8") for path in models} == {expected}


def test_the_probes_read_the_shorter_checks_beside_known_zeros_too(tmp_path):
    ctx = _context(tmp_path, "count_zeros_harness")
    prepared = ProgramInputs(as_preprocessed=(), verify=("verify.i",), vacuity=("vacuity.i",), sites=())
    text = library_models({"calloc", "puts", TEXT_ENDS}, (), malloc_may_fail=False, objects=lambda: None).text
    known = without_hidden_zeros(text)
    inputs = replace(with_library_models(ctx, prepared, text), zeros_are_known=True)
    assert len({text, known, for_the_probes(known)}) == 3
    read = {mode: Path(inputs.for_mode(mode)[-1]).read_text(encoding="utf-8") for mode in MODES}
    assert read == {mode: known if mode in MODES_WITH_THE_TEXT_SCANS else for_the_probes(known) for mode in MODES}


def test_the_search_for_block_sizes_reads_the_checks_as_the_probes_do(tmp_path):
    ctx = _context(tmp_path, "count_zeros_harness")
    prepared = ProgramInputs(
        as_preprocessed=(), verify=("verify.i",), vacuity=("vacuity.i",), sites=(), library=("arrays.i", "other.i"), read_by_the_probes={"arrays.i": "short.i"},
    )
    text = library_models({"puts", TEXT_ENDS}, (), malloc_may_fail=False, objects=lambda: None).text
    *units, models = texts_that_note_sizes(ctx, with_library_models(ctx, prepared, "the models of the verify run"), text)
    assert units == ["verify.i", "short.i", "other.i"] and Path(models).read_text(encoding="utf-8") == for_the_probes(text) != text


def _with_the_checks_of(text: str, read: str) -> str:
    checks = {check[1]: check[0] for check in ADDED_CHECK_RE.finditer(text)}
    return ADDED_CHECK_RE.sub(lambda check: checks[check[1]] if check[2] == HOLDS else check[0], read)


def test_the_probes_read_every_check_of_an_array_as_one_that_holds():
    checks = array_check_model()
    of_the_probes = for_the_probes(checks)
    bodies = {check[1]: check[2] for check in ADDED_CHECK_RE.finditer(of_the_probes)}
    assert sorted(bodies) == sorted(re.findall(r"^_Bool (\w+)\(", checks, re.M)) and set(bodies.values()) == {HOLDS}
    assert len(bodies) > 5 and _with_the_checks_of(NOTE_RE.sub("", checks), NOTE_RE.sub("", of_the_probes)) == NOTE_RE.sub("", checks)
    assert [name for name, model in model_sections().items() if for_the_probes(model) != model] == [TEXT_ENDS]


def test_the_probes_skip_what_only_the_checks_read_and_keep_the_place_that_a_function_takes():
    notes, of_the_probes = (dict(NOTE_RE.findall(text)) for text in (array_check_model(), for_the_probes(array_check_model())))
    skipped = {name for name, body in of_the_probes.items() if body == "__CPROVER_HIDE:;\n"}
    assert skipped == set(NOTES_FOR_THE_CHECKS) and {name: body for name, body in notes.items() if name not in skipped} == {
        name: body for name, body in of_the_probes.items() if name not in skipped
    }
    assert all(place.startswith(STATE_OF_THE_CHECKS) for body in notes.values() for place in WRITTEN_RE.findall(body))
    places = {ARRAY_TAKEN, POINTER_TAKEN}
    assert skipped.isdisjoint(places | {name for name in notes for place in places if f"{name}(" in notes[place]})


@pytest.mark.usefixtures("needs_layout_tools")
def test_the_probes_run_the_program_with_the_place_that_a_helper_returns(tmp_path):
    ctx = layout_project(tmp_path, source=PLACED, harness=HARNESS_OF_THE_PLACED)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    read = {mode: [Path(unit).name for unit in _units(argv) if ARRAY_CHECKS in unit] for mode, argv in result.details["argv"].items()}
    assert read == {"verify": ["+array_checks.i"], "vacuity": ["+array_checks_of_the_probes.i"], "coverage": ["+array_checks_of_the_probes.i"]}
    assert result.details["unreached_code"]["files"] == {SOURCE_FILE: {"functions": [], "lines": [NEVER_REACHED]}}


def test_a_harness_armed_by_the_raw_verify_output_sees_the_state_before_the_verify_run(tmp_path):
    ctx = _context(tmp_path, "count_zeros_raw_output_harness")
    result = run_cbmc(ctx)
    raw_output = (ctx.snapshot_dir / "harness" / RAW_VERIFY_OUTPUT).resolve()
    assert raw_output == (ctx.raw_dir / "cbmc-verify.json").resolve() and raw_output.is_file()
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    assert result.details["vacuity"]["probes"] == {"after_call": False}
    assert "if (0)" in (ctx.build_dir / BUILD_SUBDIR / VACUITY_HARNESS_WITH_UNIONS).read_text(encoding="utf-8")


def test_the_build_clock_is_pinned_in_every_preprocessed_text(tmp_path):
    ctx = _context(tmp_path, "count_zeros_build_time_harness")
    ctx.build_epoch_s = 0
    result = run_cbmc(ctx)
    assert all(PINNED_DATE_TIME in text for text in _preprocessed_harnesses(ctx))
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    assert result.details["vacuity"]["probes"] == {"after_call": False}


@pytest.mark.parametrize("form", SHADOW_FORMS)
def test_a_harness_that_declares_a_cprover_name_is_an_error(tmp_path, form):
    result = run_cbmc(_context(tmp_path, f"count_zeros_shadow_{form}_harness"))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert CPROVER_DECLARATION_RULE in result.summary and "__CPROVER_assert" in result.summary
    assert "vacuity" not in result.details["argv"]
    assert {diagnostic.rule_id for diagnostic in result.diagnostics} == {"cprover-declaration"}


def test_a_probe_site_that_cbmc_does_not_report_is_a_vacuous_harness(tmp_path):
    result = run_cbmc(_context(tmp_path, "count_zeros_dead_probe_harness"))
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    vacuity = result.details["vacuity"]
    assert vacuity["status"] == "vacuous" and vacuity["sites"] == 2
    assert vacuity["unreported_sites"] == ['LEANC_REACH("dead") at harness/h.c:13']
    (failure,) = result.failures
    assert failure.id == f"cbmc:vacuity:dead{SITE_ID_INFIX}harness/h.c:13" and failure.kind == "vacuity"
    assert "1 LEANC_REACH site(s) of the vacuity program not reported by CBMC" in result.summary


def test_the_control_harness_reports_every_site(tmp_path):
    result = run_cbmc(_context(tmp_path, "count_zeros_harness"))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["vacuity"]["sites"] == 1 and result.details["vacuity"]["unreported_sites"] == []


def _appended(tmp_path: Path, rel: str, tail: bytes) -> BackendContext:
    ctx = _context(tmp_path, "count_zeros_harness")
    path = ctx.snapshot_dir / rel
    path.write_bytes(path.read_bytes() + tail)
    return ctx


@pytest.mark.parametrize(
    "rel, tail, rule",
    [
        (EDITABLE, MISSING_TAIL_INCLUDE, SILENT_PREPROCESSING_FAILURE),
        (HARNESS, MISSING_TAIL_INCLUDE, SILENT_PREPROCESSING_FAILURE),
        (EDITABLE, ERROR_DIRECTIVE, SILENT_PREPROCESSING_FAILURE),
        (EDITABLE, LATIN1_LITERAL, NOT_UTF8_OUTPUT),
    ],
)
def test_a_source_that_cbmc_preprocesses_with_exit_code_zero_but_not_faithfully_is_an_error(tmp_path, rel, tail, rule):
    result = run_cbmc(_appended(tmp_path, rel, tail))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert f"cbmc --preprocess of {rel} {rule}" in result.summary
    assert [found.rule_id for found in result.diagnostics] == [PREPROCESSED_TEXT_RULE_ID]
    assert "verify" not in result.details["argv"]


def test_two_files_that_would_share_a_preprocessed_file_are_an_error():
    def units(*sources: str) -> list[_Unit]:
        return [_Unit("editable source", source, _target(source), "", None) for source in sources]

    problem = _collision(units("src/a.c", "harness/a.c", "src/a.inc"))
    assert problem.outcome is Outcome.ERROR and "src/a.c and src/a.inc would share the preprocessed file src/a.i" in problem.summary
    assert [found.rule_id for found in problem.diagnostics] == ["unit-path"]
    assert _collision(units("src/a.c", "harness/a.c")) is None


def test_the_silent_failure_names_the_preprocessor_error(tmp_path):
    result = run_cbmc(_appended(tmp_path, EDITABLE, MISSING_TAIL_INCLUDE))
    assert f"fatal error: {ABSENT_HEADER}" in result.summary


def test_a_project_header_cannot_reach_the_library_models_of_the_preprocessed_runs(tmp_path):
    ctx = make_cbmc_project(tmp_path, src="add", harness="add_harness", function="add")
    (ctx.snapshot_dir / "include" / "string.h").write_text(SHADOWING_STRING_H)
    (ctx.snapshot_dir / EDITABLE).write_text(OVERLAPPING_COPY)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.FAIL, result.summary
    assert any("precondition" in failure.id for failure in result.failures), [failure.id for failure in result.failures]


def test_a_violated_precondition_of_an_own_model_names_its_text_and_the_line_of_the_call(tmp_path):
    ctx = make_cbmc_project(tmp_path, src="add", harness="add_harness", function="add")
    (ctx.snapshot_dir / EDITABLE).write_text(OVERLAPPING_COPY)
    result = run_cbmc(ctx)
    assert result.details["library_models"]["own"] == ["memcpy"]
    (failure,) = [failure for failure in result.failures if "precondition" in failure.id]
    assert "memcpy src/dst overlap" in failure.description
    assert (failure.location.file, failure.location.line) == (EDITABLE, OVERLAPPING_COPY_LINE)


def test_the_preprocessed_texts_read_the_run_clock_of_the_context(tmp_path):
    ctx = _context(tmp_path, "count_zeros_build_time_harness")
    assert abs(ctx.build_epoch_s - time.time()) < 3600
    ctx.build_epoch_s = SECOND_DAY_EPOCH_S
    run_cbmc(ctx)
    assert all(SECOND_DAY_DATE_TIME in text for text in _preprocessed_harnesses(ctx))
