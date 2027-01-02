from __future__ import annotations

import pytest
from record_layout_support import (
    EVERY_OBJECT,
    PROBED_OBJECT,
    SOURCE_FILE,
    held_layout_problem,
    layout_project,
    names_the_layout_rule,
    rewrite_dumps,
    rewrite_record_listings,
    stall_dumps,
    tally_source,
    write_no_debug_objects,
)

from leanc.backends.cbmc import record_layouts, run_cbmc
from leanc.backends.cbmc.gate import RECORD_LAYOUT_PROBLEM
from leanc.backends.cbmc.record_layouts import DEBUG_INFO_FLAGS, LISTING_OBJECT_DIR, RECORD_CENSUS_RULE_ID, RECORD_LAYOUT_RULE_ID
from leanc.backends.dwarf_records import ClangRecords
from leanc.backends.layout_dump import LAYOUT_DUMP_FLAGS
from leanc.foundation.runner import WALL_SECONDS_PER_CPU_SECOND
from leanc.foundation.status import Outcome
from leanc.rules.line_control import LineControlNames
from leanc.rules.record_layout import RecordSet

PLAIN_RECORD = "struct w_frame { int a; char b; };\nstatic struct w_frame keep;"
PLAIN_INDEX = "keep.b"
DEBUG_COMPILES_PER_UNIT = 3
SHORT_GATE_TIMEOUT_S = 2
STALL_S = 600
LISTING_OPTION_PREFIX = "-fdump-record-layouts"
UNCHANGED = "-e 's#DW_TAG_nothing#DW_TAG_nothing#'"
UNREADABLE_LINE = 7
OWN_ENTRIES_LINES = 18
UNREADABLE = "cannot be read: "
REWRITTEN_LISTINGS = {
    "nothing listed": ("cat > /dev/null", "does not hold struct __NSConstantString_tag, a record clang declares itself in every x86-64 unit"),
    "last line missing": ("sed '$d'", f"{UNREADABLE}clang's record layout dump ends inside an entry"),
    "cut inside the second entry": ("head -n 12", f"{UNREADABLE}clang's record layout dump ends inside an entry"),
    "cut after the records clang declares itself": (f"head -n {OWN_ENTRIES_LINES}", "do not match one for one"),
}
REWRITTEN_DUMPS = {
    "compilation directory outside the snapshot": (
        r"""-e 's#\(DW_AT_comp_dir[[:space:]]*\)("[^"]*")#\1("/elsewhere")#'""",
        EVERY_OBJECT,
        f"the debug-info compile of {SOURCE_FILE} records the compilation directory /elsewhere, not the project snapshot",
    ),
    "unit named after another source": (
        rf"""-e 's#\(DW_AT_name[[:space:]]*\)("{SOURCE_FILE}")#\1("src/other.c")#'""",
        EVERY_OBJECT,
        f"the debug-info compile of {SOURCE_FILE} names its unit src/other.c, not {SOURCE_FILE}",
    ),
    "record placed in a file no line marker names": (
        rf"""-e 's#\(DW_AT_decl_file[[:space:]]*\)("\([^"]*\)/{SOURCE_FILE}")#\1("\2/src/ghost.c")#'""",
        EVERY_OBJECT,
        "/src/ghost.c, a file no line marker of the unit names",
    ),
    "probed compile with another record size": (
        r"""-e 's#\(DW_AT_byte_size[[:space:]]*\)(0x08)#\1(0x10)#'""",
        PROBED_OBJECT,
        f"holds other records than the compile of the source itself (struct w_frame at {SOURCE_FILE}:2)",
    ),
    "probed compile without a compile unit": (
        "-n -e '1,3p'",
        PROBED_OBJECT,
        "holds no compile unit, although it defines the layout probe",
    ),
    "dump line of an unknown shape": (
        "-e '$a garbage'",
        EVERY_OBJECT,
        f"llvm-dwarfdump of the debug-info compile of {SOURCE_FILE} {UNREADABLE}line",
    ),
}


def _project(tmp_path, declarations=PLAIN_RECORD, index=PLAIN_INDEX, flags=()):
    return layout_project(tmp_path, source=tally_source(declarations, index), flags=flags)


def _error(res, fragment, *rule_ids):
    assert res.outcome is Outcome.ERROR, res.summary
    assert fragment in res.summary, res.summary
    assert "record_layouts" not in res.details
    names_the_layout_rule(res, *rule_ids)


def _rule_unless_unreadable(fragment, rule_id):
    return [] if UNREADABLE in fragment else [rule_id]


def test_a_dump_passed_through_unchanged_is_accepted(tmp_path, needs_layout_tools):
    ctx = _project(tmp_path)
    rewrite_dumps(ctx, UNCHANGED)
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.PASS, res.summary
    counts = res.details["record_layouts"][SOURCE_FILE]
    assert counts["alignment_probes"] == 1 and counts["probes"] >= 1
    assert counts["cbmc_records"] >= 2 and counts["clang_records"] >= 2


@pytest.mark.parametrize("name", REWRITTEN_DUMPS)
def test_debug_information_the_step_cannot_attribute_is_an_error(tmp_path, needs_layout_tools, name):
    expression, only, fragment = REWRITTEN_DUMPS[name]
    ctx = _project(tmp_path)
    rewrite_dumps(ctx, expression, only)
    _error(run_cbmc(ctx), fragment, *_rule_unless_unreadable(fragment, RECORD_LAYOUT_RULE_ID))


@pytest.mark.parametrize("name", REWRITTEN_LISTINGS)
def test_a_record_listing_that_is_not_whole_is_an_error(tmp_path, needs_layout_tools, name):
    rewriter, fragment = REWRITTEN_LISTINGS[name]
    ctx = _project(tmp_path)
    rewrite_record_listings(ctx, rewriter)
    _error(run_cbmc(ctx), fragment, *_rule_unless_unreadable(fragment, RECORD_CENSUS_RULE_ID))


def test_a_record_listing_passed_through_unchanged_is_accepted(tmp_path, needs_layout_tools):
    ctx = _project(tmp_path)
    rewrite_record_listings(ctx, "cat")
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.PASS, res.summary


def test_a_compile_that_writes_no_object_is_an_error(tmp_path, needs_layout_tools):
    ctx = _project(tmp_path)
    write_no_debug_objects(ctx)
    _error(run_cbmc(ctx), f"the debug-info compile of {SOURCE_FILE} wrote no object file")


def test_a_tool_run_of_the_step_that_times_out_is_a_timeout_in_place_of_the_pass(tmp_path, needs_layout_tools):
    ctx = layout_project(tmp_path, source=tally_source(PLAIN_RECORD, PLAIN_INDEX), timeout_s=SHORT_GATE_TIMEOUT_S)
    stall_dumps(ctx, STALL_S)
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.TIMEOUT, res.summary
    held_layout_problem(res, f"timed out after {WALL_SECONDS_PER_CPU_SECOND * SHORT_GATE_TIMEOUT_S} s of wall-clock time")
    assert res.summary == res.details[RECORD_LAYOUT_PROBLEM]


def test_without_the_stalled_tool_the_project_passes_within_the_same_time_limit(tmp_path, needs_layout_tools):
    ctx = layout_project(tmp_path, source=tally_source(PLAIN_RECORD, PLAIN_INDEX), timeout_s=SHORT_GATE_TIMEOUT_S)
    assert run_cbmc(ctx).outcome is Outcome.PASS


def test_a_line_control_outside_the_plain_shape_is_an_error(tmp_path, needs_layout_tools, monkeypatch):
    names = LineControlNames(frozenset(), (UNREADABLE_LINE,))
    monkeypatch.setattr(record_layouts, "line_control_names", lambda text: names)
    fragment = f"line {UNREADABLE_LINE} of clang's preprocessed text of {SOURCE_FILE} names a file with a control character"
    _error(run_cbmc(_project(tmp_path)), fragment, RECORD_LAYOUT_RULE_ID)


def test_a_tag_only_clang_declares_is_an_error_when_the_project_names_it(tmp_path, needs_layout_tools):
    ctx = _project(tmp_path, "#include <stdatomic.h>\nstatic struct atomic_flag *w_flag;", "w_flag ? 0 : 0")
    _error(run_cbmc(ctx), f"cbmc --show-symbol-table of the record layouts of {SOURCE_FILE} failed")


def test_the_debug_options_follow_compile_flags(tmp_path, needs_layout_tools):
    flags = ("-g0", "-O1")
    res = run_cbmc(_project(tmp_path, flags=flags))
    assert res.outcome is Outcome.PASS, res.summary
    compiles = [i.argv for i in res.invocations if set(DEBUG_INFO_FLAGS) <= set(i.argv)]
    assert len(compiles) == DEBUG_COMPILES_PER_UNIT
    for argv in compiles:
        start = argv.index(DEBUG_INFO_FLAGS[0])
        assert tuple(argv[start : start + len(DEBUG_INFO_FLAGS)]) == DEBUG_INFO_FLAGS
        assert all(argv.index(flag) < start for flag in flags)
        assert not any(option.startswith(("-g", "-fdebug", "-fno-debug")) for option in argv[start + len(DEBUG_INFO_FLAGS) :])


def test_only_the_record_listing_compile_carries_the_listing_options(tmp_path, needs_layout_tools):
    res = run_cbmc(_project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    carrying = [i.argv for i in res.invocations if any(option.startswith(LISTING_OPTION_PREFIX) for option in i.argv)]
    assert len(carrying) == 1
    assert set(LAYOUT_DUMP_FLAGS) <= set(carrying[0]) and f"/layouts/{LISTING_OBJECT_DIR}/" in carrying[0][-1]


@pytest.mark.parametrize("aligned", [True, False])
def test_a_probe_that_neither_tool_answers_is_a_finding(aligned):
    nothing = ClangRecords(records=(), typedefs={}, tags={}, comp_dir=None, unit_name=None)
    probe = record_layouts._Probe("struct w_lost", aligned)
    found = record_layouts._Unit.probe_findings(object.__new__(record_layouts._Unit), [probe], RecordSet(()), nothing)
    assert len(found) == 1 and "struct w_lost" in next(iter(found.values()))
