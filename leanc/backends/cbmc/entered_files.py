from __future__ import annotations

import os
from dataclasses import dataclass

from leanc.rules.preprocessor import entered_files
from leanc.toolchain.context import BackendContext

__all__ = ["ALIAS_ROOTS", "ComparedEntries", "compared_entries"]

ALIAS_ROOTS = ("/proc", "/dev")
POSIX_SEPARATOR = "/"


@dataclass(frozen=True)
class ComparedEntries:
    files: tuple[str, ...]
    aliased: tuple[str, ...]


def _within(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _aliased(name: str) -> bool:
    return any(_within(os.path.normpath(name), root) for root in ALIAS_ROOTS)


def compared_entries(ctx: BackendContext, pp_output: str, *, snapshot_only: bool = False) -> ComparedEntries:
    cwd = os.path.abspath(ctx.snapshot_dir)
    snapshot = os.path.realpath(ctx.snapshot_dir)
    owned = (snapshot, os.path.realpath(ctx.run_dir), os.path.realpath(ctx.project_root))
    files: list[str] = []
    aliased: list[str] = []
    for entry in entered_files(pp_output):
        path = os.path.realpath(os.path.join(cwd, entry.name))
        if _aliased(os.path.join(cwd, entry.name)) or _aliased(path):
            aliased.append(entry.name)
            continue
        if _within(path, snapshot):
            files.append(os.path.relpath(path, snapshot).replace(os.sep, POSIX_SEPARATOR))
        elif not snapshot_only and (not entry.system or any(_within(path, root) for root in owned)):
            files.append(path)
    return ComparedEntries(tuple(dict.fromkeys(files)), tuple(dict.fromkeys(aliased)))
