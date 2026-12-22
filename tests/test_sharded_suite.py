from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from interrupt_support import SENDERS, assert_everything_stopped, driver_with_sleepers
from leanc.specs.loader import load_spec
from scripts.corpus_calls import REPO, STOP_SIGNALS
from scripts.gate.junit import judge_junit, read_junit
from scripts.sharded_suite import ALONE, SHARDS_PER_JOB, case_id, collected_tests, main, run_suite, shards_of

TWO_JOBS = 2
PYPROJECT = "[tool.pytest.ini_options]\ntestpaths = ['tests']\nmarkers = ['alone: x']\n"
PASSING = "import pytest\n\n@pytest.mark.parametrize('v', ['a b', 'x::y', '\\u00e9[', '<&\"', ''])\ndef test_p(v):\n    pass\n"
METHOD = "class TestC:\n    def test_m(self):\n        pass\n"
ONLY_ALONE = "import pytest\n\n@pytest.mark.alone\ndef test_o():\n    pass\n"
OVERLAP = (
    "import time\nfrom pathlib import Path\nimport pytest\n"
    "RUNNING = Path(__file__).parent.parent / 'running'\n"
    "def _run(name, beside):\n"
    "    RUNNING.mkdir(exist_ok=True)\n    (RUNNING / name).touch()\n    time.sleep(0.2)\n"
    "    seen = len(list(RUNNING.iterdir()))\n    (RUNNING / name).unlink()\n    assert beside or seen == 1\n"
    "def test_beside_others():\n    _run('NAME', True)\n"
    "@pytest.mark.alone\ndef test_alone():\n    _run('NAME-alone', False)\n"
)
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
    "bytes-that-are-no-text": ("import os\ndef test_f():\n    os.write(2, b'\\xff')\n    assert False\n", "1 failed"),
}
SLEEPING = (
    "import os, subprocess, sys\ndef test_s():\n"
    "    subprocess.run([sys.executable, '-c', os.environ['SLEEPER'], os.environ['RECORD']])\n"
)
DRIVER = """
import sys
from pathlib import Path
from scripts import sharded_suite

sharded_suite.REPO = Path(sys.argv[1])
raise SystemExit(sharded_suite.main(["--jobs", "2", "--junitxml", sys.argv[2]]))
"""


def _project(tmp_path: Path, files: dict[str, str]) -> Path:
    tests = tmp_path / "project" / "tests"
    tests.mkdir(parents=True)
    (tests.parent / "pyproject.toml").write_text(PYPROJECT)
    for name, text in files.items():
        (tests / name).write_text(text, encoding="utf-8")
    return tests.parent


def _suite(tmp_path: Path, capfd, files: dict[str, str]) -> tuple[int, str, Path]:
    junit = tmp_path / "junit.xml"
    code = run_suite(_project(tmp_path, files), TWO_JOBS, [], junit)
    return code, capfd.readouterr().out, junit


def test_a_clean_suite_passes_and_its_merged_report_holds_every_test(tmp_path, capfd):
    files = {"test_a.py": PASSING, "test_b.py": METHOD, "test_c.py": PASSING, "test_d.py": ONLY_ALONE}
    code, out, junit = _suite(tmp_path, capfd, files)
    assert code == 0 and "SUITE PASS collected 12, ran 12, skipped 0" in out
    verdict = judge_junit(read_junit(junit))
    assert verdict.ok and verdict.detail.startswith("12 tests")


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


def test_tests_marked_alone_run_after_the_others_with_nothing_beside_them(tmp_path, capfd):
    files = {f"test_{name}.py": OVERLAP.replace("NAME", name) for name in ("a", "b", "c")}
    code, out, _ = _suite(tmp_path, capfd, files)
    assert code == 0, out
    assert "PASS shard alone" in out and "3 tests" in out[out.index("shard alone"):]


def test_pytest_variables_of_the_caller_do_not_reach_the_shards(tmp_path, capfd, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "--deselect tests/test_b.py::TestC::test_m")
    code, out, _ = _suite(tmp_path, capfd, {"test_a.py": PASSING, "test_b.py": METHOD})
    assert code == 0 and "collected 6, ran 6" in out


@pytest.mark.parametrize("send", SENDERS)
@pytest.mark.parametrize("signum", STOP_SIGNALS)
def test_an_interrupt_stops_every_shard_and_tool_and_writes_no_report(tmp_path, send, signum):
    project = _project(tmp_path, {"test_a.py": SLEEPING, "test_b.py": SLEEPING, "test_c.py": ONLY_ALONE})
    argv = [sys.executable, "-c", DRIVER, str(project), str(tmp_path / "junit.xml")]
    with driver_with_sleepers(argv, tmp_path, sleepers=2) as (driver, _):
        send(driver, signum)
        out, err = assert_everything_stopped(driver, tmp_path, 128 + signum)
    assert "SUITE FAIL interrupted" in err and "SUITE PASS" not in out and "shard alone" not in out
    assert not (tmp_path / "junit.xml").exists()


@pytest.mark.parametrize("arguments", [["--jobs", "0"], ["tests/test_a.py::test_x"], ["--deselect", "tests/test_a.py"]])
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
    assert examples == {spec.parent.name for spec in (REPO / "examples").glob("*/spec.yaml") if "wp" in load_spec(spec).gates}
    assert examples and files and [name for name in files if f"tests/{name}::" not in listed] == []
