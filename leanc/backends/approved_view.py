from __future__ import annotations

import os
from collections.abc import Iterable

from leanc.rules.include_trace import include_trace
from leanc.toolchain.context import BackendContext

__all__ = ["dependence_text", "editable_file_among", "text_dependence"]

ERROR_MARK = "error:"
MAX_ERROR_CHARS = 200
REMEDY = (
    "the editable code could change what it is checked against, so no verdict is possible; put what this file needs into "
    "a protected header"
)


def dependence_text(what: str, entered: str | None, stderr: str) -> str:
    error = next((line.strip()[:MAX_ERROR_CHARS] for line in stderr.splitlines() if ERROR_MARK in line), None)
    how = f"enters the editable file {entered}" if entered else "is another one when the editable files are absent"
    return f"{what} {how}{f' ({error})' if error else ''}: {REMEDY}"


def editable_file_among(ctx: BackendContext, names: Iterable[str]) -> str | None:
    editable = {
        os.path.realpath(root / rel): rel for root in (ctx.project_root, ctx.snapshot_dir) for rel in ctx.spec.editable_paths()
    }
    found = (editable.get(os.path.realpath(ctx.snapshot_dir / name)) for name in names)
    return next((rel for rel in found if rel is not None), None)


def text_dependence(ctx: BackendContext, what: str, checked: str, approved: str | None, stderr: str) -> str | None:
    spans = include_trace(checked, directive_lines=False).spans
    entered = editable_file_among(ctx, (span.name for span in spans))
    return dependence_text(what, entered, stderr) if entered or approved != checked else None
