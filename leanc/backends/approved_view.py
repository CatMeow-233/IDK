from __future__ import annotations

import os
from collections.abc import Iterable

from leanc.foundation.models import Diagnostic, Location
from leanc.rules.include_trace import enters_alias, include_trace
from leanc.toolchain.context import BackendContext

__all__ = [
    "APPROVED_FILE_PROBLEMS",
    "CHANGED_WITHOUT_EDITABLE_FILES",
    "EDITABLE_DEPENDENCE_RULE_ID",
    "ENTRY_REMEDY",
    "PRESENCE_REMEDY",
    "dependence_diagnostic",
    "dependence_text",
    "text_dependence",
    "unapproved_entry",
]

APPROVED_FILE_PROBLEMS = "approved_file_problems"
EDITABLE_DEPENDENCE_RULE_ID = "editable-dependence"
ERROR_MARK = "error:"
MAX_ERROR_CHARS = 200
CHANGED_WITHOUT_EDITABLE_FILES = "is another one when the editable files are absent"
CONSEQUENCE = "the editable code could change what it is checked against, so no verdict is possible"
ENTRY_REMEDY = (
    "to call a function of an editable file, declare it in a protected header and drop static in the editable file; put "
    "macros, types and tables this file needs into a protected header"
)
PRESENCE_REMEDY = (
    "this file, or a header it includes, asks with __has_include whether an editable file exists, or reads one with .include "
    "or .incbin of inline assembly: remove that, and put what this file needs into a protected header"
)


def dependence_text(what: str, how: str, stderr: str) -> str:
    error = next((line.strip()[:MAX_ERROR_CHARS] for line in stderr.splitlines() if ERROR_MARK in line), None)
    remedy = PRESENCE_REMEDY if how == CHANGED_WITHOUT_EDITABLE_FILES else ENTRY_REMEDY
    return f"{what} {how}{f' ({error})' if error else ''}: {CONSEQUENCE}; {remedy}"


def dependence_diagnostic(tool: str, file: str, dependence: str) -> Diagnostic:
    return Diagnostic(tool=tool, rule_id=EDITABLE_DEPENDENCE_RULE_ID, severity="error", message=dependence, location=Location(file=file))


def unapproved_entry(ctx: BackendContext, names: Iterable[str]) -> str | None:
    editable = {
        os.path.realpath(root / rel): rel for root in (ctx.project_root, ctx.snapshot_dir) for rel in ctx.spec.editable_paths()
    }
    for name in names:
        if enters_alias(name, os.path.abspath(ctx.snapshot_dir)):
            return f"enters {name}, a path through /proc or /dev that can lead to an editable file"
        rel = editable.get(os.path.realpath(ctx.snapshot_dir / name))
        if rel is not None:
            return f"enters the editable file {rel}"
    return None


def text_dependence(ctx: BackendContext, what: str, checked: str, approved: str | None, stderr: str) -> str | None:
    entry = unapproved_entry(ctx, (span.name for span in include_trace(checked, directive_lines=False).spans))
    if entry is None and approved == checked:
        return None
    return dependence_text(what, entry or CHANGED_WITHOUT_EDITABLE_FILES, stderr)
