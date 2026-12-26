import os
import subprocess
import sys
from pathlib import Path

import leanc

PRINT_DATA_DIRS = (
    "from leanc.toolchain.context import leanc_include_dir, leanc_runtime_dir\n"
    "print(leanc_include_dir(), leanc_runtime_dir(), sep='\\n')\n"
)


def test_the_data_directories_of_a_linked_installation_are_the_ones_the_sandbox_binds(tmp_path):
    installation = Path(leanc.__file__).resolve().parents[1]
    link = tmp_path / "linked"
    link.symlink_to(installation, target_is_directory=True)
    run = subprocess.run(
        [sys.executable, "-P", "-c", PRINT_DATA_DIRS], env=os.environ | {"PYTHONPATH": str(link)},
        capture_output=True, text=True, check=True,
    )
    data = installation / "leanc" / "data"
    assert run.stdout.splitlines() == [str(data / "include"), str(data / "runtime")]
