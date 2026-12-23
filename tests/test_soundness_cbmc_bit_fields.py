from __future__ import annotations

import pytest
from record_layout_support import HARNESS, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.gate import OPERAND_AGREEMENT
from leanc.backends.cbmc.operand_conversions import OPERAND_RULE_ID
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome, Status
from leanc.rules.bit_field_operands import COMPUTED_OTHERWISE

pytestmark = [pytest.mark.usefixtures("needs_cbmc"), pytest.mark.usefixtures("needs_layout_tools")]

STATE = "struct w_state { unsigned level : 3; };\n"
PICK = f"{STATE}static size_t w_pick(int level) {{ struct w_state state = {{5}}; (void)level; return @CONDITION@ ? 9 : 1; }}\n"
COMPARED = {
    "assigned": "(state.level = level) - 9 < 0", "added": "(state.level += 1) - 9 < 0", "decremented": "(--state.level) - 9 < 0",
    "chosen": "(level ? (state.level = 1) : (state.level = 2)) - 9 < 0", "after a comma": "(level, state.level = 1) > -1",
}
DIVIDED = "(state.level /= level, state.level == 6)"
SLOT = "w_pick(table[1])"
SLOT_OF_MINUS_TWO = "w_pick(table[1] ? -2 : 1)"
HARNESS_WITH_A_BIT_FIELD = HARNESS.replace("int main(void)\n{", f"{STATE}int main(void)\n{{\n    struct w_state state;").replace(
    "assert(total <= 4u * 255u)", "assert((state.level = 1) - 3 >= 0)"
)
HONEST = """#include <stdint.h>
struct w_head { uint32_t version : 4, length : 4, flags : 8, count : 16; };
struct w_place { uint64_t offset : 40, kind : 3; };
static uint32_t w_flags(struct w_head *head) { return ({ head->flags; }); }
static size_t w_pick(const unsigned char *table)
{
    struct w_head head = {.version = 4, .length = 5}, *at = &head;
    struct w_place place = {.offset = 1};
    at->flags = place.kind = table[1];
    at->flags |= 4;
    at->count += table[2];
    at->count++;
    at->length *= 2;
    place.offset += table[3];
    place.offset <<= 3;
    int below = (head.version = 3) - 4;
    return head.version - 4 >= 0 || below >= 0 || !(w_flags(at) & 4) || at->length != 10 || (place.offset & 7) ? 9 : 1;
}
"""


def _gate(tmp_path, source: str, harness: str = HARNESS) -> StageResult:
    ctx = layout_project(tmp_path, source=source, harness=harness)
    ctx.spec.verification.checks = []
    return run_cbmc(ctx)


@pytest.mark.parametrize("condition", COMPARED.values(), ids=COMPARED.keys())
def test_the_value_of_a_bit_field_assignment_is_promoted_as_in_the_build(tmp_path, monkeypatch, condition):
    source = tally_source(PICK.replace("@CONDITION@", condition), SLOT)
    res = _gate(tmp_path / "converted", source)
    assert res.outcome is Outcome.FAIL and res.status is Status.COUNTEREXAMPLE_FOUND, res.summary
    without_the_operand_conversions(monkeypatch)
    assert _gate(tmp_path / "as-written", source).outcome is Outcome.PASS


def test_a_division_in_place_that_cbmc_stores_otherwise_never_passes(tmp_path, monkeypatch):
    source = tally_source(PICK.replace("@CONDITION@", DIVIDED), SLOT_OF_MINUS_TWO)
    res = _gate(tmp_path / "refused", source)
    assert res.outcome is Outcome.ERROR and res.status is Status.TOOL_ERROR, res.summary
    assert COMPUTED_OTHERWISE.format(code="state.level /= level") in res.details[OPERAND_AGREEMENT.detail_key]
    assert OPERAND_RULE_ID in {item.rule_id for item in res.diagnostics}
    without_the_operand_conversions(monkeypatch)
    assert _gate(tmp_path / "as-written", source).outcome is Outcome.PASS


def test_a_bit_field_of_the_harness_is_converted(tmp_path, monkeypatch):
    res = _gate(tmp_path / "converted", tally_source(""), HARNESS_WITH_A_BIT_FIELD)
    assert res.outcome is Outcome.FAIL, res.summary
    without_the_operand_conversions(monkeypatch)
    assert _gate(tmp_path / "as-written", tally_source(""), HARNESS_WITH_A_BIT_FIELD).outcome is Outcome.PASS


def test_ordinary_bit_field_code_passes(tmp_path):
    res = _gate(tmp_path, tally_source(HONEST, "w_pick(table)"))
    assert res.outcome is Outcome.PASS, res.summary
    assert OPERAND_AGREEMENT.detail_key not in res.details
