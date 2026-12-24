from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from leanc.foundation.errors import LeanCError
from leanc.foundation.models import VerificationResult
from leanc.foundation.status import SUCCESS_EXIT_CODE
from leanc.reports.json_report import is_finding, read_run_record
from scripts.corpus_calls import (
    CHILD_INTERPRETER_FLAGS,
    LEANC_TIMEOUT_S,
    REPO,
    STATUS_EXIT_CODES,
    UNPARSABLE_KEY,
    ApproveFailed,
    LeancRun,
    approve,
    communicate,
    leanc,
    leanc_env,
    stderr_tail,
)
from scripts.corpus_pins import GATE_SEPARATOR, Gate, Observation

SPEC_NAME = "spec.yaml"
WORK_NAME_CHARS = 16
PROBE_TIMEOUT_S = 120
LEANC_ORIGIN_PROBE = "import leanc; print(leanc.__file__)"


class UnparsableVerifyOutput(ValueError):
    pass


def _stage_gate(stage: object) -> Gate:
    if not isinstance(stage, dict):
        raise UnparsableVerifyOutput("stage is not an object")
    name, outcome = stage.get("stage"), stage.get("outcome")
    if not (isinstance(name, str) and isinstance(outcome, str)):
        raise UnparsableVerifyOutput("stage or outcome is not a string")
    return Gate(name, outcome)


def gates_of(payload: dict) -> tuple[Gate, ...]:
    verification = payload.get("verification")
    if verification is None:
        return ()
    if not isinstance(verification, dict):
        raise UnparsableVerifyOutput("verification is not an object")
    stages = verification.get("stages", [])
    if not isinstance(stages, list):
        raise UnparsableVerifyOutput("stages is not a list")
    return tuple(_stage_gate(s) for s in stages)


def observation_from(key: str, run: LeancRun) -> Observation:
    returncode, payload = run.returncode, run.payload
    if returncode not in STATUS_EXIT_CODES:
        crash = f"crash exit_code={returncode} {stderr_tail(run.stderr)}".rstrip()
        return Observation(key, error=crash, seconds=run.seconds)
    unparsable = Observation(key, error=f"unparsable verify output exit_code={returncode}", seconds=run.seconds)
    status = payload.get("status")
    if UNPARSABLE_KEY in payload or not isinstance(status, str):
        return unparsable
    try:
        gates = gates_of(payload)
    except UnparsableVerifyOutput:
        return unparsable
    if payload.get("exit_code") != returncode:
        return Observation(key, error=f"exit code {returncode} differs from reported {payload.get('exit_code')!r}")
    return Observation(key, returncode, status, gates, seconds=run.seconds)


def refusal_reasons(result: VerificationResult) -> tuple[str, ...]:
    refusing = [stage for stage in result.stages if Gate(stage.stage, stage.outcome.value).refuses]
    named = {(code.stage, code.code.value) for code in result.reason_codes}
    found = set() if refusing else named
    for stage in refusing:
        rules = {(stage.stage, item.rule_id) for item in stage.diagnostics if is_finding(item) and item.rule_id}
        found |= rules or {code for code in named if code[0] == stage.stage} or {(stage.stage, stage.outcome.value)}
    return tuple(sorted(f"{stage}{GATE_SEPARATOR}{name}" for stage, name in found))


def with_reasons(observation: Observation, payload: dict) -> Observation:
    if observation.error is not None or observation.exit_code == SUCCESS_EXIT_CODE:
        return observation
    try:
        verification = read_run_record(str(payload.get("run_dir"))).verification
    except LeanCError as exc:
        return replace(observation, error=str(exc))
    if verification is None:
        return replace(observation, error="the run record holds no verification")
    return replace(observation, reasons=refusal_reasons(verification))


def work_name(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:WORK_NAME_CHARS]


def _approve_and_verify(key: str, copy: Path, home: Path) -> Observation:
    env = leanc_env(home)
    try:
        approve(copy / SPEC_NAME, env, copy)
    except ApproveFailed as exc:
        return Observation(key, error=f"approve failed: {exc}")
    run = leanc(["verify", str(copy / SPEC_NAME)], env, copy)
    return with_reasons(observation_from(key, run), run.payload)


def run_project(key: str, project: Path, work: Path) -> Observation:
    base = work / work_name(key)
    copy = base / "project"
    shutil.copytree(project, copy, symlinks=True)
    try:
        if not (copy / SPEC_NAME).is_file():
            return Observation(key, error=f"no {SPEC_NAME}")
        return _approve_and_verify(key, copy, base / "home")
    except subprocess.TimeoutExpired:
        return Observation(key, error=f"timeout after {LEANC_TIMEOUT_S}s", seconds=LEANC_TIMEOUT_S)
    finally:
        shutil.rmtree(base)


def origin_problem(origin: str, repo: Path) -> str | None:
    if not origin:
        return "cannot import leanc in the corpus environment"
    if not Path(origin).resolve().is_relative_to(repo.resolve()):
        return f"leanc resolves to {origin}, not into {repo}"
    return None


def environment_problem(work: Path, repo: Path = REPO) -> str | None:
    argv = [sys.executable, *CHILD_INTERPRETER_FLAGS, "-c", LEANC_ORIGIN_PROBE]
    returncode, out, _ = communicate(argv, leanc_env(work / "probe-home", repo), work, PROBE_TIMEOUT_S)
    return origin_problem(out.strip() if returncode == 0 else "", repo)
