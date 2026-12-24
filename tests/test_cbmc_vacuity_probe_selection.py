from __future__ import annotations

import json
import shlex
import subprocess
from collections import Counter

import pytest
from cbmc_replay_support import fixture_messages, replaying_cbmc
from cbmc_support import FIX, _fake_tools, make_cbmc_project

from leanc.backends.cbmc import interpret_output, run_cbmc
from leanc.backends.cbmc.argv import NO_SELF_LOOPS_TO_ASSUMPTIONS, UNWINDING_ASSERTIONS
from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED
from leanc.backends.cbmc.property_selection import SHOW_PROPERTIES_FLAG, property_list, selection_args
from leanc.backends.counterexample.properties import REACH_PREFIX, is_reach_probe
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome, Status

REACH_SHAPES = FIX / "probes" / "reach_shapes.c"
REACHED_LABEL_PREFIX = "reached: "
TWICE_LABEL = "twice on one line"
SHAPE_COUNT = 27
UNWIND = 4
VERIFY_PAYLOAD = "arr_get_ok.verify.json"
VACUITY_PAYLOAD = "arr_get_ok.vacuity.json"
OUT_OF_MEMORY = {"messageText": "SAT checker ran out of memory", "messageType": "ERROR"}


def _arr_get_project(tmp_path):
    return make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get")


def _shapes_run(cbmc: str, *args: str) -> str:
    argv = [cbmc, str(REACH_SHAPES), "--unwind", str(UNWIND), UNWINDING_ASSERTIONS, NO_SELF_LOOPS_TO_ASSUMPTIONS, *args, "--json-ui"]
    return subprocess.run(argv, capture_output=True, text=True, check=False).stdout


def test_a_run_over_the_probes_judges_every_probe_shape_as_a_run_over_every_assertion(tmp_path, needs_cbmc):
    cbmc = _arr_get_project(tmp_path).tools.cbmc
    listed = property_list(_shapes_run(cbmc, SHOW_PROPERTIES_FLAG))
    probes = [entry["name"] for entry in listed if is_reach_probe(entry)]
    everything = interpret_output(_shapes_run(cbmc)).results
    selected = interpret_output(_shapes_run(cbmc, *selection_args(probes))).results
    left_out = {entry["name"] for entry in listed} - set(probes)
    assert left_out and len(probes) == SHAPE_COUNT
    assert [(item["property"], item["status"]) for item in selected] == [
        (item["property"], item["status"]) for item in everything if item["property"] not in left_out
    ]
    verdicts = Counter((item["description"].removeprefix(REACH_PREFIX), item["status"]) for item in selected if is_reach_probe(item))
    assert verdicts.total() == SHAPE_COUNT
    assert verdicts[(TWICE_LABEL, PROPERTY_VIOLATED)] == verdicts[(TWICE_LABEL, PROPERTY_HOLDS)] == 1
    for label, status in verdicts:
        if label != TWICE_LABEL:
            assert (status == PROPERTY_VIOLATED) == label.startswith(REACHED_LABEL_PREFIX), (label, status)


def test_an_assertion_on_an_error_path_that_never_happens_costs_the_vacuity_run_nothing(tmp_path, needs_cbmc):
    ctx = make_cbmc_project(tmp_path, src="array_new", harness="array_new_harness", function="array_new", unwind=2, timeout_s=60)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["vacuity"]["probes"] == {"after_call": True, "ok": True}
    assert set(result.details["vacuity"]["properties"]) == {"main.assertion.1", "main.assertion.3"}
    argv = result.details["argv"]["vacuity"]
    assert argv[argv.index("--property") :] == [*selection_args(result.details["vacuity"]["properties"]), "--json-ui"]
    assert "--property" not in result.details["argv"]["verify"]


def _gate(tmp_path, listing: str, vacuity: list[dict]) -> StageResult:
    ctx = _arr_get_project(tmp_path)
    list_request = f'for a in "$@"; do [ "$a" = "{SHOW_PROPERTIES_FLAG}" ] && {{ {listing}; exit $?; }}; done\n'
    _fake_tools(ctx, cbmc=replaying_cbmc(tmp_path / "fake", fixture_messages(VERIFY_PAYLOAD), vacuity, list_request))
    return run_cbmc(ctx)


def _printing(messages: object) -> str:
    return f"echo {shlex.quote(json.dumps(messages))}"


def _listed(*names: str) -> list[dict]:
    return [{"properties": [{"name": name, "description": REACH_PREFIX + "after_call"} for name in names]}]


@pytest.mark.parametrize(
    "listing,expected",
    [
        ("exit 6", "failed with exit code 6"),
        ("echo nonsense", "the property list is not valid JSON"),
        (_printing([]), "expected one properties list, found 0"),
        (_printing([*_listed("main.assertion.1"), OUT_OF_MEMORY]), "SAT checker ran out of memory"),
        (_printing([{"properties": [{"description": REACH_PREFIX + "after_call"}]}]), "a listed property has no name"),
        (_printing(_listed("main.assertion.99")), "gave no result for probe(s) main.assertion.99"),
    ],
)
def test_a_property_list_that_cannot_be_used_is_an_error(tmp_path, silent_gcc, listing, expected):
    result = _gate(tmp_path, listing, fixture_messages(VACUITY_PAYLOAD))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert expected in result.summary
    assert result.details["vacuity"]["status"] == "skipped"
