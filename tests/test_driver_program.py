from __future__ import annotations

from pathlib import Path

import pytest
from integrity_support import compiled_integrity
from sanitizer_support import DRIVER, GOOD_SRC, make_project, make_spec

from leanc.backends.sanitizer import driver_program, run_sanitizer_tests, sanitizer_plan
from leanc.backends.sanitizer.driver_program import DriverProgram
from leanc.backends.sanitizer.link_evidence import DriverBindings
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

BUDGET_S = 100.0
NOTHING_REPLACED = DriverBindings(None, {})
PROJECT_FUNCTION = "int noted(int n);\n"
WARNING_DRIVER = DRIVER.replace("return r ==", "char *kept = &r;\n    return kept && r ==")


def _context(tmp_path: Path, driver: str) -> BackendContext:
    root = make_project(tmp_path / "project", GOOD_SRC, driver)
    (root / "include" / "f.h").write_text(f"#ifndef F_H\n#define F_H\nint f(int n);\n{PROJECT_FUNCTION}#endif\n")
    (root / "harness").mkdir()
    (root / "harness" / "f_harness.c").write_text('#include "f.h"\nint main(void) { return f(1); }\n')
    spec = make_spec([{"name": "case", "args": ["10"]}])
    return make_context(spec, root, tmp_path / "run", VerifyOptions(allow_unsandboxed=True))


def _program(ctx: BackendContext) -> DriverProgram:
    return DriverProgram(ctx, sanitizer_plan(["address"]), "tests/driver.c", ctx.build_dir / "bin", "test", [], BUDGET_S, {})


def test_every_step_of_a_build_shares_one_time_budget(needs_clang, tmp_path, monkeypatch):
    program = _program(_context(tmp_path, DRIVER))
    granted: list[float] = []
    run = BackendContext.run
    monkeypatch.setattr(BackendContext, "run", lambda *a, limits, **k: (granted.append(limits.timeout_s), run(*a, limits=limits, **k))[1])
    assert program.build().ok and program.trust_problem([]) is None
    assert granted[0] == BUDGET_S and granted == sorted(granted, reverse=True)
    assert len(set(granted)) == len(granted) == len(program.invocations) == 4
    assert program.spent_s == pytest.approx(sum(run.duration_s for run in program.invocations), abs=0.01)


def test_a_check_after_the_budget_is_spent_is_a_timeout(needs_clang, tmp_path):
    program = _program(_context(tmp_path, DRIVER))
    assert program.build().ok
    program.spent_s = program.budget_s
    problem = program.trust_problem([])
    assert problem is not None and problem[0] is Outcome.TIMEOUT and "one budget for every step" in problem[1]


def test_every_program_of_a_run_links_the_object_integrity_read(needs_clang, needs_bwrap, tmp_path):
    ctx = _context(tmp_path, WARNING_DRIVER)
    integrity = compiled_integrity(ctx)
    assert integrity.outcome is Outcome.PASS, integrity.summary
    (driver,) = ctx.driver_objects.values()
    read = driver.path.read_bytes()
    result = run_sanitizer_tests(ctx)
    assert result.outcome is Outcome.PASS and driver.path.read_bytes() == read, result.summary
    assert [run.tool for run in result.invocations] == ["clang", "sanitizer-test", "clang", "clang", "sanitizer-test"]
    assert "src/f.c" in result.invocations[0].argv and result.details["build"]["warnings"] == 1
    assert result.details["driver_bindings"]["definitions"] > 0
    vectors = _program(ctx)
    assert vectors.driver is driver and vectors.build().ok and vectors.trust_problem([]) is None
    assert [str(driver.path) in run.argv for run in vectors.invocations] == [True, True]
    assert vectors.invocations[0].argv == vectors.argv and driver.path.read_bytes() == read


def test_an_archive_of_the_project_or_of_the_run_counts_as_no_system_library(needs_clang, tmp_path, monkeypatch):
    ctx = _context(tmp_path, DRIVER)
    own_places: list[str] = []
    monkeypatch.setattr(driver_program, "driver_bindings", lambda link_map, symbols, roots: (own_places.extend(roots), NOTHING_REPLACED)[1])
    program = _program(ctx)
    assert program.build().ok and program.binding_problem is None
    assert own_places == [str(ctx.project_root.resolve()), str(ctx.run_dir.resolve())]
