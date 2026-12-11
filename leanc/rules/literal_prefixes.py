from __future__ import annotations

import re
from collections.abc import Iterable

from leanc.foundation.models import PolicyViolation
from leanc.lang.c_lexer import CSource
from leanc.rules.findings import Finding, to_violations, violation
from leanc.rules.preprocessor import AFTER_EXPANSION, expanded_view, origin_lines
from leanc.specs.model import GCC_PREPROCESSED_GATES, Spec

__all__ = [
    "DIVERGENCE_CONSEQUENCE",
    "ENCODING_PREFIX_RULE",
    "IN_VERIFIED_TEXT",
    "encoding_prefix_findings",
    "expanded_prefix_violations",
    "gcc_preprocessed",
    "verified_text_prefix_violations",
]

ENCODING_PREFIX_RULE = "TOOL_DIVERGENCE"
DIVERGENCE_CONSEQUENCE = "make clang, the sanitizer build and CBMC see different code"
IN_VERIFIED_TEXT = " in the text CBMC compiles"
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


def gcc_preprocessed(spec: Spec) -> bool:
    return not GCC_PREPROCESSED_GATES.isdisjoint(spec.gates)


def expanded_prefix_violations(rels: Iterable[str], pp_output: str) -> list[PolicyViolation]:
    return [found for rel in rels for found in _view_violations(rel, AFTER_EXPANSION, *expanded_view(rel, pp_output))]


def verified_text_prefix_violations(pp_output: str) -> list[PolicyViolation]:
    src = CSource(pp_output)
    origins = origin_lines(pp_output)
    found: list[PolicyViolation] = []
    for finding in encoding_prefix_findings(src, IN_VERIFIED_TEXT):
        origin = origins[src.line_of(finding.offset) - 1]
        file, line = (origin.file, origin.line) if origin is not None else (None, None)
        found.append(violation(finding.rule, finding.message, file, line))
    return found
