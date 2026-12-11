from __future__ import annotations

from dataclasses import dataclass

from leanc.lang.c_lexer import CSource
from leanc.rules.c_rules import lexical_divergence_findings
from leanc.rules.preprocessor import C23_CONDITIONAL_DIRECTIVES, parse_directives, sets_line_markers

__all__ = ["STRUCTURAL_TRIGRAPHS", "TRIGRAPH_HASH", "UnitTextFacts", "unit_text_facts"]

TRIGRAPH_HASH = "??="
TRIGRAPH_BACKSLASH = "??/"
STRUCTURAL_TRIGRAPHS = (TRIGRAPH_HASH, TRIGRAPH_BACKSLASH)
TRIGRAPH_RULE = "TRIGRAPH"


@dataclass(frozen=True)
class UnitTextFacts:
    sets_line_markers: bool
    c23_conditional: bool
    lexically_divergent: bool


def unit_text_facts(text: str) -> UnitTextFacts:
    src = CSource(text)
    directives = parse_directives(src.code)
    return UnitTextFacts(
        sets_line_markers=TRIGRAPH_HASH in text or any(sets_line_markers(directive) for directive in directives),
        c23_conditional=any(directive.name in C23_CONDITIONAL_DIRECTIVES for directive in directives),
        lexically_divergent=any(trigraph in text for trigraph in STRUCTURAL_TRIGRAPHS)
        or any(finding.rule != TRIGRAPH_RULE for finding in lexical_divergence_findings(src, False)),
    )
