from __future__ import annotations

from dataclasses import replace

import pytest
from native_replay_support import BIASED_HEADER, HEADER, OWN_END, SIMPLE, SOURCE, replay_project, replayed, statement
from own_build_support import translated_as

from leanc.backends.cbmc import native_replay, run_cbmc
from leanc.backends.cbmc.assumptions import native_replay_statement
from leanc.backends.cbmc.native_replay import BUILDS_DISAGREE, CHANGED_COPIES, NOT_OPTIMISED, SAME_INPUT_PASSES
from leanc.backends.cbmc.replay_request import STOPPED_BECAUSE, run_endings
from leanc.backends.sanitizer.own_build import LACKS_AN_INSTRUCTION
from leanc.foundation.status import Outcome

OPTIMISED = ("-O2",)
WRONG_FOR_SEVEN = SOURCE.replace("return value * 2;", "return value * 2 + (value == 7);")
OWN_BUILD = "own_build"


@pytest.mark.parametrize("copies", [0, CHANGED_COPIES], ids=["inputs of CBMC", "changed copies"])
def test_a_wrong_translation_is_found_with_the_inputs_that_the_build_with_sanitizers_passed(copies, tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "CHANGED_COPIES", copies)
    source = SOURCE if copies else SOURCE.replace("return", "if (value == 7) return 14;\n    return")
    result = run_cbmc(translated_as(replay_project(tmp_path, SIMPLE, source, flags=OPTIMISED), WRONG_FOR_SEVEN))
    assert result.outcome is Outcome.INCONCLUSIVE and BUILDS_DISAGREE in result.summary, result.summary
    chosen_by = native_replay.CHANGED_COPY if copies else native_replay.CHOSEN_BY_CBMC
    assert chosen_by.format(values="nondet_int()=7") in result.summary
    assert result.summary.endswith(f"fails the check `doubled == value + value` at harness/h.c:11{SAME_INPUT_PASSES}")


def test_a_right_translation_runs_every_input_once_more(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, SIMPLE, flags=OPTIMISED))
    assert result.outcome is Outcome.PASS, result.summary
    repeated = replayed(result)[OWN_BUILD]
    assert repeated == {"inputs": 8, "not_completed": {}, "runs_not_kept": 0}
    assert "(compile.flags as they are, no sanitizers), 8 of the 8 different inputs that ran to the end did so again" in statement(result)


def test_a_project_without_optimisation_is_not_built_once_more(tmp_path, needs_toolchain):
    ctx = translated_as(replay_project(tmp_path, SIMPLE, flags=("-O0",)), WRONG_FOR_SEVEN)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS and replayed(result)[OWN_BUILD] == {"not_run": NOT_OPTIMISED}, result.summary
    assert f"not repeated with the editable sources compiled exactly as the project does ({NOT_OPTIMISED})" in statement(result)


def test_a_third_program_that_does_not_link_leaves_the_other_two_as_evidence(tmp_path, needs_toolchain):
    without_the_function = translated_as(replay_project(tmp_path / "right", SIMPLE, flags=OPTIMISED), "int another;\n")
    result = run_cbmc(without_the_function)
    assert result.outcome is Outcome.PASS and replayed(result)["changed_copies"]["inputs"] == CHANGED_COPIES, result.summary
    assert "clang (build without sanitizers)" in replayed(result)[OWN_BUILD]["not_run"]
    biased = SOURCE.replace("value * 2", "value * 2 + (value == 7 ? BIAS : 0)")
    wrong = run_cbmc(translated_as(replay_project(tmp_path / "wrong", OWN_END + SIMPLE, biased, BIASED_HEADER, flags=OPTIMISED), "int another;\n"))
    assert wrong.outcome is Outcome.INCONCLUSIVE and "nondet_int()=7" in wrong.summary, wrong.summary


WITH_A_SCRATCH_BLOCK = """#include <stdlib.h>
#include "p.h"
int twice(int value)
{
    int *copy = malloc(sizeof *copy);
    if (copy == NULL)
        return value * 2;
    *copy = value;
    value = *copy;
    free(copy);
    return value * 2;
}
"""
TWO_CALLS = SIMPLE.replace("    LEANC_REACH", "    int other = nondet_int();\n    LEANC_ASSUME(other > 0 && other < 9);\n    assert(twice(other) == other + other);\n    LEANC_REACH")


def test_a_block_that_the_optimiser_removes_does_not_stop_the_runs_behind_it(tmp_path, needs_toolchain):
    right = run_cbmc(replay_project(tmp_path / "right", TWO_CALLS, WITH_A_SCRATCH_BLOCK, flags=OPTIMISED))
    assert right.outcome is Outcome.PASS, right.summary
    assert replayed(right)[OWN_BUILD]["inputs"] > 0 and not replayed(right)[OWN_BUILD]["not_completed"]
    other = WITH_A_SCRATCH_BLOCK.replace("free(copy);\n    return value * 2;", "free(copy);\n    return value * 2 + (value == 7);")
    wrong = run_cbmc(translated_as(replay_project(tmp_path / "wrong", TWO_CALLS, WITH_A_SCRATCH_BLOCK, flags=OPTIMISED), other))
    assert wrong.outcome is Outcome.INCONCLUSIVE and BUILDS_DISAGREE in wrong.summary, wrong.summary


REQUEST_BEHIND_A_CALL = """int main(void)
{
    assert(twice(3) == 6);
    int *cleared = calloc(1, sizeof *cleared), *request = malloc(sizeof *request);
    LEANC_ASSUME(cleared != NULL && request != NULL && *request > 0 && *request < 9);
    int doubled = twice(*request);
    LEANC_REACH("called");
    assert(doubled + *cleared == *request + *request);
    return 0;
}
"""


@pytest.mark.parametrize("allocated", ["malloc(sizeof *copy)", "calloc(1, sizeof *copy)", "malloc(3 * sizeof *copy)"])
def test_a_request_of_the_harness_keeps_its_value_behind_a_removed_block(allocated, tmp_path, needs_toolchain):
    source = WITH_A_SCRATCH_BLOCK.replace("malloc(sizeof *copy)", allocated)
    wrong = source.replace("free(copy);\n    return value * 2;", "free(copy);\n    return value * 2 + (value == 7);")
    result = run_cbmc(translated_as(replay_project(tmp_path, REQUEST_BEHIND_A_CALL, source, flags=OPTIMISED), wrong))
    assert result.outcome is Outcome.INCONCLUSIVE and BUILDS_DISAGREE in result.summary, result.summary


def test_an_instruction_that_the_processor_lacks_is_named_as_a_cause(tmp_path, needs_toolchain):
    unknown_instruction = SOURCE.replace("return value * 2;", '__asm__("ud2");\n    return value * 2;')
    result = run_cbmc(translated_as(replay_project(tmp_path, SIMPLE, flags=OPTIMISED), unknown_instruction))
    assert result.outcome is Outcome.INCONCLUSIVE and "ends before the end of the harness with signal 4" in result.summary, result.summary
    assert result.summary.endswith(LACKS_AN_INSTRUCTION)


UNSET_FLAG = """struct item { _Bool set; int number; };
int main(void)
{
    struct item *item = malloc(sizeof *item);
    int value = nondet_int();
    LEANC_ASSUME(value > 0 && value < 9);
    item->number = value;
    int doubled = twice_of(item);
    LEANC_REACH("called");
    assert(doubled == value + value);
    return 0;
}
"""
READS_THE_FLAG = """#include "p.h"
int twice(int value) { return value * 2; }
int twice_of(const struct item *item) { return item->set ? twice(item->number) : item->number + item->number; }
"""


def test_a_byte_that_is_no_bool_is_not_given_to_a_build_that_cannot_report_it(tmp_path, needs_toolchain):
    header = HEADER + "struct item { _Bool set; int number; };\nint twice_of(const struct item *item);\n"
    harness = UNSET_FLAG.partition("\n")[2]
    result = run_cbmc(replay_project(tmp_path, harness, READS_THE_FLAG, header, flags=OPTIMISED))
    assert result.outcome is Outcome.PASS, result.summary
    assert replayed(result)[OWN_BUILD]["inputs"] > 0 and not replayed(result)[OWN_BUILD]["not_completed"]


@pytest.mark.parametrize("kept", [0, 3])
def test_runs_with_too_much_input_to_keep_are_counted(kept, tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "run_endings", lambda printed: replace(run_endings(printed), finished=run_endings(printed).finished[:kept]))
    result = run_cbmc(replay_project(tmp_path, SIMPLE, flags=OPTIMISED))
    assert result.outcome is Outcome.PASS, result.summary
    runs = (replayed(result), replayed(result)["changed_copies"])
    ended = sum(found["inputs"] - sum(found["not_completed"].values()) for found in runs)
    own_build = replayed(result)[OWN_BUILD]
    if kept:
        assert own_build["runs_not_kept"] == ended - kept
        assert f"{ended - kept} more runs came to the end, but their inputs are too large to be kept" in statement(result)
    else:
        assert own_build == {"not_run": native_replay.TOO_LARGE_TO_KEEP.format(ended)} and own_build["not_run"] in statement(result)


def test_the_statement_says_why_an_input_did_not_end_there_too():
    own_build = {"inputs": 5, "not_completed": {STOPPED_BECAUSE[70]: 2}, "runs_not_kept": 0}
    copies = {"inputs": 0, "not_completed": {}, "from_comparisons": 0}
    text = native_replay_statement({"inputs": 5, "not_completed": {}, "changed_copies": copies, OWN_BUILD: own_build})
    assert "3 of the 5 different inputs" in text and text.endswith(f"not completed there: 2: {STOPPED_BECAUSE[70]}")
