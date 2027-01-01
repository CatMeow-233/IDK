from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from corpus_support import make_projects, pins_for, wait_gone, write_pins
from interrupt_support import EXIT_WAIT_S, SENDERS, assert_everything_stopped, driver_with_sleepers
from scripts.corpus_calls import REPO, STOP_SIGNALS, communicate

KEYS = ["a/one", "b/two"]
CALLS_NAME = "calls"
SECOND_NAME = "second-child-started"
SPAWNING_S = 3.0
SPAWNER = (
    "import subprocess, sys, time\n"
    "from pathlib import Path\n"
    "for _ in range(1000):\n"
    "    subprocess.Popen([sys.argv[1], '60'], start_new_session=True)\n"
    "    Path('spawning').touch()\n"
    "    time.sleep(0.005)\n"
)
DRIVER = f"""
import os, sys
from pathlib import Path
from scripts.corpus import main
from scripts.corpus_calls import communicate
from scripts.corpus_pins import Observation
repo, record = Path(sys.argv[1]), Path(os.environ["RECORD"])
def runner(key, project, work):
    with (record / {CALLS_NAME!r}).open("a", encoding="utf-8") as calls:
        calls.write(key + "\\n")
    communicate([sys.executable, "-c", os.environ["SLEEPER"], str(record)], {{}}, work, 600)
    communicate(["touch", str(record / {SECOND_NAME!r})], {{}}, work, 600)
    return Observation(key, error="child ended")
raise SystemExit(main(["--jobs", "1"], runner=runner, check_environment=lambda work: None, repo=repo))
"""
INTERRUPTED_AT_EVERY_LINE = """
import os, signal, subprocess, sys
from itertools import count
from pathlib import Path
from scripts import corpus_calls

def lines_of_the_handler(at):
    lines = 0
    def second_signal(frame, event, arg):
        nonlocal lines
        lines += event == "line"
        if event == "line" and lines == at:
            signal.raise_signal(signal.SIGINT)
        return second_signal
    child = subprocess.Popen(["sleep", "60"], start_new_session=True)
    corpus_calls._CHILDREN.live = {child}
    corpus_calls._kill_tree = subprocess.Popen.kill
    with corpus_calls.children_stopped_on_signals():
        sys.settrace(second_signal)
        try:
            corpus_calls._on_stop_signal(signal.SIGTERM, None)
        except corpus_calls.CorpusInterrupted:
            sys.settrace(None)
            assert child.wait(10) == -signal.SIGKILL
            return lines
    raise SystemExit(f"no exception with the second signal at line {at}")

print(next(at for at in count(1) if lines_of_the_handler(at) < at))
"""


@pytest.mark.parametrize("send", SENDERS)
@pytest.mark.parametrize("signum", STOP_SIGNALS)
def test_signal_kills_children_cancels_pending_and_removes_work(tmp_path, send, signum):
    repo, record = tmp_path / "repo", tmp_path / "record"
    make_projects(repo, KEYS)
    write_pins(repo, pins_for(repo, KEYS))
    with driver_with_sleepers([sys.executable, "-c", DRIVER, str(repo)], tmp_path, sleepers=1) as (driver, _):
        send(driver, signum)
        out, err = assert_everything_stopped(driver, tmp_path, 128 + signum)
    assert "CORPUS" not in out and f"interrupted by {signal.Signals(signum).name}" in err
    assert (record / CALLS_NAME).read_text(encoding="utf-8").split() == KEYS[:1]
    assert not (record / SECOND_NAME).exists()


def test_a_second_signal_at_any_line_of_the_stop_does_not_hang_it():
    argv = [sys.executable, "-c", INTERRUPTED_AT_EVERY_LINE]
    done = subprocess.run(argv, cwd=REPO, capture_output=True, text=True, timeout=EXIT_WAIT_S, check=False)
    assert done.returncode == 0 and int(done.stdout) > 10, done.stdout + done.stderr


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
