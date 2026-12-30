from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from leanc.cli import main
from leanc.foundation.status import Status

PROJECTS = Path(__file__).parent / "fixtures" / "repairs"
ROUNDS = {"box_never_opened": 1, "box_closed_by_a_candidate": 2, "clamp_never_called": 1, "grade_without_a_return": 1}


@pytest.mark.usefixtures("needs_toolchain", "needs_bwrap")
@pytest.mark.parametrize("name", ROUNDS)
def test_repair_goes_on_where_only_a_run_of_the_harness_shows_the_problem(capsys, tmp_path, name):
    project = tmp_path / name
    shutil.copytree(PROJECTS / name, project)
    assert main(["spec", "approve", str(project / "spec.yaml"), "--by", "t", "--yes"]) == 0
    capsys.readouterr()
    code = main(["repair", str(project / "spec.yaml"), "--provider", "mock", "--json"])
    ended = json.loads(capsys.readouterr().out)
    assert code == 0 and ended["status"] == Status.VERIFIED_BOUNDED.value, ended["messages"]
    assert len(ended["repair_rounds"]) == ROUNDS[name]
