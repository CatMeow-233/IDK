from __future__ import annotations

import struct
from dataclasses import replace
from pathlib import Path

from inductive_build_support import INDUCTIVE_HARNESS, TALLY, TALLY_HEADER, TALLY_SOURCE, tally_context, tally_spec_data
from inductive_gate_support import codes
from inductive_replay_support import cbmc_checked
from inductive_soundness_support import BELOW, below_contract

from leanc.backends.cbmc import native_replay
from leanc.backends.cbmc.assumptions import NATIVE_REPLAY_IS_EVIDENCE, NATIVE_REPLAY_LABEL
from leanc.backends.cbmc.native_replay import CHANGED_COPIES, CONTRADICTION_DETAIL, DETAIL_KEY, NO_SANITIZER_GATE, NOT_RUN, NOT_TAKEN_OVER
from leanc.backends.cbmc.replay_inputs import replay_inputs
from leanc.backends.inductive import run_inductive
from leanc.foundation.models import StageResult
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.toolchain.context import VerifyOptions

BEYOND_A_BOUNDED_HARNESS = 4321
SOURCE_START = f"""#include "tally.h"

int tally_below(const int *a, int n, int x)
{{
    int c = 0;
    for (int i = 0; i < n; i++) {{
        if (a[i] < x) {{
            c++;
        }}
    }}
    return c + (n == {BEYOND_A_BOUNDED_HARNESS} ? n * BIAS : 0);
}}
"""


ASSUMES_A_STATIC_OBJECT = 'static int step;\nint main(void)\n{\n    LEANC_ASSUME(step == 3);\n    LEANC_REACH("step");'


def below_natively(
    tmp_path: Path, own_end: str, gates: tuple[str, ...] = ("compile", "sanitizer", "cbmc"), start_of_main: str = "int main(void)\n{"
) -> StageResult:
    header = (TALLY / TALLY_HEADER).read_text(encoding="utf-8")
    harness = (TALLY / "harness" / "return_only.c").read_text(encoding="utf-8")
    files = {
        TALLY_HEADER: header.replace("#define TALLY_H\n", f"#define TALLY_H\nextern const int {own_end};\n#define BIAS ({own_end} - 5)\n"),
        INDUCTIVE_HARNESS: harness.replace("int main(void)\n{", f"const int {own_end} = 5;\n{start_of_main}"),
        TALLY_SOURCE: SOURCE_START,
        "tests/t.c": "int main(void) { return 0; }\n",
    }
    data = tally_spec_data(BELOW)
    data |= {"gates": list(gates), "tests": {"driver": "tests/t.c", "cases": [{"name": "a", "args": []}]}}
    ctx = tally_context(tmp_path, data=data, options=VerifyOptions(), contracts=below_contract(6), extra=files)
    return run_inductive(cbmc_checked(ctx))


def statements(result: StageResult) -> list[str]:
    return [text for text in result.details["assumptions"] if text.startswith(NATIVE_REPLAY_LABEL)]


def test_a_pass_says_how_many_inputs_of_the_inductive_harness_ran_natively(tmp_path, needs_toolchain):
    result = below_natively(tmp_path, "own_end")
    assert result.outcome is Outcome.PASS, result.summary
    assert set(result.details[DETAIL_KEY]["not_completed"]) == {NOT_TAKEN_OVER}
    copies = result.details[DETAIL_KEY]["changed_copies"]
    assert copies["inputs"] == CHANGED_COPIES > sum(copies["not_completed"].values())
    assert len(statements(result)) == 1 and NATIVE_REPLAY_IS_EVIDENCE in statements(result)[0]


def test_an_input_of_the_inductive_harness_that_fails_natively_keeps_the_gate_from_passing(tmp_path, needs_toolchain):
    result = below_natively(tmp_path, "_end")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.GATE_INCONCLUSIVE]
    assert f"nondet_int()={BEYOND_A_BOUNDED_HARNESS}" in result.summary and "0 <= c && c <= n" in result.summary
    assert result.details[CONTRADICTION_DETAIL] in result.summary and result.summary.count(f" at {INDUCTIVE_HARNESS}:") == 1
    assert not result.failures and not statements(result)


def test_an_inductive_gate_without_a_replay_says_so(tmp_path, needs_toolchain):
    result = below_natively(tmp_path, "own_end", gates=("compile", "cbmc"))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details[DETAIL_KEY] == {NOT_RUN: NO_SANITIZER_GATE} and NO_SANITIZER_GATE in statements(result)[0]


def test_a_probe_of_the_inductive_harness_that_no_native_run_reaches_keeps_the_gate_from_passing(tmp_path, monkeypatch, needs_toolchain):
    def with_a_length_that_the_harness_excludes(trace, sites):
        read = replay_inputs(trace, sites)
        return replace(read, data=read.data[:16] + struct.pack("<i", -5) + read.data[20:], exact=True)

    monkeypatch.setattr(native_replay, "replay_inputs", with_a_length_that_the_harness_excludes)
    monkeypatch.setattr(native_replay, "CHANGED_COPIES", 0)
    result = below_natively(tmp_path, "own_end")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.GATE_INCONCLUSIVE], result.summary
    assert "only with values that the compiled program does not have" in result.details[CONTRADICTION_DETAIL] and "nondet_int()=-5" in result.summary


def test_a_probe_behind_an_assumption_about_a_static_object_is_not_judged(tmp_path, needs_toolchain):
    result = below_natively(tmp_path, "own_end", start_of_main=ASSUMES_A_STATIC_OBJECT)
    assert result.outcome is Outcome.PASS, result.summary
    assert "; no run came to the LEANC_REACH at " in statements(result)[0]
