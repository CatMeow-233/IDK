from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from leanc.foundation.sandbox import detect_sandbox
from leanc.pipeline.doctor import run_doctor
from leanc.toolchain.dwarfdump import (
    DWARFDUMP_ENV,
    DWARFDUMP_NAME,
    DWARFDUMP_NOT_FOUND,
    dwarfdump_problem,
    find_llvm_dwarfdump,
    llvm_major,
)
from leanc.toolchain.environment import environment_info, toolchain
from leanc.toolchain.tools import clang_major, find_clang, tool_version

CLANG_18 = "Ubuntu clang version 18.1.3 (1ubuntu1)"
LLVM_18 = "Ubuntu LLVM version 18.1.3"
LLVM_17 = "LLVM version 17.0.6"
CLANG_99 = "clang version 99.0.0"
LLVM_99 = "LLVM version 99.0.0"
DOCTOR_CHECK = f"{DWARFDUMP_NAME} (cbmc gate)"
VERSION_SCRIPT = "#!/bin/sh\necho '{version}'\n"


def _fake_dwarfdump(tmp_path: Path, version: str) -> str:
    path = tmp_path / "fake-dwarfdump"
    path.write_text(VERSION_SCRIPT.format(version=version))
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


@pytest.mark.parametrize(
    "line, major",
    [(LLVM_18, 18), (LLVM_17, 17), ("  LLVM version 9.0.1", 9), ("LLVM version next", None), ("", None), (None, None)],
)
def test_the_llvm_release_is_read_from_the_version_line(line, major):
    assert llvm_major(line) == major


def test_a_dwarfdump_of_the_compilers_release_is_usable():
    assert dwarfdump_problem("/usr/bin/llvm-dwarfdump", LLVM_18, CLANG_18) is None


@pytest.mark.parametrize(
    "dwarfdump_version, clang_version", [(LLVM_17, CLANG_18), (None, CLANG_18), (LLVM_18, None), (LLVM_18, "gcc 13.2")]
)
def test_a_dwarfdump_that_is_not_of_the_compilers_release_is_a_problem(dwarfdump_version, clang_version):
    problem = dwarfdump_problem("/usr/bin/llvm-dwarfdump", dwarfdump_version, clang_version)
    assert problem is not None and "is not the LLVM release of the compiler" in problem and DWARFDUMP_ENV in problem


def test_a_missing_dwarfdump_is_a_problem():
    assert dwarfdump_problem(None, None, CLANG_18) == DWARFDUMP_NOT_FOUND


def test_the_environment_variable_names_the_binary(tmp_path, monkeypatch):
    fake = _fake_dwarfdump(tmp_path, LLVM_17)
    monkeypatch.setenv(DWARFDUMP_ENV, fake)
    assert find_llvm_dwarfdump("/usr/bin/clang", CLANG_18) == fake


def test_an_environment_variable_that_names_no_program_finds_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv(DWARFDUMP_ENV, str(tmp_path / "absent"))
    assert find_llvm_dwarfdump("/usr/bin/clang", CLANG_18) is None


def test_the_binary_next_to_the_compiler_is_preferred(tmp_path, monkeypatch):
    monkeypatch.delenv(DWARFDUMP_ENV, raising=False)
    clang = tmp_path / "clang"
    clang.write_text(VERSION_SCRIPT.format(version="clang version 99.0.0"))
    clang.chmod(clang.stat().st_mode | stat.S_IXUSR)
    beside = tmp_path / DWARFDUMP_NAME
    beside.write_text(VERSION_SCRIPT.format(version="LLVM version 99.0.0"))
    beside.chmod(beside.stat().st_mode | stat.S_IXUSR)
    assert find_llvm_dwarfdump(str(clang), "clang version 99.0.0") == str(beside)


def test_the_found_dwarfdump_is_of_the_installed_compilers_release(needs_dwarfdump, monkeypatch):
    monkeypatch.delenv(DWARFDUMP_ENV, raising=False)
    clang = find_clang()
    version = tool_version(clang)
    found = find_llvm_dwarfdump(clang, version)
    assert found is not None and os.path.isabs(found)
    assert llvm_major(tool_version(found)) == clang_major(version)


def test_the_toolchain_and_the_environment_report_name_the_dwarfdump(needs_dwarfdump):
    tools = toolchain()
    assert tools.dwarfdump is not None and llvm_major(tools.dwarfdump_version) == clang_major(tools.clang_version)
    listed = {tool.name: tool for tool in environment_info(detect_sandbox("auto"), tools).tools}
    assert listed[DWARFDUMP_NAME].path == tools.dwarfdump and listed[DWARFDUMP_NAME].available


def test_doctor_requires_the_dwarfdump(needs_toolchain, needs_dwarfdump):
    checks = {check.name: check for check in run_doctor()}
    assert checks[DOCTOR_CHECK].ok and checks[DOCTOR_CHECK].required


def test_doctor_reports_a_dwarfdump_of_another_release(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setenv(DWARFDUMP_ENV, _fake_dwarfdump(tmp_path, LLVM_17))
    checks = {check.name: check for check in run_doctor()}
    assert not checks[DOCTOR_CHECK].ok and checks[DOCTOR_CHECK].required
    assert "is not the LLVM release of the compiler" in checks[DOCTOR_CHECK].detail and DWARFDUMP_ENV in checks[DOCTOR_CHECK].fix


def _script(path: Path, version: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(VERSION_SCRIPT.format(version=version))
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def test_a_versioned_name_on_the_path_is_found(tmp_path, monkeypatch):
    monkeypatch.delenv(DWARFDUMP_ENV, raising=False)
    clang = _script(tmp_path / "compiler" / "clang", CLANG_99)
    versioned = _script(tmp_path / "path" / f"{DWARFDUMP_NAME}-99", LLVM_99)
    monkeypatch.setenv("PATH", f"{tmp_path / 'path'}{os.pathsep}{os.environ['PATH']}")
    assert find_llvm_dwarfdump(clang, CLANG_99) == versioned


def test_the_compilers_release_wins_over_an_earlier_candidate(tmp_path, monkeypatch):
    monkeypatch.delenv(DWARFDUMP_ENV, raising=False)
    clang = _script(tmp_path / "compiler" / "clang", CLANG_99)
    _script(tmp_path / "compiler" / DWARFDUMP_NAME, LLVM_17)
    versioned = _script(tmp_path / "path" / f"{DWARFDUMP_NAME}-99", LLVM_99)
    monkeypatch.setenv("PATH", f"{tmp_path / 'path'}{os.pathsep}{os.environ['PATH']}")
    assert find_llvm_dwarfdump(clang, CLANG_99) == versioned


def test_without_the_compilers_release_the_first_found_is_returned_and_reported(tmp_path, monkeypatch):
    monkeypatch.delenv(DWARFDUMP_ENV, raising=False)
    clang = _script(tmp_path / "compiler" / "clang", CLANG_99)
    plain = _script(tmp_path / "path" / DWARFDUMP_NAME, LLVM_17)
    monkeypatch.setenv("PATH", f"{tmp_path / 'path'}{os.pathsep}{os.environ['PATH']}")
    found = find_llvm_dwarfdump(clang, CLANG_99)
    assert found == plain
    problem = dwarfdump_problem(found, tool_version(found), CLANG_99)
    assert problem is not None and "is not the LLVM release of the compiler" in problem
