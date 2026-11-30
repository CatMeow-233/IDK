from __future__ import annotations

import os
from pathlib import Path

from leanc.backends.cbmc.entered_files import ComparedEntries, compared_entries
from leanc.lang.c_lexer import CSource
from leanc.rules.preprocessor import linemarker
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, snapshot_files

__all__ = [
    "ENTERED_FILES_CONSEQUENCE",
    "FRAMA_C_TEXT_DIR",
    "RESERVED_FRAMA_C_PREFIX",
    "entered_files_problem",
    "frama_c_unit_texts",
    "reserved_name_problem",
]

FRAMA_C_TEXT_DIR = "cpp"
KEPT_TEXT_GLOB = "*.i"
HEAD_LINES = 8
RESERVED_FRAMA_C_PREFIX = "__fc_"
MAX_LISTED = 5
NOTHING = "nothing"
ENTERED_FILES_CONSEQUENCE = (
    "so WP would prove other header text than clang compiles (a header map in sources.include_dirs, a file gcc "
    "skips, or a header Frama-C finds elsewhere); no verdict"
)
ALIASED_CONSEQUENCE = "through /proc or /dev, a path that names another file for the tool than for Lean C; no verdict"
RESERVED_NAME_CONSEQUENCE = (
    "is named like a header of Frama-C itself (__fc_*): its include search would find the project file in place of "
    "Frama-C's machine model or built-in macros, which clang never reads; rename it"
)


def reserved_name_problem(spec: Spec) -> str | None:
    reserved = [rel for rel in snapshot_files(spec) if Path(rel).name.startswith(RESERVED_FRAMA_C_PREFIX)]
    return f"{', '.join(reserved)} {RESERVED_NAME_CONSEQUENCE}" if reserved else None


def _main_file(text: str) -> str | None:
    for line in text.split("\n", HEAD_LINES)[:HEAD_LINES]:
        marker = linemarker(line)
        if marker is not None and not marker.file.startswith("<"):
            return marker.file
    return None


def frama_c_unit_texts(ctx: BackendContext, kept_dir: Path) -> dict[str, str]:
    cwd = os.path.abspath(ctx.snapshot_dir)
    snapshot = os.path.realpath(ctx.snapshot_dir)
    texts: dict[str, str] = {}
    ambiguous: set[str] = set()
    for path in sorted(kept_dir.glob(KEPT_TEXT_GLOB)):
        text = path.read_text(encoding="utf-8", errors="replace")
        main = _main_file(text)
        if main is None:
            continue
        resolved = os.path.realpath(os.path.join(cwd, main))
        if resolved.startswith(snapshot.rstrip(os.sep) + os.sep):
            unit = os.path.relpath(resolved, snapshot).replace(os.sep, "/")
            if unit in texts:
                ambiguous.add(unit)
            texts[unit] = text
    return {unit: text for unit, text in texts.items() if unit not in ambiguous}


def _shown(files: list[str]) -> str:
    listed = ", ".join(files[:MAX_LISTED])
    more = f" (+{len(files) - MAX_LISTED} more)" if len(files) > MAX_LISTED else ""
    return listed + more if files else NOTHING


def _first_difference(left: list[str], right: list[str]) -> int:
    return next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), min(len(left), len(right)))


def _without_comments(text: str) -> str:
    return CSource(text).nocomment


def entered_files_problem(ctx: BackendContext, source: str, clang_text: str, frama_c_text: str) -> str | None:
    by_clang: ComparedEntries = compared_entries(ctx, _without_comments(clang_text), snapshot_only=True)
    by_frama_c: ComparedEntries = compared_entries(ctx, _without_comments(frama_c_text), snapshot_only=True)
    aliased = list(dict.fromkeys([*by_clang.aliased, *by_frama_c.aliased]))
    if aliased:
        return f"clang -E or Frama-C's preprocessing of {source} enters {_shown(aliased)} {ALIASED_CONSEQUENCE}"
    left, right = list(by_clang.files), list(by_frama_c.files)
    if left == right:
        return None
    first = _first_difference(left, right)
    return (
        f"clang -E and Frama-C's preprocessing of {source} enter different project files from entry {first + 1} "
        f"(clang: {_shown(left[first:])}; Frama-C: {_shown(right[first:])}), {ENTERED_FILES_CONSEQUENCE}"
    )
