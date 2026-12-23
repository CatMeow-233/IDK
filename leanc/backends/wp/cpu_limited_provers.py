from __future__ import annotations

import os
import re
import shlex
from itertools import count
from pathlib import Path

SMOKE_TEST_CPU_LIMIT_S = 4
STATUS_OF_A_PROVER_THAT_USED_ITS_CPU_TIME = 152
EXECUTABLE_MODE = 0o755
LIMITED_PROVER = f"""\
#!/bin/sh
ulimit -S -t {SMOKE_TEST_CPU_LIMIT_S} || exit 1
{{prover}} "$@"
status=$?
if [ "$status" -eq {STATUS_OF_A_PROVER_THAT_USED_ITS_CPU_TIME} ]; then
    printf 'Timeout\\nunknown\\n'
    exit 0
fi
exit "$status"
"""

_PROVER_PATH_RE = re.compile(r'(?m)^path\s*=\s*"([^"]*)"')


def cpu_limited_why3_config(conf: Path, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    numbers = count()

    def limited(entry: re.Match[str]) -> str:
        prover = Path(entry.group(1))
        script = directory / f"{next(numbers)}-{prover.name}"
        script.write_text(LIMITED_PROVER.format(prover=shlex.quote(str(prover))), encoding="utf-8")
        script.chmod(EXECUTABLE_MODE)
        if not os.access(script, os.X_OK):
            raise PermissionError(f"{script} cannot be executed (is the project on a noexec mount?)")
        return f'path = "{script}"'

    limited_conf = directory / conf.name
    limited_conf.write_text(_PROVER_PATH_RE.sub(limited, conf.read_text(encoding="utf-8")), encoding="utf-8")
    return limited_conf
