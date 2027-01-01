from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from corpus_support import is_gone, wait_gone
from scripts.corpus_calls import REPO

START_WAIT_S = 60.0
EXIT_WAIT_S = 30.0
POLL_S = 0.05
SLEEP = [sys.executable, "-c", "import time; time.sleep(120)"]
SLEEPER = f"""
import os, subprocess, sys, time
from pathlib import Path

in_the_group = subprocess.Popen({SLEEP!r})
in_its_own_session = subprocess.Popen({SLEEP!r}, start_new_session=True)
record = Path(sys.argv[1]) / str(os.getpid())
record.with_suffix(".tmp").write_text(f"{{os.getpid()}} {{in_the_group.pid}} {{in_its_own_session.pid}}")
record.with_suffix(".tmp").rename(record.with_suffix(".pids"))
time.sleep(120)
"""

SLEEPING_TEST = """
import os, subprocess, sys

def test_sleep():
    subprocess.run([sys.executable, "-c", os.environ["SLEEPER"], os.environ["RECORD"]])
"""
SUITE_DRIVER = """
import sys
from pathlib import Path
from scripts import sharded_suite

sharded_suite.REPO = Path(sys.argv[1])
raise SystemExit(sharded_suite.main(["--jobs", "2", "--junitxml", sys.argv[2]]))
"""


def sleeping_suite(tmp_path: Path, junit: Path) -> list[str]:
    project = tmp_path / "sleeping"
    project.mkdir()
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\nmarkers = ['alone: x']\n")
    for name in ("a", "b"):
        (project / f"test_{name}.py").write_text(SLEEPING_TEST)
    return [sys.executable, "-c", SUITE_DRIVER, str(project), str(junit)]


def signal_process(driver: subprocess.Popen, signum: int) -> None:
    driver.send_signal(signum)


def signal_group(driver: subprocess.Popen, signum: int) -> None:
    os.killpg(driver.pid, signum)


SENDERS: tuple[Callable[[subprocess.Popen, int], None], ...] = (signal_process, signal_group)


def recorded_pids(record: Path) -> list[int]:
    return [int(pid) for file in record.glob("*.pids") for pid in file.read_text().split()]


def _wait_for_sleepers(driver: subprocess.Popen, record: Path, sleepers: int) -> None:
    deadline = time.monotonic() + START_WAIT_S
    while len(list(record.glob("*.pids"))) < sleepers and time.monotonic() < deadline:
        assert driver.poll() is None, driver.communicate()
        time.sleep(POLL_S)
    assert len(list(record.glob("*.pids"))) == sleepers


@contextmanager
def driver_with_sleepers(argv: list[str], tmp_path: Path, sleepers: int) -> Iterator[tuple[subprocess.Popen, Path]]:
    record, scratch = tmp_path / "record", tmp_path / "scratch"
    record.mkdir()
    scratch.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env |= {"PYTHONPATH": str(REPO), "TMPDIR": str(scratch), "SLEEPER": SLEEPER, "RECORD": str(record)}
    driver = subprocess.Popen(argv, cwd=REPO, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                              start_new_session=True)
    try:
        _wait_for_sleepers(driver, record, sleepers)
        yield driver, scratch
    finally:
        for pid in [driver.pid, *recorded_pids(record)]:
            if not is_gone(pid):
                os.kill(pid, signal.SIGKILL)
        driver.communicate(timeout=EXIT_WAIT_S)


def assert_everything_stopped(driver: subprocess.Popen, tmp_path: Path, exit_code: int) -> tuple[str, str]:
    out, err = driver.communicate(timeout=EXIT_WAIT_S)
    pids = recorded_pids(tmp_path / "record")
    assert driver.returncode == exit_code, err
    assert pids and [pid for pid in pids if not wait_gone(pid)] == []
    assert list((tmp_path / "scratch").iterdir()) == []
    return out, err
