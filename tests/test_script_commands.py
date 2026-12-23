from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys

import pytest

from scripts.corpus_calls import REPO

PARALLEL_COMMANDS = ("scripts.corpus", "scripts.refusal_faults", "scripts.run_experiments", "scripts.sharded_suite")
STARTS_NO_RUN = "--jobs=0"


@pytest.mark.parametrize("command", PARALLEL_COMMANDS)
def test_a_script_whose_imports_come_from_another_checkout_is_refused(tmp_path, command):
    script = tmp_path / f"{command.replace('.', '/')}.py"
    script.parent.mkdir()
    shutil.copy(REPO / script.relative_to(tmp_path), script)
    ran = subprocess.run([sys.executable, str(script), STARTS_NO_RUN], cwd=tmp_path, capture_output=True, text=True,
                         env=os.environ | {"PYTHONPATH": str(REPO)}, check=False)
    assert ran.returncode == 2 and f"would test {REPO}, where its imports come from" in ran.stderr


@pytest.mark.parametrize("jobs", ["0", "-1", "two"])
@pytest.mark.parametrize("command", PARALLEL_COMMANDS)
def test_a_job_count_that_is_no_positive_number_is_refused(capsys, command, jobs):
    with pytest.raises(SystemExit) as refused:
        importlib.import_module(command).main([f"--jobs={jobs}"])
    assert refused.value.code == 2 and "argument --jobs" in capsys.readouterr().err
