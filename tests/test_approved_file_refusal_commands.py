from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from leanc.backends.approved_view import CHANGED_WITHOUT_EDITABLE_FILES
from leanc.cli import main
from leanc.foundation.status import EXIT_CODES, Status
from leanc.pipeline.attempt_feedback import SPEC_REMEDY

SOURCE = "src/checked_add.c"
DRIVER = "tests/test_checked_add.c"
HARNESS = "harness/checked_add_harness.c"
WHITE_BOX = f'#include "checked_add.h"\n#define checked_add checked_add_copy\n#include "../{SOURCE}"\n#undef checked_add\n'
PRESENCE = f'#if __has_include("../{SOURCE}")\nextern int beside;\n#endif\n'
ASSIGNING = '#include "leanc.h"\nstatic inline void one(int x) { LEANC_ASSUME(x = 1); }\n'
ENTERS_THE_SOURCE = f"the object of the driver {DRIVER} enters the editable file {SOURCE}"
OTHER_WITHOUT_THE_SOURCE = f"the text of the harness {HARNESS} {CHANGED_WITHOUT_EDITABLE_FILES}"
REFUSED_FILES = [
    pytest.param(DRIVER, WHITE_BOX, ENTERS_THE_SOURCE, id="driver"),
    pytest.param(HARNESS, PRESENCE, OTHER_WITHOUT_THE_SOURCE, id="harness"),
    pytest.param(HARNESS, ASSIGNING, f"1 assignment(s) used as a condition or converted to _Bool outside the editable files ({HARNESS}:2: ", id="assigns"),
]
NOT_ATTEMPTED = "repair not attempted, no provider was called: "

pytestmark = pytest.mark.usefixtures("needs_toolchain", "needs_bwrap")


def _run(capsys, *argv: str) -> tuple[int, dict]:
    rc = main([*argv, "--json"])
    return rc, json.loads(capsys.readouterr().out)


def _approved(capsys, example_copy: Callable[[str], Path], added: dict[str, str]) -> Path:
    project = example_copy("int_overflow")
    for file, first_lines in added.items():
        approved = project / file
        approved.write_text(first_lines + approved.read_text())
    rc, _ = _run(capsys, "spec", "approve", str(project / "spec.yaml"), "--by", "t", "--yes")
    assert rc == 0
    return project


@pytest.mark.parametrize("file, first_lines, problem", REFUSED_FILES)
def test_a_problem_of_an_approved_file_stops_repair_before_the_provider(capsys, example_copy, file, first_lines, problem):
    project = _approved(capsys, example_copy, {file: first_lines})
    rc, data = _run(capsys, "repair", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.COUNTEREXAMPLE_FOUND] and data["provider"] is None and "repair_rounds" not in data
    [message] = data["messages"]
    assert message.startswith(NOT_ATTEMPTED + problem) and message.endswith(SPEC_REMEDY), message


def test_the_problems_of_all_approved_files_are_named_once_in_one_message(capsys, example_copy):
    project = _approved(capsys, example_copy, {DRIVER: WHITE_BOX, HARNESS: PRESENCE + ASSIGNING})
    rc, data = _run(capsys, "repair", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.COUNTEREXAMPLE_FOUND] and data["provider"] is None
    [message] = data["messages"]
    named = (ENTERS_THE_SOURCE, OTHER_WITHOUT_THE_SOURCE, "outside the editable files", SPEC_REMEDY)
    assert [message.count(text) for text in named] == [1, 1, 1, 1], message


@pytest.mark.parametrize("file, first_lines, problem", REFUSED_FILES)
def test_a_reverted_candidate_names_the_problem_of_the_approved_file(capsys, example_copy, file, first_lines, problem):
    project = _approved(capsys, example_copy, {file: first_lines})
    source = project / SOURCE
    source.write_text(source.read_text().replace("int sum;", "int sum"))
    rc, data = _run(capsys, "repair", str(project / "spec.yaml"), "--provider", "mock", "--max-rounds", "3")
    assert rc == EXIT_CODES[Status.REPAIR_EXHAUSTED]
    [repair_round] = data["repair_rounds"]
    assert repair_round["reverted"] and repair_round["note"].count(problem) == 1, repair_round["note"]
    [message] = data["messages"]
    assert "stopped early: " + problem in message, message
