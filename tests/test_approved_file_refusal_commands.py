from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from leanc.backends.approved_view import CHANGED_WITHOUT_EDITABLE_FILES
from leanc.cli import main
from leanc.foundation.status import EXIT_CODES, Status

SOURCE = "src/checked_add.c"
DRIVER = "tests/test_checked_add.c"
HARNESS = "harness/checked_add_harness.c"
WHITE_BOX = f'#include "checked_add.h"\n#define checked_add checked_add_copy\n#include "../{SOURCE}"\n#undef checked_add\n'
PRESENCE = f'#if __has_include("../{SOURCE}")\nextern int beside;\n#endif\n'
REFUSED_FILES = [
    pytest.param(DRIVER, WHITE_BOX, f"the object of the driver {DRIVER} enters the editable file {SOURCE}", id="driver"),
    pytest.param(HARNESS, PRESENCE, f"the text of the harness {HARNESS} {CHANGED_WITHOUT_EDITABLE_FILES}", id="harness"),
]
NOT_ATTEMPTED = "repair not attempted, no provider was called: "

pytestmark = pytest.mark.usefixtures("needs_toolchain", "needs_bwrap")


def _run(capsys, *argv: str) -> tuple[int, dict]:
    rc = main([*argv, "--json"])
    return rc, json.loads(capsys.readouterr().out)


def _approved(capsys, example_copy: Callable[[str], Path], file: str, first_lines: str) -> Path:
    project = example_copy("int_overflow")
    approved = project / file
    approved.write_text(first_lines + approved.read_text())
    rc, _ = _run(capsys, "spec", "approve", str(project / "spec.yaml"), "--by", "t", "--yes")
    assert rc == 0
    return project


@pytest.mark.parametrize("file, first_lines, problem", REFUSED_FILES)
def test_a_problem_of_an_approved_file_stops_repair_before_the_provider(capsys, example_copy, file, first_lines, problem):
    project = _approved(capsys, example_copy, file, first_lines)
    rc, data = _run(capsys, "repair", str(project / "spec.yaml"), "--provider", "mock")
    assert rc == EXIT_CODES[Status.COUNTEREXAMPLE_FOUND] and data["provider"] is None and "repair_rounds" not in data
    [message] = data["messages"]
    assert message.startswith(NOT_ATTEMPTED + problem), message


@pytest.mark.parametrize("file, first_lines, problem", REFUSED_FILES)
def test_a_reverted_candidate_names_the_problem_of_the_approved_file(capsys, example_copy, file, first_lines, problem):
    project = _approved(capsys, example_copy, file, first_lines)
    source = project / SOURCE
    source.write_text(source.read_text().replace("int sum;", "int sum"))
    rc, data = _run(capsys, "repair", str(project / "spec.yaml"), "--provider", "mock", "--max-rounds", "1")
    assert rc == EXIT_CODES[Status.REPAIR_EXHAUSTED]
    [repair_round] = data["repair_rounds"]
    assert repair_round["reverted"] and problem in repair_round["note"], repair_round["note"]
