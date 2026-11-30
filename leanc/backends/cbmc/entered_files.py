from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from leanc.rules.preprocessor import entered_spans, include_guard, releases_macro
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


class _ReentryGuards:
    def __init__(self, snapshot: str) -> None:
        self.snapshot = Path(snapshot)
        self._texts: list[str] | None = None

    def _snapshot_texts(self) -> list[str]:
        if self._texts is None:
            files = sorted(path for path in self.snapshot.rglob("*") if path.is_file())
            self._texts = [path.read_text(encoding="utf-8", errors="replace") for path in files]
        return self._texts

    def skips_reentry(self, rel: str) -> bool:
        path = self.snapshot / rel
        guard = include_guard(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else None
        return guard is not None and not any(releases_macro(text, guard) for text in self._snapshot_texts())


def compared_entries(ctx: BackendContext, pp_output: str, *, snapshot_only: bool = False) -> ComparedEntries:
    cwd = os.path.abspath(ctx.snapshot_dir)
    snapshot = os.path.realpath(ctx.snapshot_dir)
    owned = (snapshot, os.path.realpath(ctx.run_dir), os.path.realpath(ctx.project_root))
    guards = _ReentryGuards(snapshot)
    entered: set[str] = set()
    files: list[str] = []
    aliased: list[str] = []
    for entry in entered_spans(pp_output):
        path = os.path.realpath(os.path.join(cwd, entry.name))
        if _aliased(os.path.join(cwd, entry.name)) or _aliased(path):
            aliased.append(entry.name)
            continue
        if _within(path, snapshot):
            rel = os.path.relpath(path, snapshot).replace(os.sep, POSIX_SEPARATOR)
            if rel in entered and entry.empty and guards.skips_reentry(rel):
                continue
            entered.add(rel)
            files.append(rel)
        elif not snapshot_only and (not entry.system or any(_within(path, root) for root in owned)):
            files.append(path)
    return ComparedEntries(tuple(files), tuple(dict.fromkeys(aliased)))
