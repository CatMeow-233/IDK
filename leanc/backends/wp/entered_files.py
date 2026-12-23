from __future__ import annotations

import os
import re
from pathlib import Path

from leanc.backends.cbmc.entered_files import Verifier, compare_includes, entered_files_summary, include_trace_argv
from leanc.backends.clang import preprocess_argv
from leanc.lang.preprocessed_text import without_comments
from leanc.rules.preprocessor import linemarker
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, snapshot_files

__all__ = [
    "ENTERED_FILES_CONSEQUENCE",
    "FRAMA_C_TEXT_DIR",
    "MACRO_LINES_FLAG",
    "clang_trace_argv",
    "RESERVED_FRAMA_C_PREFIX",
    "entered_files_problem",
    "frama_c_unit_files",
    "include_list_path",
    "kept_machdep_directory",
    "kept_text",
    "reserved_name_problem",
    "without_machdep_directory",
    "without_macro_lines",
]

FRAMA_C_TEXT_DIR = "cpp"
KEPT_TEXT_GLOB = "*.i"
MACHDEP_DIR_PREFIX = "__fc_machdep"
HEAD_LINES = 8
RESERVED_FRAMA_C_PREFIX = "__fc_"
INCLUDE_LIST_DIR = "includes"
MACRO_LINES_FLAG = "-dD"
MACRO_LINE_RE = re.compile(r"^#(?:define|undef)[ \t].*", re.MULTILINE)
FRAMA_C_PREPROCESSING = "Frama-C's preprocessing"
FRAMA_C_LABEL = "Frama-C"
ENTERED_FILES_CONSEQUENCE = (
    "so WP would prove other header text than clang compiles (a file gcc skips, or a header Frama-C finds "
    "elsewhere); no verdict"
)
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


def kept_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def without_machdep_directory(text: str, kept_dir: Path) -> str:
    return re.sub(re.escape(f"{kept_dir}/{MACHDEP_DIR_PREFIX}") + r"[^/\"]*", MACHDEP_DIR_PREFIX, text)


def without_macro_lines(text: str) -> str:
    return MACRO_LINE_RE.sub(lambda line: " " * len(line.group()), text)


def kept_machdep_directory(kept_dir: Path) -> Path | None:
    return next(kept_dir.glob(MACHDEP_DIR_PREFIX + "*"), None)


def frama_c_unit_files(ctx: BackendContext, kept_dir: Path) -> dict[str, Path]:
    cwd = os.path.abspath(ctx.snapshot_dir)
    snapshot = os.path.realpath(ctx.snapshot_dir)
    files: dict[str, Path] = {}
    ambiguous: set[str] = set()
    for path in sorted(kept_dir.glob(KEPT_TEXT_GLOB)):
        main = _main_file(kept_text(path))
        if main is None:
            continue
        resolved = os.path.realpath(os.path.join(cwd, main))
        if resolved.startswith(snapshot.rstrip(os.sep) + os.sep):
            unit = os.path.relpath(resolved, snapshot).replace(os.sep, "/")
            if unit in files:
                ambiguous.add(unit)
            files[unit] = path
    return {unit: path for unit, path in files.items() if unit not in ambiguous}


def include_list_path(work: Path, index: int) -> Path:
    return work / INCLUDE_LIST_DIR / f"unit-{index}.txt"


def clang_trace_argv(ctx: BackendContext, rel: str, include_list: Path) -> list[str]:
    include_list.parent.mkdir(parents=True, exist_ok=True)
    include_list.unlink(missing_ok=True)
    *options, source = preprocess_argv(ctx.tools.clang, ctx, rel)
    return include_trace_argv([*options, MACRO_LINES_FLAG, source], include_list)


def entered_files_problem(
    ctx: BackendContext, source: str, clang_text: str, include_list: list[str] | None, frama_c_text: str
) -> str | None:
    if include_list is None:
        return f"clang -E of {source} wrote no include list, {ENTERED_FILES_CONSEQUENCE}"
    comparison = compare_includes(ctx, source, clang_text, include_list, without_comments(frama_c_text), verifier=Verifier.FRAMA_C)
    return entered_files_summary(source, FRAMA_C_PREPROCESSING, FRAMA_C_LABEL, comparison, ENTERED_FILES_CONSEQUENCE)
