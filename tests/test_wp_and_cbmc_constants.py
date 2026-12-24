from __future__ import annotations

import pytest

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.constant_agreement import CONSTANT_RULE_ID
from leanc.backends.cbmc.execution import TOOL as CBMC
from leanc.backends.wp import run_wp
from leanc.backends.wp.failures import TOOL as FRAMA_C
from leanc.foundation.status import Outcome
from leanc.specs.loader import load_spec
from leanc.toolchain.context import make_context

pytestmark = pytest.mark.usefixtures("needs_framac", "needs_cbmc", "needs_toolchain")

EDITABLE = "src/safe_array.c"
ASSIGNMENT = "    *out = arr[idx];\n"
SIZE_BESIDE_AN_ENUM_INDEX = (
    "    enum slot slot = idx == 0 ? FIRST : SECOND;\n    @TYPE@ window[2];\n"
    "    (void)window;\n    *out = arr[idx] + (int)(sizeof(window[slot]) * 0);\n"
)
DEFINITIONS = "#include <stdarg.h>\nenum slot { FIRST, SECOND };\n"
SITE = "sizeof ( window [ slot ] )"


def _both_gates(example_copy, tmp_path, element: str):
    project = example_copy("wp_safe_array_get")
    source = project / EDITABLE
    text = source.read_text().replace(ASSIGNMENT, SIZE_BESIDE_AN_ENUM_INDEX.replace("@TYPE@", element))
    source.write_text(DEFINITIONS + text)
    ctx = make_context(load_spec(project / "spec.yaml"), project, tmp_path / "run")
    return run_cbmc(ctx), run_wp(ctx)


def test_both_gates_certify_a_size_beside_an_enum_operand(example_copy, tmp_path):
    cbmc, wp = _both_gates(example_copy, tmp_path, "int")
    assert (cbmc.outcome, wp.outcome) == (Outcome.PASS, Outcome.PASS), (cbmc.summary, wp.summary)
    assert cbmc.details["constants"][EDITABLE]["certified"] == 1
    assert any("_converted/" in unit for unit in cbmc.details["argv"]["verify"])


def test_both_gates_refuse_a_size_their_tool_computes_otherwise_and_spell_it_as_the_project_does(example_copy, tmp_path):
    cbmc, wp = _both_gates(example_copy, tmp_path, "va_list")
    assert (cbmc.outcome, wp.outcome) == (Outcome.ERROR, Outcome.ERROR), (cbmc.summary, wp.summary)
    for result, tool in ((cbmc, CBMC), (wp, FRAMA_C)):
        (found,) = [item for item in result.diagnostics if item.rule_id == CONSTANT_RULE_ID]
        assert (found.tool, found.location.file, SITE in found.message) == (tool, EDITABLE, True), found.message
