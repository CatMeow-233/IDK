from __future__ import annotations

import pytest
from native_replay_support import replay_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.target_entry import TARGET_NEVER_ENTERED_RULE_ID
from leanc.foundation.status import Outcome

pytestmark = pytest.mark.usefixtures("needs_toolchain")

HEADER = "#ifndef P_H\n#define P_H\nint twice(int value);\nint shown(int value);\n#endif\n"
TWICE = '#include "p.h"\nint twice(int value)\n{\n    return value * 2;\n}\n'
OWN_TWICE = '#include "p.h"\nstatic int twice(int value)\n{\n    return value & 1;\n}\nint shown(int value)\n{\n    return twice(value);\n}\n'
CALLS = """int main(void)
{
    int value = nondet_int();
    LEANC_ASSUME(value >= 0 && value <= 1000);
    int seen = CALL;
    LEANC_REACH("seen");
    return seen < 0;
}
"""


@pytest.mark.parametrize("call, is_entered", [("shown(value)", False), ("shown(value) + twice(value)", True)])
def test_a_private_function_with_the_name_of_the_target_does_not_stand_for_it(tmp_path, call, is_entered):
    result = run_cbmc(replay_project(tmp_path, CALLS.replace("CALL", call), TWICE, HEADER, more_sources={"src/q.c": OWN_TWICE.replace('#include "p.h"\n', "")}))
    assert result.details["target_entered"] is is_entered
    if is_entered:
        assert result.outcome is Outcome.PASS, result.summary
    else:
        [found] = [item for item in result.diagnostics if item.rule_id == TARGET_NEVER_ENTERED_RULE_ID]
        assert result.outcome is Outcome.INCONCLUSIVE and "the harness reaches shown(), twice() of src/q.c)" in found.message, found.message
