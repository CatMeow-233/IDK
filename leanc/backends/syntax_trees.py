from __future__ import annotations

import os
import posixpath
import re
from bisect import bisect_left
from pathlib import Path
from typing import NamedTuple

from leanc.foundation.redact import redacted_excerpt
from leanc.foundation.runner import ProcResult
from leanc.lang.clang_ast import (
    KIND_KEY,
    PLACE_KEY,
    RECORD_DECL,
    SYSTEM_ROLES,
    TYPEDEF_DECL,
    ClangAstError,
    FileRole,
    placed_declarations,
)
from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import children, nodes
from leanc.rules.preprocessor import origin_lines

__all__ = ["AST_DUMP_FLAGS", "MissingTree", "file_role", "project_unit", "unit_declarations"]

AST_DUMP_FLAGS = ("-fsyntax-only", "-Xclang", "-ast-dump=json")
ALIAS_ROOTS = ("/proc/", "/dev/")
PSEUDO_FILE_PREFIX = "<"
OUTSIDE_THE_PROJECT = SYSTEM_ROLES | {FileRole.PSEUDO}
TYPE_DECLARATIONS = frozenset({RECORD_DECL, TYPEDEF_DECL})


def file_role(path: str, snapshot: Path, protected: frozenset[Path]) -> FileRole:
    if path.startswith(PSEUDO_FILE_PREFIX):
        return FileRole.PSEUDO
    if path.startswith(ALIAS_ROOTS):
        return FileRole.ALIASED
    root = str(snapshot)
    joined = posixpath.normpath(posixpath.join(root, path))
    if not _under(joined, root):
        return FileRole.SYSTEM
    resolved = os.path.realpath(joined)
    if Path(resolved) in protected:
        return FileRole.PROTECTED
    return FileRole.PROJECT if _under(resolved, root) else FileRole.SYSTEM


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(posixpath.sep) + posixpath.sep)


class MissingTree(NamedTuple):
    problem: str
    timed_out: bool = False


def unit_declarations(proc: ProcResult, source: str, snapshot: Path) -> list[dict] | MissingTree:
    if not proc.ok or proc.output_truncated:
        reason = proc.error or ("timed out" if proc.timed_out else redacted_excerpt(proc.stderr) or f"exit {proc.exit_code}")
        return MissingTree(f"clang printed no complete syntax tree of {source} ({reason})", proc.timed_out)
    try:
        declarations = placed_declarations(proc.stdout)
    except ClangAstError as error:
        return MissingTree(f"the syntax tree clang printed of {source} cannot be read ({error})")
    return [node for node in declarations if _is_read(node, node[PLACE_KEY][0], snapshot)]


def _is_read(declaration: dict, file: str, snapshot: Path) -> bool:
    return declaration[KIND_KEY] in TYPE_DECLARATIONS or file_role(file, snapshot, frozenset()) not in OUTSIDE_THE_PROJECT


def project_unit(source: str, root: dict, text: str, snapshot: Path) -> Unit:
    origins = origin_lines(text)
    line_ends = [found.start() for found in re.finditer(b"\n", text.encode("utf-8"))]

    def place(node: dict) -> None:
        begin = (node.get("range") or {}).get("begin") or {}
        offset = begin.get("expansionLoc", begin).get("offset")
        origin = None if offset is None else origins[bisect_left(line_ends, offset)]
        if origin is not None:
            node[PLACE_KEY] = (origin.file, origin.line)

    declarations = []
    for declaration in children(root):
        place(declaration)
        if PLACE_KEY in declaration and _is_read(declaration, declaration[PLACE_KEY][0], snapshot):
            declarations.append(declaration)
            for node in nodes(declaration):
                place(node)
    return Unit(source, declarations)
