from __future__ import annotations

import re

from leanc.rules.c_text import group_spans, without_groups
from leanc.rules.clang_tree import RefusedCode, has_source, nodes, shortened, source_offset, with_shown_code

__all__ = ["CODE_IN_A_SIZE", "VARIABLE_SIZE_RE", "refuse_code_in_array_sizes", "variable_size_in"]

SIZE_START = "["
CODE_IN_A_SIZE = (
    "the size of a variable-length array in the type `{type}` holds a cast, a call, an assignment or a compound literal, which clang's "
    "syntax tree does not show there; compute the size in a variable first"
)
_TYPEOF_AN_EXPRESSION_RE = re.compile(r"typeof(?= \()")
VARIABLE_SIZE_RE = re.compile(r"\[(?!\d*\])")
_CAST = r"(?<!\*)\)\(|\)[\w$&*~!+\-\"']"
_CALL = r"(?<![\w$])(?!(?:sizeof|_Alignof|__alignof|__alignof__)\()[\w$]+\(|\]\("
_ASSIGNMENT = r"(?<![=!<>])=(?!=)|<<=|>>="
_CODE_RE = re.compile(rf"\{{|{_CAST}|{_CALL}|{_ASSIGNMENT}")


def variable_size_in(described: dict) -> str:
    spelled = with_shown_code(described.get("desugaredQualType") or described.get("qualType") or "")
    if SIZE_START not in spelled:
        return ""
    shown = without_groups(spelled, group_spans(spelled, _TYPEOF_AN_EXPRESSION_RE, []))
    size = VARIABLE_SIZE_RE.search(shown)
    return shown[size.end() :] if size else ""


def refuse_code_in_array_sizes(root: dict) -> None:
    for node in nodes(root):
        for described in (node.get("type") or {}, node.get("argType") or {}):
            if _CODE_RE.search(variable_size_in(described)):
                spelled = with_shown_code(described.get("desugaredQualType") or described["qualType"])
                raise RefusedCode(CODE_IN_A_SIZE.format(type=shortened(spelled)), source_offset(node) if has_source(node) else None)
