from __future__ import annotations

import json
import sys
from pathlib import Path

from leanc.foundation.errors import LeanCError
from leanc.foundation.models import RunRecord
from leanc.foundation.status import exit_code
from leanc.pipeline.commands.session import (
    GENERATION_SUCCEEDED_EXIT_CODE,
    explicit_root,
    is_unverified_generation,
)
from leanc.pipeline.config import CONFIG_FILE
from leanc.pipeline.freshness import status_for_workspace, stale_files
from leanc.reports.json_report import read_run_record, summary
from leanc.reports.markdown import render_run_md
from leanc.toolchain.context import runs_dir

LATEST_RUN = "latest"
STALE_WARNING = (
    "leanc: warning: STALE: the current workspace differs from what this run verified, so its status does "
    "not describe the current workspace: "
)


def discover_root(start: Path) -> Path:
    start = start.resolve()
    for directory in (start, *start.parents):
        if (directory / CONFIG_FILE).is_file() or (directory / ".leanc").is_dir():
            return directory
    return start


def find_run(arg: str | None, root: Path) -> Path:
    if arg and Path(arg).exists():
        given = Path(arg)
        return given.parent if given.is_file() else given
    all_runs = runs_dir(root)
    if not all_runs.is_dir():
        raise LeanCError(f"no runs found under {all_runs}")
    if not arg or arg == LATEST_RUN:
        recorded = [d for d in all_runs.iterdir() if d.is_dir() and (d / "run.json").exists()]
        if not recorded:
            raise LeanCError(f"no runs found under {all_runs}")
        return max(recorded, key=lambda d: (d / "run.json").stat().st_mtime)
    named = all_runs / arg
    if not named.is_dir():
        raise LeanCError(f"run {arg!r} not found under {all_runs}")
    return named


def _report_exit_code(record: RunRecord, stale: list[str]) -> int:
    if is_unverified_generation(record):
        return GENERATION_SUCCEEDED_EXIT_CODE
    return exit_code(status_for_workspace(record.status, stale))


def cmd_report(args) -> int:
    root = explicit_root(args) or discover_root(Path("."))
    run = find_run(args.run, root)
    record = read_run_record(run / "run.json")
    stale = stale_files(record)
    if args.format == "json":
        data = record.model_dump(mode="json")
        if record.verification:
            data["summary"] = summary(record.verification)
        data["stale_files"] = stale
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print(render_run_md(record))
    if stale:
        print(STALE_WARNING + ", ".join(stale), file=sys.stderr)
    return _report_exit_code(record, stale)
