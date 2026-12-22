from __future__ import annotations

import pytest
from record_layout_support import HARNESS, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.assumptions import INPUT_BOUND_LABEL, harness_assumptions_statement
from leanc.backends.cbmc.static_state import static_state_statement
from leanc.foundation.status import Outcome
from leanc.specs.model import InputBound
from leanc.toolchain.context import BackendContext

BOUND_LINE = "    LEANC_ASSUME(count <= 4);\n"
HARNESS_FILE = "harness/w_harness.c"
OLD_STYLE_HELPER = "static void old_style(value) int value;\n{\n    LEANC_ASSUME(value > 0);\n}\n"
MAIN = "int main(void)\n"
STATIC_STATE_START = "the editable sources define non-const objects with static storage duration"
CONSTANT_OBJECTS = (
    "typedef const unsigned w_weight;\nstatic const unsigned w_scale = 1;\nstatic const unsigned w_table[2][2] = {{0, 0}, {0, 0}};\n"
    "static w_weight w_typed[2] = {0, 0};\nstatic const char *const w_name = \"w\";\nextern int w_elsewhere;\n"
)
CONSTANTS_READ = "    unsigned total = w_scale - 1u + w_table[1][0] + w_typed[1] + (w_name[0] == 'x');\n"
STATE_OBJECTS = "static unsigned w_calls;\nstatic const char *w_last = \"w\";\nunsigned w_seen[2];\n"
STATE_USED = (
    "    static unsigned w_local;\n    w_calls = w_calls + 1u;\n    w_last = \"x\";\n    w_seen[0] = w_calls;\n    w_local = 1u;\n"
    "    unsigned total = (w_last[0] == 'w') + w_local - 1u;\n"
)
TOTAL_LINE = "    unsigned total = 0;\n"


def _project(tmp_path, harness: str = HARNESS, source: str = tally_source("")) -> BackendContext:
    return layout_project(tmp_path, source=source, harness=harness)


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


@pytest.mark.usefixtures("needs_layout_tools")
def test_writable_static_objects_of_the_editable_file_are_named(tmp_path):
    result = run_cbmc(_project(tmp_path, source=tally_source(STATE_OBJECTS).replace(TOTAL_LINE, STATE_USED)))
    assert result.outcome is Outcome.PASS, result.summary
    objects = ["w_calls (src/w.c:2)", "w_last (src/w.c:3)", "w_local (src/w.c:9)", "w_seen (src/w.c:4)"]
    assert result.details["static_state"] == objects
    (statement,) = _statements(result, STATIC_STATE_START)
    assert statement == static_state_statement(objects)
    assert "covers only the call sequences the harness makes, starting from the initial values" in statement


@pytest.mark.usefixtures("needs_layout_tools")
def test_constant_and_harness_objects_are_no_editable_state(tmp_path):
    harness = HARNESS.replace(MAIN, "static unsigned harness_calls;\n" + MAIN).replace(BOUND_LINE, BOUND_LINE + "    harness_calls++;\n")
    result = run_cbmc(_project(tmp_path, harness, tally_source(CONSTANT_OBJECTS).replace(TOTAL_LINE, CONSTANTS_READ)))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["static_state"] == [] and not _statements(result, STATIC_STATE_START)
