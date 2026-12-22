from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import scripts.corpus_calls
from interrupt_support import SENDERS, assert_everything_stopped, driver_with_sleepers
from scripts import run_experiments
from scripts.corpus_calls import REPO, STOP_SIGNALS, LeancRun

EXPECTED = "verify: UNKNOWN\nrun: VERIFIED_BOUNDED\ndetected_by: []\n"
VARIANT = "variants:\n  spec_wp.yaml: {verify: UNKNOWN}\n"
CBMC_SPEC = (REPO / "examples" / "div_by_zero" / "spec.yaml").read_text(encoding="utf-8")
WP_SPEC = (REPO / "examples" / "wp_safe_array_get" / "spec.yaml").read_text(encoding="utf-8")
STATUS_OF_COMMAND = {"verify": "UNKNOWN", "run": "VERIFIED_BOUNDED"}
CBMC_EXAMPLES, WP_EXAMPLES = ["alpha", "gamma"], ["beta", "delta"]
WP_ONLY_IN_A_VARIANT = "delta"
JOBS = 3
RENDEZVOUS_S = 30
OVERLAP_S = 0.05
DRIVER = """
import os, sys
from scripts import corpus_calls, run_experiments

def sleeping_leanc(args, env, cwd):
    corpus_calls.communicate([sys.executable, "-c", os.environ["SLEEPER"], os.environ["RECORD"]], env, cwd, 600)

run_experiments.leanc = corpus_calls.leanc = sleeping_leanc
raise SystemExit(run_experiments.main())
"""


@pytest.fixture
def examples(tmp_path) -> Path:
    root = tmp_path / "examples"
    for name in CBMC_EXAMPLES + WP_EXAMPLES:
        (root / name).mkdir(parents=True)
        (root / name / "expected.yaml").write_text(EXPECTED)
        (root / name / "spec.yaml").write_text(CBMC_SPEC if name in CBMC_EXAMPLES else WP_SPEC)
    (root / WP_ONLY_IN_A_VARIANT / "expected.yaml").write_text(EXPECTED + VARIANT)
    (root / WP_ONLY_IN_A_VARIANT / "spec.yaml").rename(root / WP_ONLY_IN_A_VARIANT / "spec_wp.yaml")
    (root / WP_ONLY_IN_A_VARIANT / "spec.yaml").write_text(CBMC_SPEC)
    return root


def _main(monkeypatch, examples: Path, leanc, jobs: int = JOBS) -> tuple[int, dict]:
    out = examples.parent / "out"
    monkeypatch.setattr(run_experiments, "leanc", leanc)
    monkeypatch.setattr(scripts.corpus_calls, "leanc", leanc)
    monkeypatch.setattr("sys.argv", ["run_experiments", "--examples", str(examples), "--out", str(out), "--jobs", str(jobs)])
    code = run_experiments.main()
    return code, json.loads((out / "results.json").read_text())


def _answer(args: list[str], **payload: str) -> LeancRun:
    return LeancRun(0, {"status": STATUS_OF_COMMAND.get(args[0])} | payload, "", 0.0)


def test_parts_run_at_the_same_time_with_their_own_home_and_rows_keep_the_example_order(monkeypatch, examples):
    parts = len(CBMC_EXAMPLES) * len(run_experiments.PARTS)
    meeting = threading.Barrier(parts, timeout=RENDEZVOUS_S)
    homes: list[tuple[str, str, str]] = []

    def leanc(args, env, cwd):
        homes.append((cwd.parent.name, cwd.name, env["LEANC_HOME"]))
        if args[0] == "spec" and cwd.name in CBMC_EXAMPLES:
            meeting.wait()
        return _answer(args)

    code, results = _main(monkeypatch, examples, leanc, jobs=parts)
    assert code == 0 and [row["example"] for row in results["results"]] == sorted(CBMC_EXAMPLES + WP_EXAMPLES)
    home_of = {(part, name): home for part, name, home in homes}
    assert len(home_of) == len(set(home_of.values())) == len(results["results"]) * len(run_experiments.PARTS)
    assert set(homes) == {(*key, home) for key, home in home_of.items()}


def test_wp_examples_run_after_the_others_and_never_beside_another_run(monkeypatch, examples):
    running: list[str] = []
    beside_wp: list[list[str]] = []
    order: list[str] = []

    def leanc(args, env, cwd):
        running.append(cwd.name)
        order.append(cwd.name)
        time.sleep(OVERLAP_S)
        if cwd.name in WP_EXAMPLES:
            beside_wp.append(list(running))
        running.remove(cwd.name)
        return _answer(args)

    assert _main(monkeypatch, examples, leanc)[0] == 0
    assert beside_wp and all(len(names) == 1 for names in beside_wp)
    assert set(order[: -len(beside_wp)]) == set(CBMC_EXAMPLES) and set(order[-len(beside_wp):]) == set(WP_EXAMPLES)


@pytest.mark.parametrize("failing", ["spec", "verify", "run"])
def test_a_part_that_fails_makes_only_its_example_a_mismatch(monkeypatch, examples, failing):
    def leanc(args, env, cwd):
        if cwd.name == "beta" and args[0] == failing:
            raise subprocess.TimeoutExpired(args, 1)
        return _answer(args)

    code, results = _main(monkeypatch, examples, leanc)
    assert code == 1 and [row["match"] for row in results["results"]] == [True, False, True, True]
    assert "TimeoutExpired" in results["results"][1]["error"]


@pytest.mark.parametrize("spec", [None, "gates:\n"])
def test_an_example_whose_gates_cannot_be_read_is_one_mismatch(monkeypatch, examples, spec):
    path = examples / "beta" / "spec.yaml"
    path.unlink()
    if spec is not None:
        path.write_text(spec)

    def leanc(args, env, cwd):
        return LeancRun(1, {}, "unreadable spec", 0.0) if cwd.name == "beta" else _answer(args)

    code, results = _main(monkeypatch, examples, leanc)
    assert code == 1 and [row["match"] for row in results["results"]] == [True, False, True, True]
    assert "unreadable spec" in results["results"][1]["error"]


@pytest.mark.parametrize("command", ["verify", "run"])
def test_a_status_that_differs_is_a_mismatch(monkeypatch, examples, command):
    def leanc(args, env, cwd):
        return _answer(args, **({"status": "PROVED"} if cwd.name == "gamma" and args[0] == command else {}))

    code, results = _main(monkeypatch, examples, leanc)
    assert code == 1 and [row["match"] for row in results["results"]] == [True, True, True, False]


@pytest.mark.parametrize("send", SENDERS)
@pytest.mark.parametrize("signum", STOP_SIGNALS)
def test_an_interrupt_stops_every_child_and_writes_no_result(tmp_path, examples, send, signum):
    out = tmp_path / "out"
    argv = [sys.executable, "-c", DRIVER, "--examples", str(examples), "--out", str(out), "--jobs", "2"]
    with driver_with_sleepers(argv, tmp_path, sleepers=2) as (driver, _):
        send(driver, signum)
        _, err = assert_everything_stopped(driver, tmp_path, 128 + signum)
    assert "no result written" in err and list(out.iterdir()) == []


def test_zero_jobs_are_refused(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["run_experiments", "--jobs", "0"])
    with pytest.raises(SystemExit) as refused:
        run_experiments.main()
    assert refused.value.code == 2 and "--jobs" in capsys.readouterr().err
