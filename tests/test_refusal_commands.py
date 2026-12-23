from __future__ import annotations

import json
from pathlib import Path

import pytest
from inductive_gate_support import iset_context
from record_layout_support import layout_spec
from review_support import write_project

from leanc.backends.cbmc.flag_effects import static_flag_refusal
from leanc.backends.cbmc.operand_conversions import OPERAND_RULE_ID
from leanc.backends.inductive import run_inductive
from leanc.cli import main
from leanc.foundation.models import Diagnostic, Location, StageResult, VerificationResult
from leanc.foundation.status import EXIT_CODES, Outcome, Status
from leanc.pipeline.attempt_feedback import refusals_in_approved_files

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
OTHER_PROGRAM_FOR_CBMC = {
    "text": (LEVEL_BY_MACRO.format("__clang__"), f"print different project text at {HEADER_OF_THE_EXAMPLE}:"),
    "word": ("static inline int known(int x) { return __builtin_constant_p(x); }\n", f"{HEADER_OF_THE_EXAMPLE}:20: '__builtin_constant_p' is"),
    "enum operand": (
        "enum lv { LV_A, LV_B };\nstatic inline int lv(void) { __typeof__((enum lv)0 - 1) w = 0; return w - 1 < 0; }\n",
        f"{HARNESS_OF_THE_EXAMPLE} in lv(): ",
    ),
}
SIZE_ONLY_THE_LAST_STEP_COMPARES = "#include <stdarg.h>\nstatic inline int bytes(void) { return (int)sizeof(va_list); }\n"
SIZE_NAMED = f"sizeof ( va_list ) at {HEADER_OF_THE_EXAMPLE}:21 is 8 for CBMC and 24 for clang"


def _run(capsys, *argv: str) -> tuple[int, dict, str]:
    rc = main([*argv, "--json"])
    captured = capsys.readouterr()
    return rc, json.loads(captured.out), captured.err


def _approved_example(capsys, example_copy, flag: str = "-Wall", header_code: str = "") -> Path:
    project = example_copy("int_overflow")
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
def test_a_problem_in_an_approved_file_stops_repair_before_the_provider(capsys, example_copy, needs_toolchain, header_code, named):
    project = _approved_example(capsys, example_copy, header_code=header_code)
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.COUNTEREXAMPLE_FOUND] and data["provider"] is None and "repair_rounds" not in data
    [message] = data["messages"]
    assert message.startswith("repair not attempted, no provider was called: ") and named in message


def test_only_a_problem_outside_the_editable_files_rules_out_every_candidate():
    spec = layout_spec()
    places = {"src/w.c": False, "include/w.h": True, spec.verification.harness: True}
    found = [Diagnostic(tool="cbmc", rule_id=OPERAND_RULE_ID, severity="error", message="m", location=Location(file=file)) for file in places]
    other = Diagnostic(tool="cbmc", rule_id="vacuity", severity="error", message="m", location=Location(file="include/w.h"))
    stage = StageResult(stage="cbmc", outcome=Outcome.ERROR, status=Status.TOOL_ERROR, diagnostics=[*found, other])
    refusals = refusals_in_approved_files(VerificationResult(run_id="r", status=Status.TOOL_ERROR, stages=[stage]), spec)
    assert refusals == [f"{file}: m" for file, approved in places.items() if approved]


def test_a_problem_in_an_approved_file_that_a_candidate_reveals_ends_the_rounds(capsys, example_copy, needs_toolchain):
    project = _approved_example(capsys, example_copy, header_code=SIZE_ONLY_THE_LAST_STEP_COMPARES)
    rc, data, _ = _run(capsys, "run", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.REPAIR_EXHAUSTED]
    [repair_round] = data["repair_rounds"]
    assert repair_round["reverted"] and "cbmc ERROR: clang and CBMC do not agree" in repair_round["note"]
    [message] = data["messages"]
    assert "after 1 round(s)" in message and "stopped early: " in message and SIZE_NAMED in message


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
