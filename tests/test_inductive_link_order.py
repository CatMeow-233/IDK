from __future__ import annotations

from pathlib import Path

import pytest
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, TALLY_SOURCE, built, tally_context, tally_spec_data

from leanc.backends.cbmc.harness_definitions import CONST_LEFT_OUT, DETACHED_NAME, INCOMPATIBLE_TYPES, SEVERAL_SYMBOLS
from leanc.backends.inductive import InductiveBuild
from leanc.backends.inductive import build as inductive_build
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

pytestmark = pytest.mark.usefixtures("needs_cbmc")

BELOW = ("tally_below",)
LINK_STEP = "verify link"
HARNESS = (TALLY / "harness" / "branches.c").read_text(encoding="utf-8")
FIRST, SECOND, THIRD = "src/a.c", "src/b.c", "src/c.c"
PRIVATE = {
    "typedef": "typedef int t_level;\nint t_first(int v) { t_level kept = v; return kept; }\n",
    "static": "static int t_level = 1;\nint t_first(int v) { return v + t_level; }\n",
}
DEFINER = "int t_level;\nint t_second(void) { return t_level; }\n"
SHARER = "extern int t_level;\nint t_third(void) { return t_level; }\n"
TYPED_HARNESS = HARNESS.replace("int main(void)\n{\n", "typedef int t_level;\nstatic t_level t_seen;\n\nint main(void)\n{\n    (void)t_seen;\n")
CONVERTED = ("unsigned char t_second(int v) { return (unsigned char)v; }\n", "_Bool t_second(int v);\nint t_third(void) { return t_second(2); }\n")
OLD_STYLE = ("int t_second(v) float v; { return v > 1; }\n", "int t_second(float v);\nint t_third(void) { return t_second(2); }\n")
MISJOINED = {
    "typedef_in_the_harness": (DEFINER, SHARER, TYPED_HARNESS, DETACHED_NAME),
    "result": (*CONVERTED, HARNESS, INCOMPATIBLE_TYPES),
    "parameter": (*OLD_STYLE, HARNESS, INCOMPATIBLE_TYPES),
    "constant": (DEFINER.replace("int t_level;", "const int t_level = 1;"), SHARER, HARNESS, CONST_LEFT_OUT),
}


def _build(tmp_path: Path, files: dict[str, str], harness: str = HARNESS) -> InductiveBuild:
    data = tally_spec_data(BELOW)
    data["sources"]["editable"] = [TALLY_SOURCE, *files]
    return built(tally_context(tmp_path, data=data, extra={**files, INDUCTIVE_HARNESS: harness}))


@pytest.mark.parametrize("kind", PRIVATE)
def test_the_unit_of_a_private_name_is_linked_after_the_units_that_share_it(tmp_path, kind):
    build = _build(tmp_path, {FIRST: PRIVATE[kind], SECOND: DEFINER, THIRD: SHARER})
    assert build.built, build.problem
    linked = [Path(argument).stem for argument in build.argv[LINK_STEP] if argument.endswith(".i")]
    assert linked == [
        "trusted_0_models", "trusted_1_harness", "trusted_2_library", "editable_00", "editable_02", "editable_01", "editable_03",
    ]


@pytest.mark.parametrize("case", MISJOINED)
def test_units_that_do_not_fit_together_are_refused_before_linking(tmp_path, case):
    first, second, harness, lead = MISJOINED[case]
    build = _build(tmp_path, {FIRST: first, SECOND: second}, harness)
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR, build.problem
    assert build.problem.summary.startswith(lead) and len(build.problem.details) == 1, build.problem
    assert LINK_STEP not in build.argv


def test_the_linked_table_holds_one_symbol_for_each_shared_name(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "link_order", lambda units, before: list(range(len(units))))
    monkeypatch.setattr(inductive_build, "shared_name_problem", lambda units: None)
    build = _build(tmp_path, {FIRST: PRIVATE["typedef"], SECOND: DEFINER, THIRD: SHARER})
    assert build.problem.summary.startswith(SEVERAL_SYMBOLS) and build.problem.details == ("t_level",), build.problem
