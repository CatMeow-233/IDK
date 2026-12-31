from __future__ import annotations

import pytest
from native_replay_support import BIASED_HEADER, OWN_END, SIMPLE, replay_project

from leanc.backends.cbmc import argv, native_replay, run_cbmc
from leanc.backends.cbmc.coverage import GOAL_OF_A_CONDITION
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


@pytest.mark.parametrize(("criterion", "outcome"), [((), Outcome.PASS), (argv.EVERY_CONDITION, Outcome.INCONCLUSIVE)], ids=["blocks", "conditions"])
def test_cbmc_gives_an_input_for_a_condition_that_is_only_a_value(criterion, outcome, tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(argv, "EVERY_CONDITION", criterion)
    monkeypatch.setattr(native_replay, "CHANGED_COPIES", 0)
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
    assert result.outcome is Outcome.PASS and "condition" in result.details["argv"]["paths"], result.summary
    goals = interpret_output((ctx.raw_dir / "cbmc-paths.json").read_text(encoding="utf-8")).goals
    asked = {goal["description"].rpartition(" ")[0] for goal in goals if goal["description"].startswith(GOAL_OF_A_CONDITION)}
    assert {"condition 'value > 0'", "condition 'value > 9'"} <= asked and not [text for text in asked if "doubled" in text]
    assert result.details["unreached_code"] == {"files": {"src/p.c": {"functions": [], "lines": [6]}}}
