from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from interrupt_support import SENDERS, assert_everything_stopped, driver_with_sleepers, sleeping_suite
from leanc.specs.loader import load_spec
from scripts import sharded_suite
from scripts.corpus_calls import REPO, STOP_SIGNALS
from scripts.gate.junit import judge_junit, read_junit
from scripts.sharded_suite import ALONE, SHARDS_PER_JOB, ShardResult, case_id, collected_tests, main, shards_of

TWO_JOBS = 2
PYPROJECT = "[tool.pytest.ini_options]\ntestpaths = ['tests']\nmarkers = ['alone: x']\n"
PASSING = "import pytest\n\n@pytest.mark.parametrize('v', ['a b', 'x::y', '\\u00e9[', '<&\"', ''])\ndef test_p(v):\n    pass\n"
METHOD = "class TestC:\n    def test_m(self):\n        pass\n"
ONLY_ALONE = "import pytest\n\n@pytest.mark.alone\ndef test_o():\n    pass\n"
WARNING = "import warnings\n\nwarnings.warn('std::move is x')\n"
ALONE_HEAD_START_S = 1.0
OVERLAP_S = 0.05
MEETING_TIMEOUT_S = 30
SECOND_COLLECTION_IS_SMALLER = (
    "from pathlib import Path\nimport pytest\n"
    "MARK = Path(__file__).with_name('collected-once')\nSECOND = MARK.exists()\nMARK.touch()\n"
    "@pytest.mark.parametrize('v', range(2 if SECOND else 3))\ndef test_v(v):\n    pass\n"
)
SECOND_COLLECTION_IS_LARGER = SECOND_COLLECTION_IS_SMALLER.replace("2 if SECOND else 3", "4 if SECOND else 3")
SELECTED_BY_BOTH_LANES = (
    "import sys\nimport pytest\ndef test_v():\n    pass\n"
    "if 'not alone' not in sys.argv:\n    test_v = pytest.mark.alone(test_v)\n"
)
DEFECTS = {
    "failure": ("def test_f():\n    assert False\n", "1 failed"),
    "error": ("import pytest\n@pytest.fixture\ndef f():\n    yield\n    assert False\ndef test_f(f):\n    pass\n", "1 errors"),
    "failure-with-exit-0": ("import atexit, os\natexit.register(os._exit, 0)\ndef test_f():\n    assert False\n", "exit 0, 1 failed"),
    "failure-in-the-alone-shard": ("import pytest\n@pytest.mark.alone\ndef test_f():\n    assert False\n", "shard alone: exit 1"),
    "exit-0-without-report": ("import os\ndef test_f():\n    os._exit(0)\n", "wrote no junit report"),
    "killed": ("import os\ndef test_f():\n    os.kill(os.getpid(), 9)\n", "exit -9, pytest wrote no junit report"),
    "stopped-with-exit-0": (
        "import pytest\ndef test_f():\n    pytest.exit('stop', returncode=0)\ndef test_g():\n    pass\n", "collected but not run"),
    "stopped-as-if-nothing-was-selected": (
        "import pytest\ndef test_f():\n    pytest.exit('stop', returncode=5)\n", "1 collected but not run: tests.test_z::test_f"),
    "collection-error": ("import missing_module\n", "--collect-only exit 2"),
    "module-skip": ("import pytest\npytest.importorskip('missing_module')\ndef test_f():\n    pass\n", "run but not collected"),
    "lost": (SECOND_COLLECTION_IS_SMALLER, "1 collected but not run: tests.test_z::test_v[2]"),
    "added": (SECOND_COLLECTION_IS_LARGER, "run but not collected, or run twice: tests.test_z::test_v[3]"),
    "run-twice": (SELECTED_BY_BOTH_LANES, "1 run but not collected, or run twice"),
    "exit-3-after-a-clean-report": ("import atexit, os\ndef test_f():\n    atexit.register(os._exit, 3)\n", "shard 2-of-2: exit 3"),
    "exit-5-after-a-clean-report": ("import atexit, os\ndef test_f():\n    atexit.register(os._exit, 5)\n", "shard 2-of-2: exit 5"),
    "bytes-that-are-no-text": (
        "import atexit, os\ndef test_f():\n    atexit.register(os.write, 2, b'\\xff')\n    assert False\n", "1 failed"),
}


def _suite(tmp_path: Path, capfd, files: dict[str, str], *paths: str) -> tuple[int, str, Path]:
    tests = tmp_path / "project" / "tests"
    tests.mkdir(parents=True)
    (tests.parent / "pyproject.toml").write_text(PYPROJECT)
    for name, text in files.items():
        (tests / name).write_text(text, encoding="utf-8")
    junit = tmp_path / "junit.xml"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sharded_suite, "REPO", tests.parent)
        code = main([f"--jobs={TWO_JOBS}", f"--junitxml={junit}", *paths])
    return code, capfd.readouterr().out, junit


def test_a_clean_suite_passes_and_its_merged_report_holds_every_test(tmp_path, capfd):
    files = {"test_a.py": PASSING, "test_b.py": WARNING + METHOD, "test_c.py": PASSING, "test_d.py": ONLY_ALONE}
    code, out, junit = _suite(tmp_path, capfd, files)
    assert code == 0 and f"SUITE PASS collected 12, ran 12, skipped 0 in {tmp_path}" in out
    assert "s) 1 tests" in out[out.index("PASS shard alone"):]
    assert "UserWarning: std::move is x" in out
    verdict = judge_junit(read_junit(junit))
    assert verdict.ok and verdict.detail.startswith("12 tests")


def test_every_given_file_runs_and_no_other(tmp_path, capfd):
    files = {"test_a.py": PASSING, "test_b.py": METHOD, "test_c.py": ONLY_ALONE, "test_d.py": DEFECTS["failure"][0]}
    code, out, _ = _suite(tmp_path, capfd, files, "tests/test_a.py", "tests/test_b.py", "tests/test_c.py")
    assert code == 0 and "SUITE PASS collected 7, ran 7, skipped 0" in out


@pytest.mark.parametrize("body, problem", DEFECTS.values(), ids=DEFECTS)
def test_a_defective_shard_fails_the_suite(tmp_path, capfd, body, problem):
    code, out, _ = _suite(tmp_path, capfd, {"test_a.py": PASSING, "test_z.py": body})
    assert code == 1 and problem in out[out.index("SUITE FAIL"):]


def test_a_skipped_test_reaches_the_gate_verdict(tmp_path, capfd):
    skipping = "import pytest\ndef test_s():\n    pytest.skip('no tool')\n"
    code, out, junit = _suite(tmp_path, capfd, {"test_a.py": PASSING, "test_s.py": skipping})
    verdict = judge_junit(read_junit(junit))
    assert code == 0 and "skipped 1" in out and not verdict.ok and "1 skipped" in verdict.detail


def test_an_empty_suite_fails(tmp_path, capfd):
    code, out, _ = _suite(tmp_path, capfd, {})
    assert code == 1 and "SUITE FAIL pytest --collect-only exit 5" in out


def test_the_alone_shard_starts_only_after_every_other_shard_has_ended(tmp_path, capfd, monkeypatch):
    events: list[str] = []
    alone_started = threading.Event()

    def record(root, work, shard):
        events.append(f"start {shard.name}")
        if shard.name == ALONE:
            alone_started.set()
        alone_started.wait(ALONE_HEAD_START_S)
        events.append(f"end {shard.name}")
        return ShardResult([], None)

    monkeypatch.setattr(sharded_suite, "_run_shard", record)
    _suite(tmp_path, capfd, {"test_a.py": PASSING})
    assert events == ["start 1-of-1", "end 1-of-1", "start alone", "end alone"]


def test_as_many_shards_as_jobs_run_at_the_same_time_and_no_more(tmp_path, capfd, monkeypatch):
    running: list[str] = []
    counted: list[int] = []
    meeting = threading.Barrier(TWO_JOBS, timeout=MEETING_TIMEOUT_S)

    def record(root, work, shard):
        if shard.name != ALONE:
            running.append(shard.name)
            meeting.wait()
            counted.append(len(running))
            time.sleep(OVERLAP_S)
            running.remove(shard.name)
        return ShardResult([], None)

    monkeypatch.setattr(sharded_suite, "_run_shard", record)
    _suite(tmp_path, capfd, {f"test_{number}.py": METHOD for number in range(TWO_JOBS * SHARDS_PER_JOB)})
    assert len(counted) == TWO_JOBS * SHARDS_PER_JOB and max(counted) == TWO_JOBS


def test_pytest_variables_of_the_caller_do_not_reach_the_shards(tmp_path, capfd, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "--deselect tests/test_b.py::TestC::test_m")
    code, out, _ = _suite(tmp_path, capfd, {"test_a.py": PASSING, "test_b.py": METHOD})
    assert code == 0 and "collected 6, ran 6" in out


def test_leanc_runs_one_job_in_every_shard(tmp_path, capfd, monkeypatch):
    monkeypatch.setenv("LEANC_JOBS", "4")
    reads_the_variable = "import os\ndef test_v():\n    assert os.environ['LEANC_JOBS'] == '1'\n"
    code, out, _ = _suite(tmp_path, capfd, {"test_a.py": reads_the_variable})
    assert code == 0, out


@pytest.mark.parametrize("send", SENDERS)
@pytest.mark.parametrize("signum", STOP_SIGNALS)
def test_an_interrupt_stops_every_shard_and_tool_and_writes_no_report(tmp_path, send, signum):
    junit = tmp_path / "junit.xml"
    argv = sleeping_suite(tmp_path, junit)
    with driver_with_sleepers(argv, tmp_path, sleepers=2) as (driver, _):
        send(driver, signum)
        out, err = assert_everything_stopped(driver, tmp_path, 128 + signum)
    assert "SUITE FAIL interrupted" in err and "SUITE PASS" not in out and "shard alone" not in out
    assert not junit.exists()


@pytest.mark.parametrize("arguments", [["tests/test_a.py::test_x"], ["--deselect", "tests/test_a.py"]])
def test_unusable_arguments_are_refused_before_any_run(arguments):
    with pytest.raises(SystemExit) as refused:
        main(arguments)
    assert refused.value.code == 2


@pytest.mark.parametrize(
    "listing",
    [
        "",
        "tests/test_a.py::test_x\n",
        "tests/test_a.py::test_x\n\n2 tests collected in 0.1s\n",
        "tests/test_a.py::test_x\ntests/test_a.py::test_x\n\n2 tests collected in 0.1s\n",
        "tests/test_a.py::test_x\n\n1 test collected, 1 error in 0.1s\n",
        "tests/test_a.py::test_x\n\n1/2 tests collected (1 deselected) in 0.1s\n",
        "tests/test_a.py::test_x\n1 test collected in 0.1s\n1 test collected in 0.1s\n",
    ],
)
def test_an_unclean_collection_listing_is_refused(listing):
    assert isinstance(collected_tests(listing), str)


@pytest.mark.parametrize("count", [1, SHARDS_PER_JOB, 23])
def test_the_shards_are_a_partition_of_the_files(count):
    files = [f"tests/test_{index}.py" for index in range(count)]
    shards = shards_of(files, 1)
    assert sorted(file for shard in shards for file in shard.paths) == sorted(files)
    assert len(shards) == len({shard.name for shard in shards}) == min(count, SHARDS_PER_JOB)


def test_the_junit_name_of_a_test_follows_pytest():
    assert case_id("tests/test_b.py::TestC::test_m[a/b.py::[x]") == ("tests.test_b.TestC", "test_m[a/b.py::[x]")


def test_every_test_that_runs_frama_c_runs_alone():
    others = [file for file in (REPO / "tests").glob("test_*.py") if file.name != Path(__file__).name]
    files = [file.name for file in others if "needs_framac" in file.read_text(encoding="utf-8")]
    argv = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-m", ALONE]
    listed = subprocess.run([*argv, "tests/test_examples_e2e.py", *(f"tests/{name}" for name in files)], cwd=REPO,
                            capture_output=True, text=True, check=True).stdout
    examples = {line.partition("[")[2].rstrip("]") for line in listed.splitlines() if "test_example_statuses[" in line}
    assert examples == {spec.parent.name for spec in (REPO / "examples").glob("*/spec*.yaml") if "wp" in load_spec(spec).gates}
    assert examples and files and [name for name in files if f"tests/{name}::" not in listed] == []
