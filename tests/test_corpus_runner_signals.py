from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from scripts.corpus_calls import REPO, communicate
from corpus_support import make_projects, pins_for, wait_gone, write_pins

KEYS = ["a/one", "b/two"]
PIDS_NAME = "pids"
CALLS_NAME = "calls"
SECOND_NAME = "second-child-started"
START_WAIT_S = 30.0
EXIT_WAIT_S = 30.0
POLL_S = 0.05
SPAWNING_S = 2.0
SPAWNER = (
    "import subprocess, sys, time\n"
    "from pathlib import Path\n"
    "for _ in range(1000):\n"
    "    subprocess.Popen([sys.argv[1], '60'], start_new_session=True)\n"
    "    Path('spawning').touch()\n"
    "    time.sleep(0.005)\n"
)
CHILD = (
    "import os, subprocess, sys, time\n"
    "from pathlib import Path\n"
    "record = Path(sys.argv[1])\n"
    "sleep = [sys.executable, '-c', 'import time; time.sleep(120)']\n"
    "in_the_group, in_its_own_session = subprocess.Popen(sleep), subprocess.Popen(sleep, start_new_session=True)\n"
    "(record / 'pids.tmp').write_text(f'{os.getpid()} {in_the_group.pid} {in_its_own_session.pid}')\n"
    "os.rename(record / 'pids.tmp', record / 'pids')\n"
    "time.sleep(120)\n"
)
DRIVER = (
    f"SECOND_NAME = {SECOND_NAME!r}\n"
    "import sys\n"
    "from pathlib import Path\n"
    "from scripts.corpus import main\n"
    "from scripts.corpus_calls import communicate\n"
    "from scripts.corpus_pins import Observation\n"
    "repo, record, child = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]\n"
    "def runner(key, project, work):\n"
    "    with (record / 'calls').open('a', encoding='utf-8') as calls:\n"
    "        calls.write(key + '\\n')\n"
    "    communicate([sys.executable, '-c', child, str(record)], {}, work, 600)\n"
    "    communicate([sys.executable, '-c', f'open({str(record / SECOND_NAME)!r}, \"w\")'], {}, work, 600)\n"
    "    return Observation(key, error='child ended')\n"
    "raise SystemExit(main(['--jobs', '1'], runner=runner, check_environment=lambda work: None, repo=repo))\n"
)


def _wait_for(path: Path) -> None:
    deadline = time.monotonic() + START_WAIT_S
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(POLL_S)
    assert path.exists()


def _start_driver(tmp_path: Path) -> tuple[subprocess.Popen, Path, Path]:
    repo, record, work_root = tmp_path / "repo", tmp_path / "record", tmp_path / "tmp"
    for directory in (repo, record, work_root):
        directory.mkdir()
    make_projects(repo, KEYS)
    write_pins(repo, pins_for(repo, KEYS))
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")} | {
        "PYTHONPATH": str(REPO),
        "TMPDIR": str(work_root),
    }
    driver = subprocess.Popen(
        [sys.executable, "-c", DRIVER, str(repo), str(record), CHILD],
        cwd=REPO, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    return driver, record, work_root


def _kill_leftovers(driver: subprocess.Popen, record: Path) -> None:
    if driver.poll() is not None:
        return
    pids = (record / PIDS_NAME).read_text().split() if (record / PIDS_NAME).exists() else []
    for pid in [driver.pid, *(int(p) for p in pids)]:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            continue
    driver.communicate()


@pytest.fixture
def started(tmp_path):
    driver, record, work_root = _start_driver(tmp_path)
    yield driver, record, work_root
    _kill_leftovers(driver, record)


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_signal_kills_children_cancels_pending_and_removes_work(started, signum):
    driver, record, work_root = started
    _wait_for(record / PIDS_NAME)
    pids = [int(pid) for pid in (record / PIDS_NAME).read_text().split()]
    driver.send_signal(signum)
    out, err = driver.communicate(timeout=EXIT_WAIT_S)
    assert driver.returncode == 128 + signum, err
    assert "CORPUS" not in out and f"interrupted by {signal.Signals(signum).name}" in err
    assert len(pids) == 3 and all(wait_gone(pid) for pid in pids)
    assert list(work_root.iterdir()) == []
    assert (record / CALLS_NAME).read_text(encoding="utf-8").split() == KEYS[:1]
    assert not (record / SECOND_NAME).exists()


def _running(program: Path) -> list[int]:
    return [int(entry.name) for entry in Path("/proc").glob("[0-9]*") if os.path.realpath(entry / "exe") == str(program)]


def test_a_child_that_starts_tools_while_it_is_killed_leaves_none_behind(tmp_path):
    program = tmp_path / "sleep"
    shutil.copy(shutil.which("sleep"), program)
    with pytest.raises(subprocess.TimeoutExpired):
        communicate([sys.executable, "-c", SPAWNER, str(program)], dict(os.environ), tmp_path, SPAWNING_S)
    left = [pid for pid in _running(program) if not wait_gone(pid)]
    for pid in left:
        os.kill(pid, signal.SIGKILL)
    assert (tmp_path / "spawning").exists() and left == []
