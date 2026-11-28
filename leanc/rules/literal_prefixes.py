from __future__ import annotations

import re
from collections.abc import Iterable

from leanc.foundation.models import PolicyViolation
from leanc.lang.c_lexer import CSource
from leanc.rules.findings import Finding, to_violations
from leanc.rules.preprocessor import AFTER_EXPANSION, entered_files, expanded_view

__all__ = [
    "DIVERGENCE_CONSEQUENCE",
    "ENCODING_PREFIX_RULE",
    "IN_PROTECTED_FILE",
    "encoding_prefix_findings",
    "expanded_prefix_violations",
    "protected_file_violations",
    "verified_text_prefix_violations",
]

ENCODING_PREFIX_RULE = "TOOL_DIVERGENCE"
DIVERGENCE_CONSEQUENCE = "make clang, the sanitizer build and CBMC see different code"
IN_PROTECTED_FILE = " in a protected file"
_ENCODING_PREFIX_RE = re.compile(r"(?<!\w)(?:u8|u|U|L)(?=[\"'])")
_ENCODING_PREFIX_MEANING = (
    "an encoding-prefixed literal, which CBMC decodes differently from clang (non-ASCII source bytes, u8 escapes "
    "above 0x7f, u\"\\U...\" surrogate pairs, the type of u'c')"
)


def encoding_prefix_findings(src: CSource, where: str = "") -> list[Finding]:
    return [
        Finding(ENCODING_PREFIX_RULE, f"'{use.group()}' prefix{where} marks {_ENCODING_PREFIX_MEANING}: "
                f"{DIVERGENCE_CONSEQUENCE}", use.start())
        for use in _ENCODING_PREFIX_RE.finditer(src.code)
    ]


def _view_violations(rel: str, where: str, text: str, origin: list[int] | None = None) -> list[PolicyViolation]:
    src = CSource(text)
    return to_violations(src, rel, encoding_prefix_findings(src, where), origin)


def protected_file_violations(rel: str, text: str) -> list[PolicyViolation]:
    return _view_violations(rel, IN_PROTECTED_FILE, text)


def expanded_prefix_violations(rels: Iterable[str], pp_output: str) -> list[PolicyViolation]:
    return [found for rel in rels for found in _view_violations(rel, AFTER_EXPANSION, *expanded_view(rel, pp_output))]


def verified_text_prefix_violations(source: str, pp_output: str) -> list[PolicyViolation]:
    project = [entry.name for entry in entered_files(pp_output) if not entry.system]
    return expanded_prefix_violations(dict.fromkeys([source, *project]), pp_output)
