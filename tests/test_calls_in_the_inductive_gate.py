from __future__ import annotations

import json
from pathlib import Path

import pytest
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, tally_context, tally_spec_data
from inductive_gate_support import codes

from leanc.backends.cbmc import operand_conversions
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.program_inputs import prepare_inputs
from leanc.backends.inductive import run_inductive
from leanc.foundation.models import StageResult
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.recursive_calls import RecursiveCode

SOURCE = """#include "tally.h"
@DECLARED@
int tally_below(const int *a, int n, int x)
{
    int c = 0;
    for (int i = 0; i < n; @STEP@) {
        if (a[i] < x) { @COUNTED@ }
    }
    @BEHIND@
    return c;
}
"""
NOTHING_INSERTED = {"called_pointers": (), "parameter_copies": (), "recursive_code": RecursiveCode((), ())}
ONE_COUNTER = "typedef int (*counter)(int); static int raised(int c) { return c + 1; } static const counter counters[2] = {raised, @SECOND@};"
KEPT_LIMITS = (
    "struct limits { int low, high; }; static const struct limits *kept, own = {0, 0};\n"
    "static void use_limits(struct limits limits) { kept = @KEPT@; }"
)
RAISED_BY_ADDRESS = "static void raise_by_one(int *c) { ++*c; } static int raised(int c) { raise_by_one(&c); return c; }"
SUM = "static int sum(int n) { return n < 2 ? n : sum(n - 1) + sum(n - 2); }"
SCORE = (
    "static int weight(int code) { return code == 77 ? @RARE@ : 1; }\n"
    "static int score(int code, int left) { int r = 0; if (left < 1) goto out; int s = 1, t[2] = {1, 0}; if (left > 5) goto out; const int one = 1;\n"
    "if (code & 1) { s = weight(code) * t[0]; score(0, left - 1); } r = s * one + t[1]; out: return r; }"
)
TWO_TABLES = (
    "typedef int (*counter)(int); static int raised(int c) { return c + 1; } static int also_raised(int c) { return 1 + c; }\n"
    "static int digits(int v) { int n = 0; while (v) { v /= 10; n++; } return n; }\n"
    "static const counter counters[2] = {raised, also_raised}, shown[2] = {digits, raised}; int digits_of(int k, int v) { return k < 0 || k > 1 ? 0 : shown[k](v); }"
)
CALLS_A_TABLE = {"DECLARED": ONE_COUNTER, "COUNTED": "c = counters[a[i] == 77](c);", "BEHIND": ""}
KEEPS_A_PARAMETER = {"DECLARED": KEPT_LIMITS, "COUNTED": "c++;", "BEHIND": "struct limits limits = {0, n}; use_limits(limits); if (kept->low != 0) c = 0;"}
ADDS_BY_ADDRESS = {"DECLARED": RAISED_BY_ADDRESS, "COUNTED": "c = raised(c);", "BEHIND": ""}
STEPS_THROUGH_A_TABLE = {"SECOND": "raised", "COUNTED": "c++;", "STEP": "i = counters[0](i)"}
CALLS_ITSELF = {"DECLARED": SUM, "COUNTED": "c++;", "BEHIND": "if (sum(3) != 2) c = -1;"}
SCORES = {"DECLARED": SCORE, "COUNTED": "c++;", "BEHIND": "if (score(n, 1) != 1) c = -1;"}
RIGHT = {
    "table": CALLS_A_TABLE | {"SECOND": "raised"}, "parameter": KEEPS_A_PARAMETER | {"KEPT": "limits.high > 0 ? &own : &own"},
    "address": ADDS_BY_ADDRESS, "recursion": CALLS_ITSELF, "step": CALLS_A_TABLE | STEPS_THROUGH_A_TABLE,
    "jump": SCORES | {"RARE": "1"}, "two_tables": CALLS_A_TABLE | {"DECLARED": TWO_TABLES, "COUNTED": "c = counters[a[i] & 1](c);"},
}
WRONG = {"table": CALLS_A_TABLE | {"SECOND": "0"}, "parameter": KEEPS_A_PARAMETER | {"KEPT": "&limits"}, "jump": SCORES | {"RARE": "9"}}


def _judged(tmp_path: Path, parts: dict[str, str]) -> StageResult:
    text = SOURCE
    for name, code in ({"STEP": "i++"} | parts).items():
        text = text.replace(f"@{name}@", code)
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "tally.c").write_text(text, encoding="utf-8")
    line = text[: text.index("    for (")].count("\n") + 1
    contract = {"file": "src/tally.c", "line": line, "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"], "assigns": ["i", "c"], "decreases": "n - i"}
    harness = (TALLY / "harness" / "return_only.c").read_text(encoding="utf-8")
    project = {"source": tmp_path / "tally.c", "contracts": json.dumps({"loops": [contract]}), "extra": {INDUCTIVE_HARNESS: harness}}
    ctx = tally_context(tmp_path, data=tally_spec_data(("tally_below",)), **project)
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    return run_inductive(ctx)


def _without_the_insertions(monkeypatch: pytest.MonkeyPatch) -> None:
    for rule, nothing in NOTHING_INSERTED.items():
        monkeypatch.setattr(operand_conversions, rule, lambda *_, nothing=nothing: nothing)


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("name", RIGHT)
def test_right_code_passes_the_inductive_gate(tmp_path, name):
    result = _judged(tmp_path, RIGHT[name])
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("name", WRONG)
def test_wrong_code_passes_only_without_the_insertions(tmp_path, monkeypatch, name):
    result = _judged(tmp_path / "read", WRONG[name])
    assert result.outcome is Outcome.INCONCLUSIVE and Reason.PROPERTY_UNPROVED in codes(result), result.summary
    _without_the_insertions(monkeypatch)
    assert _judged(tmp_path / "as_written", WRONG[name]).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_toolchain")
def test_a_recursion_is_refuted_without_the_insertions(tmp_path, monkeypatch):
    _without_the_insertions(monkeypatch)
    result = _judged(tmp_path, RIGHT["recursion"])
    assert result.outcome is Outcome.INCONCLUSIVE and Reason.PROPERTY_UNPROVED in codes(result), result.summary
