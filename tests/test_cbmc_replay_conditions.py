from __future__ import annotations

import pytest
from native_replay_support import BIASED_HEADER, OWN_END, SIMPLE, SOURCE, ask_for_blocks_only, replay_project, replayed

from leanc.backends.cbmc import native_replay, run_cbmc
from leanc.backends.cbmc.native_replay import NOT_STARTED, PROGRAM_NAME
from leanc.backends.cbmc.output import interpret_output
from leanc.foundation.status import Outcome

WIDE = SIMPLE.replace("value > 0 && value < 9", "value > 0 && value < 100000")
VALUE_OF_A_COMPARISON = """#include "p.h"
int twice(int value)
{
    int rare = (unsigned)value * 2654435761u % 65521 == 12345;
    return value * 2 + rare * BIAS;
}
"""


@pytest.mark.parametrize("outcome", [Outcome.PASS, Outcome.INCONCLUSIVE], ids=["blocks", "conditions"])
def test_cbmc_gives_an_input_for_a_condition_that_is_only_a_value(outcome, tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "CHANGED_COPIES", 0)
    if outcome is Outcome.PASS:
        ask_for_blocks_only(monkeypatch)
    result = run_cbmc(replay_project(tmp_path, OWN_END + WIDE, VALUE_OF_A_COMPARISON, BIASED_HEADER))
    assert result.outcome is outcome, result.summary
    if outcome is Outcome.INCONCLUSIVE:
        assert "an input that CBMC chose for a path through the harness (nondet_int()=" in result.summary


NEVER_FALSE = """#include "p.h"
int twice(int value)
{
    int positive = value > 0;
    if (value > 9)
        return 0;
    return positive * value * 2;
}
"""


def test_a_condition_with_one_value_is_no_unreached_code(tmp_path, needs_toolchain):
    ctx = replay_project(tmp_path, SIMPLE, NEVER_FALSE)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    goals = interpret_output((ctx.raw_dir / "cbmc-conditions.json").read_text(encoding="utf-8")).goals
    asked = {goal["description"].rpartition(" ")[0] for goal in goals}
    assert {"condition 'value > 0'", "condition 'value > 9'"} <= asked and not [text for text in asked if "doubled" in text]
    assert result.details["unreached_code"] == {"files": {"src/p.c": {"functions": [], "lines": [6]}}}


def test_the_inputs_for_conditions_change_neither_the_other_inputs_nor_their_copies(tmp_path, monkeypatch, needs_toolchain):
    requests: dict[str, list[bytes]] = {"conditions": [], "blocks": []}
    run = native_replay._Replay.run
    for asked, seen in requests.items():
        if asked == "blocks":
            ask_for_blocks_only(monkeypatch)

        def noted(self, program, request, more_options=(), seen=seen):
            if program == PROGRAM_NAME:
                seen.append(request)
            return run(self, program, request, more_options)

        monkeypatch.setattr(native_replay._Replay, "run", noted)
        assert run_cbmc(replay_project(tmp_path / asked, SIMPLE, NEVER_FALSE)).outcome is Outcome.PASS
    assert len(requests["conditions"]) == 2 and requests["blocks"] == requests["conditions"][:1]


ANY_KNOWN = " || ".join(f"value == {number}" for number in range(100, 240, 2))
MANY_CONDITIONS = SOURCE.replace("int twice", f"static int known(int value) {{ return {ANY_KNOWN}; }}\nint twice").replace(
    "return value * 2;", "return value * 2 + (known(value) & known(value + 1));"
)


def test_the_inputs_for_many_conditions_all_run_in_each_build(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "CHANGED_COPIES", 0)
    result = run_cbmc(replay_project(tmp_path, WIDE, MANY_CONDITIONS, flags=("-O2",)))
    assert result.outcome is Outcome.PASS, result.summary
    assert replayed(result)["inputs"] > 64 and NOT_STARTED not in replayed(result)["not_completed"]
    own_build = replayed(result)["own_build"]
    assert own_build["inputs"] > 64 and not own_build["not_completed"] and own_build["runs_not_kept"] == 0
