from __future__ import annotations

import os

from leanc.rules.preprocessor import entered_files
from leanc.toolchain.context import BackendContext

__all__ = ["CWD_LINKS", "compared_entries"]

CWD_LINKS = ("/proc/self/cwd", "/proc/thread-self/cwd")
POSIX_SEPARATOR = "/"


def _as_the_tool_saw_it(name: str, cwd: str) -> str:
    for link in CWD_LINKS:
        if name == link or name.startswith(link + POSIX_SEPARATOR):
            return cwd + name[len(link):]
    return name if os.path.isabs(name) else os.path.join(cwd, name)


def _within(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def compared_entries(ctx: BackendContext, pp_output: str) -> list[str]:
    cwd = os.path.abspath(ctx.snapshot_dir)
    snapshot = os.path.realpath(ctx.snapshot_dir)
    owned = (snapshot, os.path.realpath(ctx.run_dir), os.path.realpath(ctx.project_root))
    compared: list[str] = []
    for entry in entered_files(pp_output):
        path = os.path.realpath(_as_the_tool_saw_it(entry.name, cwd))
        if _within(path, snapshot):
            compared.append(os.path.relpath(path, snapshot).replace(os.sep, POSIX_SEPARATOR))
        elif not entry.system or any(_within(path, root) for root in owned):
            compared.append(path)
    return compared
