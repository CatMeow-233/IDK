from __future__ import annotations

import re

from leanc.rules.c_text import group_spans, without_groups
from leanc.rules.clang_tree import RefusedCode, has_source, nodes, shortened, source_offset, spelled_type

__all__ = ["CODE_IN_A_SIZE", "refuse_code_in_array_sizes"]

CODE_IN_A_SIZE = (
    "the size of a variable-length array in the type `{type}` holds a cast, a call, an assignment or a compound literal, which clang's "
    "syntax tree does not show there; compute the size in a variable first"
)
_TYPEOF_AN_EXPRESSION_RE = re.compile(r"typeof(?= \()")
_VARIABLE_SIZE_RE = re.compile(r"\[(?!\d*\])")
_CAST = r"\)[\w$(&*~!+\-\"']"
_CALL = r"(?<![\w$])(?!(?:sizeof|_Alignof|__alignof|__alignof__)\()[\w$]+\("
_ASSIGNMENT = r"(?<![=!<>])=(?!=)|<<=|>>="
_CODE_RE = re.compile(rf"\{{|{_CAST}|{_CALL}|{_ASSIGNMENT}")


def _holds_code(spelled: str) -> bool:
    shown = without_groups(spelled, group_spans(spelled, _TYPEOF_AN_EXPRESSION_RE, []))
    size = _VARIABLE_SIZE_RE.search(shown)
    return size is not None and _CODE_RE.search(shown, size.end()) is not None


def refuse_code_in_array_sizes(root: dict) -> None:
    for node in nodes(root):
        for spelled in (spelled_type(node.get("type")), spelled_type(node.get("argType"))):
            if _holds_code(spelled):
                raise RefusedCode(CODE_IN_A_SIZE.format(type=shortened(spelled)), source_offset(node) if has_source(node) else None)
