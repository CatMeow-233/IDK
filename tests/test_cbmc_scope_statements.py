from __future__ import annotations

import pytest
from record_layout_support import HARNESS, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.assumptions import INPUT_BOUND_LABEL, harness_assumptions_statement
from leanc.foundation.status import Outcome
from leanc.specs.model import InputBound
from leanc.toolchain.context import BackendContext

BOUND_LINE = "    LEANC_ASSUME(count <= 4);\n"
HARNESS_FILE = "harness/w_harness.c"
OLD_STYLE_HELPER = "static void old_style(value) int value;\n{\n    LEANC_ASSUME(value > 0);\n}\n"
MAIN = "int main(void)\n"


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
