from __future__ import annotations

import os
import posixpath
import re
from bisect import bisect_left
from pathlib import Path

from leanc.lang.clang_ast import (
    FUNCTION_DECL,
    KIND_KEY,
    PLACE_KEY,
    RECORD_DECL,
    SYSTEM_ROLES,
    TYPEDEF_DECL,
    VAR_DECL,
    FileRole,
)
from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import RefusedCode, children, has_source, nodes
from leanc.rules.preprocessor import origin_lines
from leanc.rules.symbol_names import is_renamed_by_the_project

__all__ = ["AST_DUMP_FLAGS", "file_role", "is_read", "project_records", "project_unit"]

AST_DUMP_FLAGS = ("-fsyntax-only", "-Xclang", "-ast-dump=json")
ALIAS_ROOTS = ("/proc/", "/dev/")
PSEUDO_FILE_PREFIX = "<"
OUTSIDE_THE_PROJECT = SYSTEM_ROLES | {FileRole.PSEUDO}
TYPE_DECLARATIONS = frozenset({RECORD_DECL, TYPEDEF_DECL})
CODE_AND_OBJECTS = frozenset({FUNCTION_DECL, VAR_DECL})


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


def _is_in_the_project(declaration: dict, snapshot: Path) -> bool:
    return file_role(declaration[PLACE_KEY][0], snapshot, frozenset()) not in OUTSIDE_THE_PROJECT


def is_read(declaration: dict, snapshot: Path) -> bool:
    if declaration[KIND_KEY] in TYPE_DECLARATIONS or is_renamed_by_the_project(declaration):
        return True
    return _is_in_the_project(declaration, snapshot)


def project_records(unit: Unit, snapshot: Path) -> list[dict]:
    return [node for declaration in unit.declarations if _is_in_the_project(declaration, snapshot) for node in nodes(declaration) if node[KIND_KEY] == RECORD_DECL]


def project_unit(source: str, root: dict, text: str, snapshot: Path) -> Unit:
    origins = origin_lines(text)
    line_ends = [found.start() for found in re.finditer(b"\n", text.encode("utf-8"))]

    def place(node: dict) -> None:
        begin = (node.get("range") or {}).get("begin") or {}
        offset = begin.get("expansionLoc", begin).get("offset")
        if offset is not None:
            index = bisect_left(line_ends, offset)
            origin = origins[index]
            node[PLACE_KEY] = (source, index + 1) if origin is None else (origin.file, origin.line)

    declarations = []
    for declaration in children(root):
        for node in (declaration, *children(declaration)):
            place(node)
        if PLACE_KEY not in declaration and declaration[KIND_KEY] in CODE_AND_OBJECTS and has_source(declaration):
            raise RefusedCode(f"clang's syntax tree gives no readable place for {declaration.get('name')}")
        if PLACE_KEY in declaration and is_read(declaration, snapshot):
            declarations.append(declaration)
            for node in nodes(declaration):
                place(node)
    return Unit(source, declarations)
