from __future__ import annotations

from pathlib import Path

import pytest
from inductive_gate_support import codes
from wp_support import make_project

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.symbol_names import SYMBOL_NAME_RULE_ID
from leanc.backends.inductive import run_inductive
from leanc.backends.wp import run_wp
from leanc.backends.wp.model_gaps import gaps_outside_editable_code
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.symbol_names import OTHER_SYMBOL
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

HEADER, SOURCE, HARNESS, CONTRACTS = "include/w.h", "src/w.c", "harness/w_harness.c", "inductive/loops.json"
SIGNATURE = "int w_keep(int a)"
SEPARATE_NAME = "extern int w_last;\nextern int w_count;\n"
RENAMED = "extern int w_last;\n#pragma redefine_extname w_count w_last\nextern int w_count;\n"
LABELLED = 'extern int w_last;\nextern int w_count __asm__("w_last");\n'
KEEP = "    w_last = 1;\n    w_count = a;\n    return w_last;\n"
WRONG_FOR_THREE = "    return a == 3 ? 5 : 1;\n"
SECOND_NAME_OF_THE_TARGET = 'int w_model(int a) __asm__("w_keep");\n'
CONTRACT = "/*@ requires 0 <= a <= 10; assigns w_last, w_count; ensures \\result == 1; */\n"


def _project(tmp_path: Path, header: str, body: str, assumed: str = "a >= 0") -> BackendContext:
    harness = (
        '#include <assert.h>\n#include "leanc.h"\n#include "w.h"\nint main(void)\n{\n    int a = nondet_int();\n'
        f"    LEANC_ASSUME(a >= 0 && a <= 10);\n    LEANC_ASSUME({assumed});\n    int kept = w_keep(a);\n"
        '    LEANC_REACH("called");\n    assert(kept == 1);\n    return 0;\n}\n'
    )
    files = {
        HEADER: f"#ifndef W_H\n#define W_H\n{header}{SIGNATURE};\n#endif\n",
        SOURCE: f'#include "w.h"\nint w_last;\n{SIGNATURE}\n{{\n{body}}}\n',
        HARNESS: harness,
        CONTRACTS: '{"loops": []}\n',
    }
    root = tmp_path / "proj"
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    spec = Spec.model_validate(
        {
            "spec_id": "two-names",
            "version": 1,
            "title": "two names of one object",
            "requirement": "test",
            "target": {"function": "w_keep", "signature": SIGNATURE, "returns": {"type": "int"}},
            "sources": {"editable": [SOURCE], "headers": [HEADER], "include_dirs": ["include"]},
            "verification": {"harness": HARNESS, "unwind": 2, "timeout_s": 300},
            "inductive": {"harness": HARNESS, "contracts": CONTRACTS, "functions": ["w_keep"]},
            "gates": ["compile", "cbmc", "inductive"],
        }
    )
    return make_context(spec, root, tmp_path / "run", VerifyOptions(sandbox_preference="none"))


@pytest.mark.parametrize(
    ("header", "body", "assumed", "place"),
    [
        (RENAMED, KEEP, "a >= 0", f"{HEADER}:4 w_count"),
        (SECOND_NAME_OF_THE_TARGET + "extern int w_last;\n", WRONG_FOR_THREE, "w_model(a) == 1", f"{HEADER}:3 w_model"),
    ],
    ids=["an object that CBMC keeps twice", "the checked function in an assumption"],
)
def test_both_cbmc_gates_refuse_a_second_name_in_an_approved_file(tmp_path, needs_layout_tools, header, body, assumed, place):
    ctx = _project(tmp_path, header, body, assumed)
    reason = f"{place}: {OTHER_SYMBOL}"
    for result in (run_cbmc(ctx), run_inductive(ctx)):
        assert result.outcome is Outcome.INCONCLUSIVE and OTHER_SYMBOL in result.summary, result.summary
        assert result.details[APPROVED_FILE_PROBLEMS] == [reason] and set(codes(result)) <= {Reason.GATE_INCONCLUSIVE}
    assert [f"{item.location.short()} {item.message}" for item in run_cbmc(ctx).diagnostics if item.rule_id == SYMBOL_NAME_RULE_ID] == [reason]


def test_both_cbmc_gates_pass_the_same_code_with_one_name_for_each_object(tmp_path, needs_layout_tools):
    ctx = _project(tmp_path, SEPARATE_NAME, KEEP)
    for result in (run_cbmc(ctx), run_inductive(ctx)):
        assert result.outcome is Outcome.PASS, result.summary


def test_a_counterexample_wins_over_a_second_name(tmp_path, needs_layout_tools):
    result = run_cbmc(_project(tmp_path, LABELLED, KEEP))
    assert result.outcome is Outcome.FAIL and OTHER_SYMBOL in result.summary


def test_wp_proves_every_goal_about_two_names_of_one_object_and_the_gate_refuses(tmp_path, needs_framac):
    source = f'#include "add.h"\nint w_last;\n{SIGNATURE}\n{{\n{KEEP}}}\n'
    result = run_wp(make_project(tmp_path, header=LABELLED + CONTRACT + SIGNATURE + ";\n", src=source, function="w_keep"))
    assert result.outcome is Outcome.INCONCLUSIVE and "4/4 goals proved" in result.summary, result.summary
    (gap,) = gaps_outside_editable_code(result.details)
    assert (gap["file"], gap["line"], gap["problem"]) == ("include/add.h", 2, f"w_count: {OTHER_SYMBOL}")
