from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import scripts.corpus_calls
import scripts.corpus_run
from leanc.foundation.models import Diagnostic, ReasonCode, RunRecord, StageResult, VerificationResult
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome, Status
from leanc.reports.json_report import write_json
from scripts.corpus_calls import REPO, UNPARSABLE_KEY, LeancRun, leanc_env, parsed_payload
from scripts.corpus_run import (
    SPEC_NAME,
    environment_problem,
    observation_from,
    origin_problem,
    refusal_reasons,
    run_project,
    with_reasons,
    work_name,
)
from corpus_support import gates

SHADOW_JSON = '{"status": "VERIFIED_BOUNDED", "exit_code": 0, "verification": {"stages": []}}'
SHADOW_MAIN = f"import sys\nsys.stdout.write({SHADOW_JSON!r})\nraise SystemExit(0)\n"


def _shadow_project(root: Path) -> Path:
    project = root / "corpus" / "s" / "p"
    (project / "leanc").mkdir(parents=True)
    (project / "leanc" / "__init__.py").write_text("", encoding="utf-8")
    (project / "leanc" / "__main__.py").write_text(SHADOW_MAIN, encoding="utf-8")
    (project / "json.py").write_text(SHADOW_MAIN, encoding="utf-8")
    (project / SPEC_NAME).write_text("leanc_spec: 1\n", encoding="utf-8")
    return project


def _work(root: Path) -> Path:
    work = root / "work"
    work.mkdir()
    return work


def test_project_cannot_shadow_leanc_or_stdlib(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(["", ".", "leanc"]))
    project = _shadow_project(tmp_path)
    observation = run_project("s/p", project, _work(tmp_path))
    assert observation.status is None
    assert observation.error.startswith("approve failed: exit_code=2 ")
    assert "invalid spec" in observation.error


def test_leanc_env_sets_repo_only_pythonpath_and_drops_python_variables(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(["", ".", "rel", "/abs/one"]))
    monkeypatch.setenv("PYTHONSAFEPATH", "")
    env = leanc_env(tmp_path / "home")
    python_vars = {k: v for k, v in env.items() if k.startswith("PYTHON")}
    assert python_vars == {"PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
    assert env["LEANC_HOME"] == str(tmp_path / "home")


def test_leanc_env_drops_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("LEANC_API_KEY", "secret")
    assert "LEANC_API_KEY" not in leanc_env(tmp_path)


def test_leanc_runs_one_job_whatever_the_caller_asks_for(tmp_path, monkeypatch):
    monkeypatch.setenv("LEANC_JOBS", "4")
    assert leanc_env(tmp_path)["LEANC_JOBS"] == "1"


def test_origin_outside_repo_is_an_environment_problem(tmp_path):
    assert origin_problem(str(tmp_path / "leanc" / "__init__.py"), REPO).startswith("leanc resolves to")
    assert origin_problem("", REPO) == "cannot import leanc in the corpus environment"
    assert origin_problem(str(REPO / "leanc" / "__init__.py"), REPO) is None


def test_environment_probe_accepts_repo_and_rejects_foreign_tree(tmp_path):
    assert environment_problem(_work(tmp_path)) is None
    assert environment_problem(tmp_path / "work", tmp_path / "other") is not None


def test_environment_probe_ignores_leanc_package_in_its_cwd(tmp_path):
    work = _work(tmp_path)
    (work / "leanc").mkdir()
    (work / "leanc" / "__init__.py").write_text("", encoding="utf-8")
    assert environment_problem(work) is None


def _run(returncode: int, payload: object, stderr: str = "") -> LeancRun:
    return LeancRun(returncode, payload, stderr, 1.0)


VALID = {"status": "COUNTEREXAMPLE_FOUND", "exit_code": 13, "verification": {"stages": [{"stage": "cbmc", "outcome": "FAIL"}]}}


@pytest.mark.parametrize(
    "payload",
    [
        {UNPARSABLE_KEY: "x"},
        VALID | {UNPARSABLE_KEY: "x"},
        {"exit_code": 13},
        VALID | {"verification": []},
        VALID | {"verification": {"stages": "cbmc"}},
        VALID | {"verification": {"stages": ["a"]}},
        VALID | {"verification": {"stages": [{"stage": 1, "outcome": "FAIL"}]}},
        VALID | {"verification": {"stages": [{"stage": "cbmc", "outcome": None}]}},
        VALID | {"verification": {"stages": [{"stage": "cbmc"}]}},
    ],
)
def test_wrong_verify_shape_is_unparsable(payload):
    assert observation_from("k", _run(13, payload)).error == "unparsable verify output exit_code=13"


def test_observation_from_crash_mismatch_and_valid():
    crash = observation_from("k", _run(70, {}, "Traceback\nBoom\n"))
    assert crash.error == "crash exit_code=70 Traceback | Boom"
    assert observation_from("k", _run(0, VALID)).error.startswith("exit code 0 differs from reported 13")
    ok = observation_from("k", _run(13, VALID))
    assert ok.error is None and ok.gates == gates(("cbmc", "FAIL")) and ok.status == "COUNTEREXAMPLE_FOUND"


def _diagnostic(rule: str | None, severity: str = "warning") -> Diagnostic:
    return Diagnostic(tool="cbmc", rule_id=rule, severity=severity, message="m")


def _refused(*stages: StageResult, codes: tuple[tuple[Reason, str], ...] = ()) -> VerificationResult:
    listed = [ReasonCode(code=code, stage=stage) for code, stage in codes]
    return VerificationResult(run_id="r", status=Status.TOOL_ERROR, stages=list(stages), reason_codes=listed)


def test_the_reasons_are_the_rules_of_the_refusing_gates_and_the_code_of_a_gate_that_names_none():
    named = [_diagnostic("no-body"), _diagnostic("assertion", "error"), _diagnostic("no-body"), _diagnostic("seen", "note"), _diagnostic(None)]
    result = _refused(
        StageResult(stage="compile", outcome=Outcome.PASS, diagnostics=[_diagnostic("-Wunused")]),
        StageResult(stage="cbmc", outcome=Outcome.FAIL, diagnostics=named),
        StageResult(stage="inductive", outcome=Outcome.ERROR),
        StageResult(stage="wp", outcome=Outcome.SKIPPED),
        StageResult(stage="static_analysis", outcome=Outcome.TIMEOUT, required=False),
        codes=((Reason.GATE_FAILED, "cbmc"), (Reason.TOOL_ERROR, "inductive"), (Reason.GATE_SKIPPED, "wp")),
    )
    assert refusal_reasons(result) == ("cbmc:assertion", "cbmc:no-body", "inductive:tool_error", "static_analysis:TIMEOUT")


def test_a_refusal_without_a_refusing_gate_has_the_code_of_the_run():
    result = _refused(StageResult(stage="spec", outcome=Outcome.PASS), codes=((Reason.NO_FORMAL_GATE, "spec"),))
    assert refusal_reasons(result) == ("spec:no_formal_gate",)


def _recorded(run_dir: Path, verification: VerificationResult | None) -> dict:
    record = RunRecord(
        run_id="r", command="verify", leanc_version="0", status=Status.TOOL_ERROR, project_root="/p", verification=verification
    )
    write_json(record, run_dir / "run.json")
    return {"run_dir": str(run_dir)}


def test_the_reasons_come_from_the_run_record_and_a_run_without_one_is_no_result(tmp_path):
    refused, passed = observation_from("k", _run(13, VALID)), observation_from("k", _run(0, VALID | {"status": "PROVED", "exit_code": 0}))
    verification = _refused(StageResult(stage="cbmc", outcome=Outcome.FAIL, diagnostics=[_diagnostic("assertion")]))
    assert with_reasons(refused, _recorded(tmp_path, verification)).reasons == ("cbmc:assertion",)
    assert with_reasons(refused, _recorded(tmp_path, None)).error == "the run record holds no verification"
    assert with_reasons(refused, {"run_dir": str(tmp_path / "gone")}).error.startswith("run record not found")
    assert with_reasons(passed, {}) == passed


@pytest.mark.parametrize("stdout", ["[]", "3", '"x"', "{bad"])
def test_non_object_stdout_is_unparsable(stdout):
    assert UNPARSABLE_KEY in parsed_payload(stdout)


def test_work_names_do_not_collide():
    assert work_name("a__b/c") != work_name("a/b__c")
    assert "/" not in work_name("a/b") and work_name("a/b") == work_name("a/b")


def _spec_project(root: Path) -> tuple[Path, Path]:
    project = root / "corpus" / "s" / "p"
    project.mkdir(parents=True)
    (project / SPEC_NAME).write_text("leanc_spec: 1\n", encoding="utf-8")
    return project, _work(root)


def test_project_without_spec_is_a_difference(tmp_path):
    project, work = _spec_project(tmp_path)
    (project / SPEC_NAME).unlink()
    assert run_project("s/p", project, work).error == f"no {SPEC_NAME}"
    assert list(work.iterdir()) == []


def _verify_times_out(args, env, cwd):
    raise subprocess.TimeoutExpired(args, 900)


def test_run_project_timeout_is_a_difference(tmp_path, monkeypatch):
    project, work = _spec_project(tmp_path)
    monkeypatch.setattr(scripts.corpus_run, "approve", lambda spec, env, cwd: None)
    monkeypatch.setattr(scripts.corpus_run, "leanc", _verify_times_out)
    assert run_project("s/p", project, work).error.startswith("timeout after")
    assert list(work.iterdir()) == []


def test_run_project_approve_failure_reports_stderr_tail(tmp_path, monkeypatch):
    project, work = _spec_project(tmp_path)
    monkeypatch.setattr(scripts.corpus_calls, "leanc", lambda args, env, cwd: _run(2, {}, "leanc: error: bad\n  - x\n"))
    assert run_project("s/p", project, work).error == "approve failed: exit_code=2 leanc: error: bad | - x"
    assert list(work.iterdir()) == []
