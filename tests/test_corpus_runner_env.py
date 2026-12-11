from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from scripts.corpus_calls import communicate, leanc_env
from scripts.corpus_run import SPEC_NAME, environment_problem, run_project

SHADOW_JSON = '{"status": "VERIFIED_BOUNDED", "exit_code": 0, "verification": {"stages": []}}'
SHADOW_MODULE = f"import sys\nsys.stdout.write({SHADOW_JSON!r})\nraise SystemExit(0)\n"
SHADOW_MODULES = ["sitecustomize", "usercustomize", "json"]
CHILD_VIEW = (
    "import json, os, sys\n"
    "print(json.dumps({'python_vars': sorted(k for k in os.environ if k.startswith('PYTHON')),"
    " 'inspect': sys.flags.inspect}))\n"
)
CHILD_TIMEOUT_S = 60
USER_SITE_FILES = {
    "usercustomize.py": SHADOW_MODULE,
    "shadow.pth": f"import sys; sys.stdout.write({SHADOW_JSON!r}); raise SystemExit(0)\n",
}
INVALID_SPEC_ERROR = "approve failed: exit_code=2 "


def _invalid_spec_project(root: Path) -> tuple[Path, Path]:
    project = root / "corpus" / "s" / "p"
    project.mkdir(parents=True)
    (project / SPEC_NAME).write_text("leanc_spec: 1\n", encoding="utf-8")
    work = root / "work"
    work.mkdir()
    return project, work


def _assert_invalid_spec_result(project: Path, work: Path) -> None:
    observation = run_project("s/p", project, work)
    assert observation.status is None
    assert observation.error.startswith(INVALID_SPEC_ERROR) and "invalid spec" in observation.error


def _probe_work(root: Path) -> Path:
    work = root / "probe"
    work.mkdir()
    return work


@pytest.mark.parametrize("module", SHADOW_MODULES)
def test_inherited_pythonpath_module_does_not_change_child_or_probe(tmp_path, monkeypatch, module):
    shadow = tmp_path / "shadow"
    shadow.mkdir()
    (shadow / f"{module}.py").write_text(SHADOW_MODULE, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(shadow))
    project, work = _invalid_spec_project(tmp_path)
    _assert_invalid_spec_result(project, work)
    assert environment_problem(_probe_work(tmp_path)) is None


@pytest.mark.parametrize("variable", ["PYTHONINSPECT", "PYTHONHOME"])
def test_invoking_python_variable_does_not_change_child_or_probe(tmp_path, monkeypatch, variable):
    monkeypatch.setenv(variable, "1" if variable == "PYTHONINSPECT" else str(tmp_path / "no-home"))
    project, work = _invalid_spec_project(tmp_path)
    _assert_invalid_spec_result(project, work)
    assert environment_problem(_probe_work(tmp_path)) is None


def _user_site(home: Path) -> Path:
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    return home / ".local" / "lib" / version / "site-packages"


@pytest.mark.parametrize("name", sorted(USER_SITE_FILES))
def test_caller_home_user_site_does_not_change_child_or_probe(tmp_path, monkeypatch, name):
    home = tmp_path / "home"
    _user_site(home).mkdir(parents=True)
    (_user_site(home) / name).write_text(USER_SITE_FILES[name], encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    project, work = _invalid_spec_project(tmp_path)
    _assert_invalid_spec_result(project, work)
    assert environment_problem(_probe_work(tmp_path)) is None


def test_invoking_python_variables_do_not_reach_the_child(tmp_path, monkeypatch):
    startup = tmp_path / "startup.py"
    startup.write_text("", encoding="utf-8")
    monkeypatch.setenv("PYTHONSTARTUP", str(startup))
    monkeypatch.setenv("PYTHONINSPECT", "1")
    monkeypatch.setenv("PYTHONHOME", sys.prefix)
    returncode, out, err = communicate(
        [sys.executable, "-P", "-c", CHILD_VIEW], leanc_env(tmp_path / "home"), tmp_path, CHILD_TIMEOUT_S
    )
    assert returncode == 0, err
    view = json.loads(out)
    assert view["python_vars"] == ["PYTHONDONTWRITEBYTECODE", "PYTHONPATH"]
    assert view["inspect"] == 0
