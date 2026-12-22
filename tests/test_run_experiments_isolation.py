from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts import corpus_calls, run_experiments
from scripts.corpus_calls import CHILD_INTERPRETER_FLAGS

SHADOW_MODULE = "leanc_experiment_shadow_probe"
MARKER_NAME = "shadow_ran"
IMPORT_PROBE = f"import {SHADOW_MODULE}"
NO_FLAGS: tuple[str, ...] = ()


def _plant_shadow(directory: Path) -> Path:
    marker = directory / MARKER_NAME
    (directory / f"{SHADOW_MODULE}.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('x', encoding='utf-8')\n",
        encoding="utf-8",
    )
    return marker


def _import_under(flags: tuple[str, ...], directory: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *flags, "-c", IMPORT_PROBE],
        cwd=directory,
        capture_output=True,
        text=True,
        check=False,
    )


def test_without_the_flags_the_working_directory_is_on_sys_path(tmp_path):
    marker = _plant_shadow(tmp_path)
    result = _import_under(NO_FLAGS, tmp_path)
    assert result.returncode == 0, result.stderr
    assert marker.exists()


def test_the_child_interpreter_flags_keep_the_working_directory_off_sys_path(tmp_path):
    marker = _plant_shadow(tmp_path)
    result = _import_under(CHILD_INTERPRETER_FLAGS, tmp_path)
    assert result.returncode != 0 and "No module named" in result.stderr
    assert not marker.exists()


def test_leanc_invokes_the_child_with_the_isolation_flags_before_the_module(monkeypatch, tmp_path):
    started: list[list[str]] = []

    def fake_communicate(argv, env, cwd, timeout):
        started.append(argv)
        return 0, "{}", ""

    monkeypatch.setattr(corpus_calls, "communicate", fake_communicate)
    run_experiments.leanc(["verify", "spec.yaml"], {}, tmp_path)
    argv = started[0]
    assert argv[0] == sys.executable
    module_at = argv.index("-m")
    assert tuple(argv[1:module_at]) == CHILD_INTERPRETER_FLAGS
    assert argv[module_at : module_at + 2] == ["-m", "leanc"]
