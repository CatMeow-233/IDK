from __future__ import annotations

import re
from typing import Any

from leanc.backends.counterexample.json_fields import UNNAMED_MEMBER
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.parameter_copies import GIVEN_PREFIX
from leanc.rules.pointer_differences import HIGH, LOW
from leanc.rules.union_arrays import START_OF_A_STRUCT

INTERNAL_NAME_PREFIXES = (
    "return_value_",
    "__CPROVER",
    "tmp_",
    "__VERIFIER",
    "goto_symex",
    "symex",
    "__builtin",
    INSERTED_PREFIX,
)
RESERVED_IDENTIFIER_PREFIX = "__"
INTERNAL_NAME_MARKERS = ("$", "#", f".{INSERTED_PREFIX}")
HIDDEN_EXPRESSION, POINTER_DIFFERENCE = "(...)", "a pointer difference"
INTERNAL_FUNCTION_PREFIXES = ("__CPROVER", "__VERIFIER")
SCOPE_SEPARATOR = "::"
CPROVER_TYPE_ALIASES = (
    ("__CPROVER_size_t", "size_t"),
    ("__CPROVER_ssize_t", "ssize_t"),
    ("__CPROVER_bool", "bool"),
)

_DECORATION_RE = re.compile(r"(?:![0-9]+@[0-9]+|#[0-9]+|\$object)")
_UNNAMED_MEMBER_RE = re.compile(rf"\.{re.escape(UNNAMED_MEMBER)}\d+")
_UNNAMED_MEMBERS_RE = re.compile(rf"(?:{_UNNAMED_MEMBER_RE.pattern})+(?=\.(?!\$|{INSERTED_PREFIX}))")
_WHOLE_UNNAMED_UNION_RE = re.compile(r"byte_extract_little_endian\(((?:[^()]|\([^()]*\))*), 0l, (?:(?:const|volatile) )*union\)")
_SUFFIXED_INDEX_RE = re.compile(r"\[(-?\d+)[uUlL]*\]")
_CHECKED_EXPRESSION_RE = re.compile(rf"(?<![\w$])(?:tmp_statement_expression(?:\$\d+)?|{INSERTED_PREFIX}\w+)")
_NAME_BESIDE_ANOTHER_RE = re.compile(r"(?<![\w$])\w+(?:\$\$\d+)+\$\$(?=\w)")
_POINTER_DIFFERENCE_RE = re.compile(rf"\b(?:{HIGH} - {LOW}|{HIGH}|{LOW})\b")
_BASE_NAME_END_RE = re.compile(r"[\[.]")


def _without_unnamed_members(text: str) -> str:
    return _UNNAMED_MEMBERS_RE.sub("", text)


def strip_decorations(text: str) -> str:
    return _without_unnamed_members(_DECORATION_RE.sub("", text))


def clean_name(name: str | None) -> str:
    if not name:
        return ""
    cleaned = strip_decorations(str(name))
    if SCOPE_SEPARATOR in cleaned and "[" not in cleaned and "." not in cleaned:
        cleaned = cleaned.split(SCOPE_SEPARATOR)[-1]
    cleaned = cleaned.removeprefix(GIVEN_PREFIX)
    return _SUFFIXED_INDEX_RE.sub(r"[\1]", cleaned)


def without_inserted_names(description: str) -> str:
    whole = None
    while whole != description:
        whole, description = description, _WHOLE_UNNAMED_UNION_RE.sub(r"\1", description)
    description = _UNNAMED_MEMBER_RE.sub("", _NAME_BESIDE_ANOTHER_RE.sub("", description)).replace(START_OF_A_STRUCT, "")
    return _CHECKED_EXPRESSION_RE.sub(HIDDEN_EXPRESSION, _POINTER_DIFFERENCE_RE.sub(POINTER_DIFFERENCE, description))


def is_internal_name(name: str | None) -> bool:
    if not name:
        return True
    text = _without_unnamed_members(str(name))
    if any(marker in text for marker in INTERNAL_NAME_MARKERS):
        return True
    base = _BASE_NAME_END_RE.split(text, maxsplit=1)[0].split(SCOPE_SEPARATOR)[-1]
    return not base or base.startswith((*INTERNAL_NAME_PREFIXES, RESERVED_IDENTIFIER_PREFIX))


def is_internal_function(function_id: str | None) -> bool:
    return not function_id or function_id.startswith(INTERNAL_FUNCTION_PREFIXES)


def clean_type(type_name: Any) -> str | None:
    if not isinstance(type_name, str) or not type_name:
        return None
    cleaned = type_name
    for cprover_name, c_name in CPROVER_TYPE_ALIASES:
        cleaned = cleaned.replace(cprover_name, c_name)
    return cleaned
