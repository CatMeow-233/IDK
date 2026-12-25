from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from cbmc_replay_support import write_executable

from leanc.foundation.runner import minimal_env, run_command
from leanc.foundation.sandbox import Sandbox, SandboxMounts, detect_sandbox
from leanc.pipeline import doctor
from leanc.toolchain import cadical
from leanc.toolchain.cadical import (
    CADICAL_ENV,
    EACH_SOLUTION_IS_CHECKED,
    MEASURED_CADICAL,
    cadical_directories,
    cadical_problem,
    find_cadical,
)
from leanc.toolchain.environment import environment_info, toolchain
from leanc.toolchain.tools import find_cbmc, tool_version

ROW = "cadical (cbmc and inductive gates)"
CLAUSES = 3
SATISFIABLE_FORMULA = f"p cnf 3 {CLAUSES}\n1 2 0\n-1 2 0\n1 -2 3 0\n"
UNSATISFIABLE_FORMULA = "p cnf 12 4\n1 0\n-1 12 0\n-12 0\n1 -12 0\n"


@pytest.fixture(autouse=True)
def _fresh_version_cache():
    tool_version.cache_clear()
    yield
    tool_version.cache_clear()


@pytest.fixture
def places(tmp_path, monkeypatch):
    lean, path = tmp_path / "lean" / "bin", tmp_path / "path"
    lean.mkdir(parents=True)
    path.mkdir()
    monkeypatch.delenv(CADICAL_ENV, raising=False)
    monkeypatch.setenv("PATH", str(path))
    monkeypatch.setattr(cadical, "find_lean", lambda: SimpleNamespace(cadical=str(lean / "cadical")) if (lean / "cadical").is_file() else None)
    monkeypatch.setattr(cadical, "find_tool", lambda name, env_var=None: found_in(path, name, env_var))
    return lean, path


def found_in(path: Path, name: str, env_var: str | None) -> str | None:
    wanted = os.environ[env_var] if env_var else str(path / name)
    return wanted if os.access(wanted, os.X_OK) else None


def solver(directory: Path, version: str) -> str:
    return write_executable(directory / "cadical", f"echo '{version}'")


def test_the_solver_of_lean_comes_before_the_one_on_path(places):
    lean, path = places
    assert find_cadical() is None
    on_path = solver(path, "1.7.3")
    assert find_cadical() == on_path
    beside_lean = solver(lean, "2.1.2")
    assert find_cadical() == beside_lean


def test_an_unmeasured_release_beside_lean_is_passed_over(places):
    lean, path = places
    solver(lean, "9.9.9")
    assert find_cadical() is None
    on_path = solver(path, "1.7.3")
    assert find_cadical() == on_path


def test_the_variable_decides_alone(places, monkeypatch, tmp_path):
    lean, _ = places
    solver(lean, "2.1.2")
    own = tmp_path / "own"
    own.mkdir()
    monkeypatch.setenv(CADICAL_ENV, solver(own, "1.7.3"))
    assert find_cadical() == str(own / "cadical")
    solver(own, "2.0.0")
    tool_version.cache_clear()
    assert find_cadical() is None
    monkeypatch.setenv(CADICAL_ENV, "none")
    assert find_cadical() is None


@pytest.mark.parametrize("version", ["2.1.3", "2.1.2-beta", "cadical 2.1.2", "12.1.2", ""])
def test_only_the_measured_releases_are_used(tmp_path, version):
    path = solver(tmp_path, version)
    problem = cadical_problem(path)
    assert problem is not None and problem.endswith(f"not {' or '.join(MEASURED_CADICAL)}")


@pytest.mark.parametrize("name", ["a;echo", "a b", "a\tb", "a`b", "a(b", "a'b", "a$b", "a\nb", "\u00e9", "a#b", "~a", "a=b"])
def test_a_path_that_a_shell_could_read_differently_is_refused_before_it_runs(tmp_path, monkeypatch, name):
    folder = tmp_path / name
    folder.mkdir()
    path = solver(folder, "2.1.2")
    monkeypatch.setattr(cadical, "tool_version", lambda _: pytest.fail("the program was started"))
    assert "holds a character" in cadical_problem(path)
    monkeypatch.setenv(CADICAL_ENV, path)
    assert find_cadical() is None


def test_a_link_is_judged_and_used_by_its_real_path(tmp_path, monkeypatch):
    unsafe, plain, link = tmp_path / "a;b", tmp_path / "plain", tmp_path / "cadical"
    unsafe.mkdir()
    plain.mkdir()
    link.symlink_to(solver(unsafe, "2.1.2"))
    monkeypatch.setenv(CADICAL_ENV, str(link))
    assert find_cadical() is None
    link.unlink()
    link.symlink_to(solver(plain, "2.1.2"))
    assert find_cadical() == str(plain / "cadical")


def test_the_installed_solver_runs_in_the_sandbox_with_its_own_directories_only(needs_bwrap):
    path = find_cadical()
    if path is None:
        pytest.skip("CaDiCaL not installed")
    sandbox = detect_sandbox("auto")
    ran = run_command([path, "--version"], cwd="/", sandbox=sandbox, mounts=SandboxMounts(ro=list(cadical_directories(path))))
    assert ran.ok and ran.stdout.strip() in MEASURED_CADICAL


def test_a_cut_formula_gets_no_answer(tmp_path):
    path = find_cadical()
    if path is None:
        pytest.skip("CaDiCaL not installed")
    formula = tmp_path / "formula.cnf"
    for length in range(len(UNSATISFIABLE_FORMULA) + 1):
        formula.write_text(UNSATISFIABLE_FORMULA[:length])
        ran = run_command([path, str(formula)], cwd=tmp_path)
        whole = length >= len(UNSATISFIABLE_FORMULA.rstrip())
        assert (ran.exit_code, "\ns UNSATISFIABLE" in ran.stdout, "\ns SATISFIABLE" in ran.stdout) == ((20, True, False) if whole else (1, False, False))


def test_the_installed_solver_checks_its_solutions_in_the_environment_of_the_gates(tmp_path):
    path = find_cadical()
    if path is None:
        pytest.skip("CaDiCaL not installed")
    formula = tmp_path / "formula.cnf"
    formula.write_text(SATISFIABLE_FORMULA)
    said = [run_command([path, "-v", str(formula)], cwd=tmp_path, env=minimal_env(extra)).stdout for extra in ({}, EACH_SOLUTION_IS_CHECKED)]
    assert [f"c satisfying assignment checked on {CLAUSES} clauses\n" in text for text in said] == [False, True]


def test_the_toolchain_and_the_environment_name_the_solver(places):
    lean, _ = places
    path = solver(lean, "2.1.2")
    tools = toolchain()
    assert (tools.cadical, tools.cadical_version) == (path, "2.1.2")
    row = {tool.name: tool for tool in environment_info(Sandbox(kind="none", note="test"), tools).tools}["cadical"]
    assert (row.path, row.version, row.available) == (path, "2.1.2", True)


def doctor_row(folder: Path, cbmc: str | None = None, sandbox: str = "none") -> doctor.Check:
    return doctor._cadical_check(cbmc, folder, detect_sandbox(sandbox))


def test_doctor_says_what_is_used_and_why_nothing_is(places, tmp_path):
    lean, path = places
    missing = doctor_row(tmp_path)
    assert (missing.name, missing.ok, missing.required, missing.detail) == (ROW, False, False, "not used: not found")
    assert CADICAL_ENV in missing.fix
    unmeasured = solver(lean, "3.0.0")
    assert doctor_row(tmp_path).detail == f"not used: {unmeasured} reports 3.0.0, not 2.1.2 or 1.7.3"
    used = solver(path, "1.7.3")
    assert (doctor_row(tmp_path).ok, doctor_row(tmp_path).detail) == (True, f"{used}: 1.7.3")


@pytest.mark.parametrize("sandbox", ["auto", "none"])
def test_doctor_lets_cbmc_ask_the_installed_solver(tmp_path, needs_cbmc, sandbox):
    path = find_cadical()
    if path is None:
        pytest.skip("CaDiCaL not installed")
    row = doctor_row(tmp_path, find_cbmc(), sandbox)
    assert (row.ok, row.detail, row.fix) == (True, f"{path}: {tool_version(path)}", "")


def test_doctor_sees_that_the_solver_does_not_start_in_the_sandbox(tmp_path, needs_cbmc, needs_bwrap, monkeypatch):
    path = find_cadical()
    if path is None:
        pytest.skip("CaDiCaL not installed")
    own = tmp_path / "own"
    own.mkdir()
    hidden = tmp_path / "hidden"
    hidden.symlink_to(path)
    monkeypatch.setenv(CADICAL_ENV, write_executable(own / "cadical", f'exec {hidden} "$@"'))
    assert doctor_row(tmp_path, find_cbmc()).ok
    row = doctor_row(tmp_path, find_cbmc(), "auto")
    assert not row.ok and row.detail.startswith(f"{own / 'cadical'}: {tool_version(path)}; gives CBMC no answer: ")
    assert "not found" in row.detail
