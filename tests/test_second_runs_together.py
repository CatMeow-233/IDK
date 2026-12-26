from __future__ import annotations

from pathlib import Path

import pytest
from record_layout_support import HARNESS, SOURCE_FILE, layout_project

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import WRITES_TO_A_LITERAL
from leanc.rules.library_models import HIDDEN_PLACE
from leanc.rules.pointer_uses import KNOWN_OBJECT_CHECK

SOURCE = """#include "w.h"
struct totals { unsigned long sum; unsigned count, last; };
struct summary { unsigned count, last; };
static const unsigned limits[2] = {4, 6};
static const unsigned *limit_of(size_t at) { return &limits[at & 1]; }
unsigned w_tally(const unsigned char *table, size_t count)
{
    union { struct totals *p; unsigned long bits; } from, to;
    struct totals totals = {1, 0, 0};
    struct summary summary = {table[0], *limit_of(count)};
    from.p = &totals;
    to.bits = from.bits;
    *(struct summary *)((char *)to.p + 4) = summary;
    if (count STEP) *(unsigned *)limit_of(count) = 1;
    return (unsigned)(totals.sum >> 32) + totals.count;
}
"""
CLAIM, CALLED = "total <= 4u * 255u", 'LEANC_REACH("called");'
RIGHT, LOST = "total == table[0] + (count & 1 ? 6u : 4u)", "total <= 6"
ONLY_WITH_LOST_BYTES = "LEANC_ASSUME(table[0] > 2 && total <= 6);"


def _gate(tmp_path: Path, claim: str, step: str = "> 4", assumed: str = "") -> StageResult:
    harness = HARNESS.replace(CLAIM, claim).replace(CALLED, f"{assumed} {CALLED}")
    return run_cbmc(layout_project(tmp_path, source=SOURCE.replace("STEP", step), harness=harness))


def _inserted(result: StageResult, mode: str) -> tuple[bool, bool]:
    [unit] = (Path(argument) for argument in result.details["argv"][mode] if argument.endswith(SOURCE_FILE.removesuffix(".c") + ".i"))
    text = unit.read_text(encoding="utf-8")
    return HIDDEN_PLACE in text, KNOWN_OBJECT_CHECK in text


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_verdict_and_the_vacuity_run_read_the_exact_stores_with_the_pointer_checks(tmp_path):
    result = _gate(tmp_path, RIGHT)
    assert result.outcome is Outcome.PASS, result.summary
    texts = {mode: _inserted(result, mode) for mode in ("verify", "stores", "pointers", "vacuity", "coverage")}
    assert texts == {
        "verify": (False, False), "stores": (True, False), "pointers": (True, True), "vacuity": (True, True), "coverage": (True, False),
    }


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize(
    "claim, step, failure", [(LOST, "> 4", f"assertion {LOST}"), (RIGHT, "== 3", WRITES_TO_A_LITERAL)], ids=["lost bytes", "const object"],
)
def test_the_last_run_reports_what_only_the_exact_stores_or_the_const_objects_show(tmp_path, claim, step, failure):
    result = _gate(tmp_path, claim, step)
    assert result.outcome is Outcome.FAIL and "pointers" in result.details["raw"], result.summary
    assert [report.description for report in result.failures] == [failure]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_an_assumption_that_only_lost_bytes_meet_makes_the_harness_vacuous(tmp_path):
    result = _gate(tmp_path, LOST, assumed=ONLY_WITH_LOST_BYTES)
    assert result.outcome is Outcome.INCONCLUSIVE and result.details["vacuity"]["status"] == "vacuous", result.summary
