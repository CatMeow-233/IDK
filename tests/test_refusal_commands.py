from __future__ import annotations

import json
from pathlib import Path

import pytest
from inductive_gate_support import iset_context
from record_layout_support import HARNESS_FILE, SOURCE_FILE, layout_project
from review_support import write_project

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.flag_effects import static_flag_refusal
from leanc.backends.cbmc.gate import OPERAND_AGREEMENT
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.unknown_pointers import UNKNOWN_POINTERS_DETAIL
from leanc.backends.inductive import run_inductive
from leanc.cli import main
from leanc.foundation.status import EXIT_CODES, Outcome, Status

REFUSED_FLAG = "-ffast-math"
OPTIMISED_FLAG = "-O2"
NAMED_IN_MESSAGE = f"compile.flags {REFUSED_FLAG} rule out a verified verdict"
FLAGS_OF_THE_PROJECT = "flags: ["
SOURCE_OF_THE_EXAMPLE = "src/checked_add.c"
HEADER_OF_THE_EXAMPLE = "include/checked_add.h"
DECLARATION_OF_THE_EXAMPLE = "int checked_add(int a, int b, int *out);\n"
LEVEL_BY_MACRO = "#ifdef {}\n#define LEVEL 1\n#else\n#define LEVEL 2\n#endif\ninline int level(void) {{ return LEVEL; }}\n"
OPTIMISED_CODE = LEVEL_BY_MACRO.format("__OPTIMIZE__")
NAMED_CODE = f"change the preprocessed text of the project's own code ({HEADER_OF_THE_EXAMPLE}:"
HARNESS_OF_THE_EXAMPLE = "harness/checked_add_harness.c"
POINTER_OF_THE_EXAMPLE = "int *out = nondet_bool() ? NULL : &out_cell;"
POINTER_OF_AN_ASSUMPTION = "int *out; LEANC_ASSUME(out == NULL || out == &out_cell);"
POINTER_WITH_AN_ASSUMPTION = f"{POINTER_OF_THE_EXAMPLE} LEANC_ASSUME(out == NULL || out == &out_cell);"
OTHER_PROGRAM_FOR_CBMC = {
    "text": (LEVEL_BY_MACRO.format("__clang__"), f"print different project text at {HEADER_OF_THE_EXAMPLE}:"),
    "word": ("static inline int known(int x) { return __builtin_constant_p(x); }\n", f"{HEADER_OF_THE_EXAMPLE}:20: '__builtin_constant_p' is"),
    "enum operand": (
        "enum lv { LV_A, LV_B };\nstatic inline int lv(void) { __typeof__((enum lv)0 - 1) w = 0; return w - 1 < 0; }\n",
        f"{HARNESS_OF_THE_EXAMPLE} in lv(): ",
    ),
}
OVERFLOW_TEST_BY_COMPILER = """#ifndef NULL
#define NULL ((void *)0)
#endif
#ifdef __clang__
static inline int add_wraps(int a, int b) { int r; return __builtin_sadd_overflow(a, b, &r); }
#else
static inline int add_wraps(int a, int b) { long long r = (long long)a + b; return r > INT_MAX || r < INT_MIN; }
#endif
"""
ADDS_WITHOUT_A_NULL_CHECK = (
    '#include "checked_add.h"\nint checked_add(int a, int b, int *out)\n{\n'
    "    if (add_wraps(a, b)) {\n        return CHECKED_ADD_ERR_OVERFLOW;\n    }\n    *out = a + b;\n    return CHECKED_ADD_OK;\n}\n"
)
ADDS_A_LIBRARY_NUMBER = (
    '#include "checked_add.h"\n#include <stdlib.h>\nint checked_add(int a, int b, int *out)\n{\n'
    '    if (out == NULL) {\n        return CHECKED_ADD_ERR_NULL;\n    }\n    *out = a + b + atoi("0");\n    return CHECKED_ADD_OK;\n}\n'
)
WRITES_THROUGH_A_POINTER_WITHOUT_A_VALUE = (
    '#include "checked_add.h"\nint checked_add(int a, int b, int *out)\n{\n'
    "    int *cell;\n    if (out == NULL) {\n        return CHECKED_ADD_ERR_NULL;\n    }\n"
    "    *cell = a > 0 ? b : 0;\n    return CHECKED_ADD_OK;\n}\n"
)
SETS_THE_POINTER_ON_ONE_PATH = (
    '#include "checked_add.h"\nstatic int opened(int *out, int **cell)\n{\n    if (out == NULL) {\n        return CHECKED_ADD_ERR_NULL;\n    }\n'
    "    *cell = out;\n    return CHECKED_ADD_OK;\n}\nint checked_add(int a, int b, int *out)\n{\n    int *cell;\n"
    "    if (opened(out, &cell) != CHECKED_ADD_OK) {\n        return CHECKED_ADD_ERR_NULL;\n    }\n"
    "    if ((b > 0 && a > INT_MAX - b) || (b < 0 && a < INT_MIN - b)) {\n        return CHECKED_ADD_ERR_OVERFLOW;\n    }\n"
    "    *cell = a + b;\n    return CHECKED_ADD_OK;\n}\n"
)
CLEARS_A_MEMBER = "    static struct { int sum, times; } last;\n    memset(&last.sum, 0, 2 * sizeof(short));\n"
SETS_IT_BESIDE_A_CLEARED_MEMBER = SETS_THE_POINTER_ON_ONE_PATH.replace("    *cell = a + b;\n", f"{CLEARS_A_MEMBER}    *cell = a + b;\n").replace(
    "\n", "\n#include <string.h>\n", 1
)
WRITES_THROUGH_IT_IN_DEAD_CODE = WRITES_THROUGH_A_POINTER_WITHOUT_A_VALUE.replace(
    "    *cell = a > 0 ? b : 0;\n", "    if (a > b && b > a) {\n        *cell = b;\n    }\n"
)
COPIES_TO_A_POINTER_WITHOUT_A_VALUE = WRITES_THROUGH_A_POINTER_WITHOUT_A_VALUE.replace(
    "    *cell = a > 0 ? b : 0;\n", "    memcpy(cell, &b, sizeof b);\n"
).replace("\n", "\n#include <string.h>\n", 1)
UNSET_CELL = "cell in checked_add()"
UNSET_POINTERS = {
    "read by no assumption": (POINTER_OF_THE_EXAMPLE, WRITES_THROUGH_A_POINTER_WITHOUT_A_VALUE, Outcome.FAIL, UNSET_CELL),
    "beside an assumption": (POINTER_WITH_AN_ASSUMPTION, WRITES_THROUGH_A_POINTER_WITHOUT_A_VALUE, Outcome.FAIL, UNSET_CELL),
    "on a path that is not taken": (POINTER_WITH_AN_ASSUMPTION, SETS_THE_POINTER_ON_ONE_PATH, Outcome.PASS, UNSET_CELL),
    "on such a path, beside a write to one member": (POINTER_WITH_AN_ASSUMPTION, SETS_IT_BESIDE_A_CLEARED_MEMBER, Outcome.INCONCLUSIVE, UNSET_CELL),
    "in code that never runs": (POINTER_WITH_AN_ASSUMPTION, WRITES_THROUGH_IT_IN_DEAD_CODE, Outcome.FAIL, UNSET_CELL),
    "given to memcpy": (POINTER_WITH_AN_ASSUMPTION, COPIES_TO_A_POINTER_WITHOUT_A_VALUE, Outcome.FAIL, "memcpy()"),
}
OTHER_TEXT_BY_THE_CODE = {
    "the first source calls the helper": (ADDS_WITHOUT_A_NULL_CHECK, "", "-Wall"),
    "the first candidate calls the helper": ("", ADDS_WITHOUT_A_NULL_CHECK, "-Wall"),
    "the first source gets an inline body of a system header": (ADDS_A_LIBRARY_NUMBER, "", OPTIMISED_FLAG),
}
SIZE_ONLY_THE_LAST_STEP_COMPARES = "#include <stdarg.h>\nstatic inline int bytes(void) { return (int)sizeof(va_list); }\n"
SIZE_NAMED = f"sizeof ( va_list ) at {HEADER_OF_THE_EXAMPLE}:21 is 8 for CBMC and 24 for clang"


def _run(capsys, *argv: str) -> tuple[int, dict, str]:
    rc = main([*argv, "--json"])
    captured = capsys.readouterr()
    return rc, json.loads(captured.out), captured.err


def _approved_example(capsys, example_copy, flag: str = "-Wall", header_code: str = "", pointer: str = POINTER_OF_THE_EXAMPLE) -> Path:
    project = example_copy("int_overflow")
    harness = project / HARNESS_OF_THE_EXAMPLE
    harness.write_text(harness.read_text().replace(POINTER_OF_THE_EXAMPLE, pointer))
    header = project / HEADER_OF_THE_EXAMPLE
    header.write_text(header.read_text().replace(DECLARATION_OF_THE_EXAMPLE, header_code + DECLARATION_OF_THE_EXAMPLE))
    spec = project / "spec.yaml"
    spec.write_text(spec.read_text().replace(FLAGS_OF_THE_PROJECT, f"{FLAGS_OF_THE_PROJECT}{flag}, "))
    rc, _, _ = _run(capsys, "spec", "approve", str(spec), "--by", "t", "--yes")
    assert rc == 0
    return project


def _flagged_project(root: Path, flag: str):
    return write_project(root, spec_edits=((FLAGS_OF_THE_PROJECT, f"{FLAGS_OF_THE_PROJECT}{flag}, "),))


def test_approval_warns_of_a_refused_flag_and_records_the_same(capsys, tmp_path):
    records = {}
    for flag, warned in ((OPTIMISED_FLAG, False), (REFUSED_FLAG, True)):
        rc, records[flag], err = _run(
            capsys, "spec", "approve", _flagged_project(tmp_path / flag, flag).spec, "--by", "t", "--yes"
        )
        assert rc == 0 and (NAMED_IN_MESSAGE in err) is warned
    assert set(records[OPTIMISED_FLAG]) == set(records[REFUSED_FLAG])
    assert REFUSED_FLAG not in json.dumps(records[REFUSED_FLAG])


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_review_warns_of_a_refused_flag_and_keeps_its_exit_code(capsys, tmp_path):
    rc, data, err = _run(capsys, "spec", "review", _flagged_project(tmp_path / "p", REFUSED_FLAG).spec)
    assert rc == 0 and NAMED_IN_MESSAGE in err and data["editable_definitions"]["complete"]


@pytest.mark.parametrize("command", ["run", "repair"])
def test_a_refused_flag_stops_repair_before_the_provider(capsys, example_copy, needs_toolchain, command):
    project = _approved_example(capsys, example_copy, REFUSED_FLAG)
    source = (project / SOURCE_OF_THE_EXAMPLE).read_text()
    rc, data, _ = _run(capsys, command, str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.COUNTEREXAMPLE_FOUND] and data["status"] == Status.COUNTEREXAMPLE_FOUND.value
    assert data["provider"] is None and "repair_rounds" not in data
    [message] = [m for m in data["messages"] if NAMED_IN_MESSAGE in m]
    assert message.startswith("repair not attempted, no provider was called: ")
    [cbmc] = [s for s in data["verification"]["stages"] if s["stage"] == "cbmc"]
    assert cbmc["outcome"] == Outcome.FAIL.value and NAMED_IN_MESSAGE in cbmc["summary"]
    assert (project / SOURCE_OF_THE_EXAMPLE).read_text() == source


def test_a_measured_refusal_stops_repair_before_the_provider(capsys, example_copy, needs_toolchain):
    project = _approved_example(capsys, example_copy, OPTIMISED_FLAG, OPTIMISED_CODE)
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.COUNTEREXAMPLE_FOUND] and data["status"] == Status.COUNTEREXAMPLE_FOUND.value
    assert data["provider"] is None and "repair_rounds" not in data
    [message] = data["messages"]
    assert message.startswith("repair not attempted, no provider was called: ") and NAMED_CODE in message


def test_a_reverted_candidate_is_told_the_measured_refusal(capsys, example_copy, needs_toolchain):
    project = _approved_example(capsys, example_copy, OPTIMISED_FLAG, OPTIMISED_CODE)
    source = project / SOURCE_OF_THE_EXAMPLE
    source.write_text(source.read_text().replace("int sum;", "int sum"))
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock", "--max-rounds", "1")
    assert rc == EXIT_CODES[Status.REPAIR_EXHAUSTED]
    [repair_round] = data["repair_rounds"]
    assert repair_round["reverted"] and NAMED_CODE in repair_round["note"]


@pytest.mark.parametrize("header_code, named", OTHER_PROGRAM_FOR_CBMC.values(), ids=OTHER_PROGRAM_FOR_CBMC)
def test_a_problem_of_the_harness_stops_repair_before_the_provider(capsys, example_copy, needs_toolchain, header_code, named):
    project = _approved_example(capsys, example_copy, header_code=header_code)
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.COUNTEREXAMPLE_FOUND] and data["provider"] is None and "repair_rounds" not in data
    [message] = data["messages"]
    assert message.startswith("repair not attempted, no provider was called: ") and named in message


@pytest.mark.parametrize("initial, proposed, flag", OTHER_TEXT_BY_THE_CODE.values(), ids=OTHER_TEXT_BY_THE_CODE)
def test_a_problem_that_depends_on_the_editable_code_leaves_repair_its_rounds(capsys, example_copy, needs_toolchain, initial, proposed, flag):
    project = _approved_example(capsys, example_copy, flag, OVERFLOW_TEST_BY_COMPILER)
    source, rounds = project / SOURCE_OF_THE_EXAMPLE, project / "mock" / "repair"
    source.write_text(initial or source.read_text())
    if proposed:
        proposal = json.loads((rounds / "round-1.json").read_text())
        (rounds / "round-2.json").write_text(json.dumps(proposal))
        (rounds / "round-1.json").write_text(json.dumps({**proposal, "files": {SOURCE_OF_THE_EXAMPLE: proposed}}))
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == 0 and data["status"] == Status.VERIFIED_BOUNDED.value, data["messages"]
    assert len(data["repair_rounds"]) == (2 if proposed else 1)


@pytest.mark.parametrize("pointer, proposed, outcome, named", UNSET_POINTERS.values(), ids=UNSET_POINTERS)
def test_a_pointer_that_the_code_leaves_unset_leaves_repair_its_rounds(
    capsys, example_copy, needs_toolchain, pointer, proposed, outcome, named
):
    project = _approved_example(capsys, example_copy, pointer=pointer)
    rounds = project / "mock" / "repair"
    good = (rounds / "round-1.json").read_text()
    bad = {**json.loads(good), "files": {SOURCE_OF_THE_EXAMPLE: proposed}}
    (project / SOURCE_OF_THE_EXAMPLE).write_text(WRITES_THROUGH_A_POINTER_WITHOUT_A_VALUE.replace("? b", "? a"))
    (rounds / "round-1.json").write_text(json.dumps(bad))
    (rounds / "round-2.json").write_text(good)
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == 0 and data["status"] == Status.VERIFIED_BOUNDED.value, data["messages"]
    first = json.loads((Path(data["run_dir"]) / "repair" / "round-1" / "verify" / "verification.json").read_text())
    [cbmc] = [stage for stage in first["stages"] if stage["stage"] == "cbmc"]
    passes = outcome is Outcome.PASS
    assert len(data["repair_rounds"]) == (1 if passes else 2) and cbmc["outcome"] == outcome.value
    unknown = cbmc["details"][UNKNOWN_POINTERS_DETAIL]
    assert bool(unknown) != passes and all(named in pointer for pointer in unknown)


@pytest.mark.parametrize("unit, recorded", [(SOURCE_FILE, []), (HARNESS_FILE, ["why"]), (None, [])])
def test_only_a_problem_of_the_harness_unit_holds_for_every_candidate(tmp_path, unit, recorded):
    gate = CbmcGate.start(layout_project(tmp_path, source="int a;\n"))
    gate.hold_problem(OPERAND_AGREEMENT, ToolProblem(Outcome.ERROR, "why", unit=unit))
    assert gate.details[APPROVED_FILE_PROBLEMS] == recorded


def test_a_problem_of_the_harness_that_a_candidate_reveals_ends_the_rounds(capsys, example_copy, needs_toolchain):
    project = _approved_example(capsys, example_copy, header_code=SIZE_ONLY_THE_LAST_STEP_COMPARES)
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.REPAIR_EXHAUSTED]
    [repair_round] = data["repair_rounds"]
    assert repair_round["reverted"] and "cbmc ERROR: clang and CBMC do not agree" in repair_round["note"]
    [message] = data["messages"]
    assert "after 1 round(s)" in message and "stopped early: " in message and SIZE_NAMED in message


def test_a_pointer_that_the_harness_leaves_open_stops_repair_before_the_provider(capsys, example_copy, needs_toolchain):
    project = _approved_example(capsys, example_copy, pointer=POINTER_OF_AN_ASSUMPTION)
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.COUNTEREXAMPLE_FOUND] and data["provider"] is None and "repair_rounds" not in data
    [message] = data["messages"]
    assert message.startswith("repair not attempted, no provider was called: no known object behind out in main()")


def test_a_refused_flag_stops_generation_before_the_provider(capsys, example_copy):
    project = _approved_example(capsys, example_copy, REFUSED_FLAG)
    (project / SOURCE_OF_THE_EXAMPLE).unlink()
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.UNKNOWN] and data["provider"] is None and "verification" not in data
    [message] = data["messages"]
    assert message.startswith("generation not attempted, no provider was called: ") and NAMED_IN_MESSAGE in message
    assert not (project / SOURCE_OF_THE_EXAMPLE).exists()


def test_an_optimised_build_is_still_repaired_to_a_verified_verdict(capsys, example_copy, needs_toolchain):
    project = _approved_example(capsys, example_copy, OPTIMISED_FLAG)
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == 0 and data["status"] == Status.VERIFIED_BOUNDED.value, data["messages"]


def test_the_inductive_gate_refuses_the_flag_before_its_build(tmp_path):
    ctx = iset_context(tmp_path, "fixed")
    ctx.spec.compile.flags.append(REFUSED_FLAG)
    res = run_inductive(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE and res.invocations == []
    assert static_flag_refusal(ctx.spec) in res.summary and NAMED_IN_MESSAGE in res.summary
