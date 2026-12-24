from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from leanc.foundation.status import SUCCESS_STATUSES
from scripts.corpus import main
from scripts.corpus_history import PINS_RELATIVE, PROJECTS_RELATIVE
from scripts.corpus_pins import Gate, Observation, Pin, PinClass, dump_pins, parse_pins
from scripts.corpus_tree import tree_digest

GATES = (("spec", "PASS"), ("compile", "PASS"), ("integrity", "PASS"), ("cbmc", "PASS"))
FAILED_GATES = (("spec", "PASS"), ("compile", "PASS"), ("integrity", "PASS"), ("cbmc", "FAIL"))
REASON = "cbmc:assertion"
OTHER_REASON = "cbmc:array_bounds"
SUCCESSES = frozenset(status.value for status in SUCCESS_STATUSES)
SPEC_TEXT = "leanc_spec: 1\n"
DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
DEAD_WAIT_S = 5.0
POLL_S = 0.05
ZOMBIE_STATE = "Z"


def gates(*pairs: tuple[str, str]) -> tuple[Gate, ...]:
    return tuple(Gate(stage, outcome) for stage, outcome in (pairs or GATES))


def reasons_for(status: str) -> tuple[str, ...]:
    return () if status in SUCCESSES else (REASON,)


def pin(status: str = "VERIFIED_BOUNDED", exit_code: int = 0, pin_class: PinClass = PinClass.PINNED,
        gate_pairs: tuple[tuple[str, str], ...] = GATES, digest: str | None = DIGEST_A) -> Pin:
    return Pin(pin_class, exit_code, status, gates(*gate_pairs), digest, reasons_for(status))


def pin_entry(status: str = "VERIFIED_BOUNDED", exit_code: int = 0, pin_class: str = "pinned",
              gate_pairs: tuple[tuple[str, str], ...] = GATES, digest: str | None = DIGEST_A) -> dict:
    entry = {"class": pin_class, "exit_code": exit_code, "status": status, "gates": [list(g) for g in gate_pairs]}
    if reasons_for(status):
        entry |= {"reasons": list(reasons_for(status))}
    return entry if digest is None else entry | {"digest": digest}


def projects_root(repo: Path) -> Path:
    return repo / PROJECTS_RELATIVE


def pins_file(repo: Path) -> Path:
    return repo / PINS_RELATIVE


def make_projects(repo: Path, keys: list[str]) -> Path:
    for key in keys:
        project = projects_root(repo) / key
        project.mkdir(parents=True)
        (project / "spec.yaml").write_text(SPEC_TEXT, encoding="utf-8")
    return projects_root(repo)


def project_digest(repo: Path, key: str) -> str:
    return tree_digest(projects_root(repo) / key)


def write_raw_pins(repo: Path, text: str) -> Path:
    path = pins_file(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_pins(repo: Path, entries: dict[str, dict]) -> Path:
    return write_raw_pins(repo, dump_pins(parse_pins(json.dumps(entries))))


def pins_for(repo: Path, keys: list[str], **overrides) -> dict[str, dict]:
    return {key: pin_entry(**({"digest": project_digest(repo, key)} | overrides)) for key in keys}


class FakePipeline:
    def __init__(self, results: dict[str, Observation] | None = None, default: Pin | None = None):
        self.results = results or {}
        self.default = default or pin()
        self.calls: list[str] = []
        self.stderr = ""

    def __call__(self, key: str, project: Path, work: Path) -> Observation:
        self.calls.append(key)
        if key in self.results:
            return self.results[key]
        return Observation(key, self.default.exit_code, self.default.status, self.default.gates, self.default.reasons)


def no_environment_problem(work: Path) -> None:
    return None


def run_main(repo: Path, argv: list[str], pipeline: FakePipeline, capsys) -> tuple[int, list[str]]:
    code = main(argv, runner=pipeline, check_environment=no_environment_problem, repo=repo)
    captured = capsys.readouterr()
    pipeline.stderr = captured.err
    return code, captured.out.splitlines()


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def init_repo(repo: Path) -> str:
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "corpus@example.invalid")
    git(repo, "config", "user.name", "corpus")
    (repo / "seed").write_text("seed\n", encoding="utf-8")
    git(repo, "add", "seed")
    git(repo, "commit", "-q", "-m", "seed")
    return git(repo, "rev-parse", "HEAD")


def commit_all(repo: Path, message: str = "change") -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def is_gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    try:
        text = Path(f"/proc/{pid}/status").read_text()
    except FileNotFoundError:
        return True
    states = [line.split()[1] for line in text.splitlines() if line.startswith("State:")]
    return states == [ZOMBIE_STATE]


def wait_gone(pid: int) -> bool:
    deadline = time.monotonic() + DEAD_WAIT_S
    while not is_gone(pid) and time.monotonic() < deadline:
        time.sleep(POLL_S)
    return is_gone(pid)
