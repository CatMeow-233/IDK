from __future__ import annotations

import bisect
import re
from collections.abc import Callable, Iterable
from typing import NamedTuple

from leanc.lang.c_lexer import CSource
from leanc.rules.c_text import (
    ATTRIBUTE_HEAD_RE,
    FLOAT_CONSTANT,
    LITERAL,
    LITERAL_RE,
    UNREADABLE_LIST,
    WORD_RE,
    LineSpan,
    WordUse,
    blanked,
    group_spans,
    has_uncertain_literal_ends,
    is_directive,
    lines_where,
    names_declared_with,
    without_certain_literals,
    without_directives,
)
from leanc.rules.extended_floats import extended_float_uses, mentions_an_extended_float
from leanc.rules.findings import Finding
from leanc.rules.literal_escapes import escape_uses
from leanc.rules.preprocessor import SYSTEM_HEADER_FLAG, Origin, flagged_linemarker, linemarker, origin_lines
from leanc.rules.typeof_operands import typeof_uses

__all__ = [
    "CBMC_COMPUTED_FUNCTIONS",
    "CLANG_DROPPED_WORDS",
    "DEDUCED_TYPE_WORD",
    "DIVERGENT_TYPE_WORDS",
    "FOLDING_BUILTINS",
    "FRONT_END_WORD_RULE",
    "HIDDEN_CALL_ATTRIBUTES",
    "MODE_ATTRIBUTES",
    "RANGE_MARK",
    "SIGNATURE_WORD",
    "TARGET_ATTRIBUTES",
    "TYPE_CHANGING_ATTRIBUTES",
    "TYPE_SELECTION_WORDS",
    "WordSite",
    "editable_word_findings",
    "verified_text_word_sites",
]

FRONT_END_WORD_RULE = "TOOL_DIVERGENCE"
CLANG_DROPPED_WORDS = frozenset(
    {
        "_Nonnull",
        "_Null_unspecified",
        "_Nullable",
        "_Nullable_result",
        "__arm_streaming",
        "__arm_streaming_compatible",
        "__module_private__",
        "__pascal",
        "__regcall",
    }
)
DIVERGENT_TYPE_WORDS = frozenset(
    {
        "_Decimal128",
        "_Decimal32",
        "_Decimal64",
        "_Float128x",
        "_Float16",
        "_Float32x",
        "_Float64x",
        "__bf16",
        "__float80",
    }
)
TYPE_SELECTION_WORDS = frozenset({"_Generic", "__builtin_classify_type", "__builtin_types_compatible_p"})
FOLDING_BUILTINS = frozenset({"__builtin_constant_p", "__builtin_object_size"})
CBMC_COMPUTED_FUNCTIONS = frozenset({"__lzcnt", "__lzcnt16", "__lzcnt64", "__popcnt", "__popcnt16", "__popcnt64"})
SIGNATURE_WORD = "__PRETTY_FUNCTION__"
RANGE_MARK = "..."
DEDUCED_TYPE_WORD = "__auto_type"
TYPE_CHANGING_ATTRIBUTES = frozenset({"address_space", "ext_vector_type", "matrix_type", "ms_struct"})
MODE_ATTRIBUTES = frozenset({"mode"})
HIDDEN_CALL_ATTRIBUTES = frozenset({"cleanup"})
TARGET_ATTRIBUTES = frozenset({"cpu_dispatch", "cpu_specific", "target", "target_clones"})

DIVERGENT_BUILTIN = r"(?<![\w$])__builtin_\w*f16\w*(?![\w$])"
DIVERGENT_SUFFIXES = "[fF](?:16|32x|64x)|[wW]|[dD][fFdDlL]"

DROPPED_WORD = "a word clang drops and CBMC reads as a name"
DIVERGENT_TYPE = "a type CBMC gives another size, precision or promotion than clang"
DECLARED_WITH_A_DIVERGENT_TYPE = "declared by a system header with a type CBMC computes differently from clang"
TYPE_SELECTION = "a construct that selects or judges types, which CBMC does differently from clang"
FOLDED_VALUE = "a built-in function that tells what the tool can compute, which is not the same for clang and CBMC"
COMPUTED_CALL = "a function name CBMC computes itself, whatever body the program gives it"
SIGNATURE_TEXT = "the function's signature for clang and only its name for CBMC, so its size and text differ"
DEDUCED_TYPE = "a word that deduces a type: an array for CBMC where clang takes the pointer its initialiser converts to"
RANGE_DESIGNATOR = "the range of an array designator, of which CBMC sets only the first element"
IGNORED_PRAGMA = (
    "a pragma clang applies to floating-point operations or to whole functions, with macros expanded in some operands, and CBMC ignores"
)
IGNORED_ATTRIBUTE = "an attribute clang applies and CBMC ignores, at least in some spellings"
UNBALANCED_LITERAL = (
    "a literal with unbalanced parentheses in an attribute, where CBMC counts parentheses without regard to quotes "
    "and so ends the attribute at another place than clang"
)
WAY_OUT = "write the code without it"
MAX_SHOWN_LITERAL = 40

_ASSERT_FAILURE_RE = re.compile(
    rf"(?<![\w$])__assert_fail\s*\(\s*(?:{LITERAL})\s*,\s*(?:{LITERAL})\s*,\s*\d+\s*,\s*__extension__\s+"
    rf"{SIGNATURE_WORD}\s*\)"
)
_DIRECTIVE_OR_CASE_LABEL_RE = re.compile(r"^[^\S\n]*#[^\n]*|(?<![\w$])case(?![\w$])[^{}:;]*", re.MULTILINE)


class WordSite(NamedTuple):
    message: str
    origin: Origin | None


class _WordRule(NamedTuple):
    pattern: re.Pattern[str]
    what: str
    accepted_use: re.Pattern[str] | None = None


class _UnitText(NamedTuple):
    project: str
    origins: list[Origin | None]
    system: str


def _whole_words(words: Iterable[str]) -> str:
    return rf"(?<![\w$])(?:{'|'.join(sorted(words))})(?![\w$])"


def _attribute_names(names: Iterable[str]) -> re.Pattern[str]:
    return re.compile(_whole_words(spelling for name in names for spelling in (name, f"__{name}__")))


_DIVERGENT_TYPE_RE = re.compile(_whole_words(DIVERGENT_TYPE_WORDS))
_WORD_RULES = (
    _WordRule(re.compile(_whole_words(CLANG_DROPPED_WORDS)), DROPPED_WORD),
    _WordRule(_DIVERGENT_TYPE_RE, DIVERGENT_TYPE),
    _WordRule(re.compile(DIVERGENT_BUILTIN), DIVERGENT_TYPE),
    _WordRule(re.compile(rf"{FLOAT_CONSTANT}(?:{DIVERGENT_SUFFIXES})(?![\w.])"), DIVERGENT_TYPE),
    _WordRule(re.compile(_whole_words({SIGNATURE_WORD})), SIGNATURE_TEXT, _ASSERT_FAILURE_RE),
    _WordRule(re.compile(rf"{re.escape(RANGE_MARK)}(?!\s*\))"), RANGE_DESIGNATOR, _DIRECTIVE_OR_CASE_LABEL_RE),
    _WordRule(re.compile(_whole_words({DEDUCED_TYPE_WORD})), DEDUCED_TYPE),
)
_VERIFIED_RULES = (
    *_WORD_RULES,
    _WordRule(re.compile(_whole_words(TYPE_SELECTION_WORDS)), TYPE_SELECTION),
    _WordRule(re.compile(_whole_words(FOLDING_BUILTINS)), FOLDED_VALUE),
    _WordRule(re.compile(_whole_words(CBMC_COMPUTED_FUNCTIONS)), COMPUTED_CALL),
    _WordRule(re.compile(r"#\s*pragma\s+(?:clang\s+(?:attribute|fp)|STDC\s+FENV_ROUND)\b"), IGNORED_PRAGMA),
)
_EDITABLE_ATTRIBUTES_RE = _attribute_names(TYPE_CHANGING_ATTRIBUTES)
_VERIFIED_ATTRIBUTES_RE = _attribute_names(
    TYPE_CHANGING_ATTRIBUTES | MODE_ATTRIBUTES | HIDDEN_CALL_ATTRIBUTES | TARGET_ATTRIBUTES
)


def _finding(word: str, what: str, offset: int, where: str) -> Finding:
    return Finding(FRONT_END_WORD_RULE, f"'{word}'{where} is {what}; {WAY_OUT}", offset)


def _word_findings(text: str, rules: Iterable[_WordRule], where: str) -> list[Finding]:
    found: list[Finding] = []
    for rule in rules:
        searched = text if rule.accepted_use is None else rule.accepted_use.sub(blanked, text)
        found += [_finding(use.group(), rule.what, use.start(), where) for use in rule.pattern.finditer(searched)]
    return found


def _parentheses_balance(literal: str) -> bool:
    depth = 0
    for char in literal:
        depth += (char == "(") - (char == ")")
        if depth < 0:
            return False
    return depth == 0


def _attribute_findings(
    code: str, with_literals: str, unreadable: list[LineSpan], names: re.Pattern[str], where: str
) -> list[Finding]:
    found: list[Finding] = []
    for head, end in group_spans(code, ATTRIBUTE_HEAD_RE, unreadable):
        if end is None:
            found.append(_finding(head.group(), UNREADABLE_LIST, head.start(), where))
            continue
        found += [
            _finding(literal.group()[:MAX_SHOWN_LITERAL], UNBALANCED_LITERAL, head.end() + literal.start(), where)
            for literal in LITERAL_RE.finditer(with_literals[head.end() : end])
            if not _parentheses_balance(literal.group())
        ]
        found += [
            _finding(name.group(), IGNORED_ATTRIBUTE, head.end() + name.start(), where)
            for name in names.finditer(code[head.end() : end])
        ]
    return found


def _use_findings(uses: Iterable[WordUse], where: str) -> list[Finding]:
    return [_finding(use.word, use.what, use.offset, where) for use in uses]


def _uses_a_divergent_type(declaration: str) -> bool:
    return _DIVERGENT_TYPE_RE.search(declaration) is not None or mentions_an_extended_float(declaration)


def _declared_name_findings(code: str, system_text: str, where: str) -> list[Finding]:
    names = names_declared_with(system_text, _uses_a_divergent_type)
    uses = [use for use in WORD_RE.finditer(code) if use.group() in names]
    return [_finding(use.group(), DECLARED_WITH_A_DIVERGENT_TYPE, use.start(), where) for use in uses]


def _is_system_marker(line: str) -> bool:
    marker = flagged_linemarker(line)
    return marker is not None and SYSTEM_HEADER_FLAG in marker.flags


def _unit_text(preprocessed: str, in_project: Callable[[str], bool]) -> _UnitText:
    project: list[str] = []
    origins: list[Origin | None] = []
    system: list[str] = []
    in_system_header = False
    for line, origin in zip(preprocessed.split("\n"), origin_lines(preprocessed)):
        marker = linemarker(line)
        if marker is not None:
            in_system_header = _is_system_marker(line) and not in_project(marker.file)
        name_reads_as_code = marker is not None and not _parentheses_balance(line)
        if name_reads_as_code or (marker is None and not in_system_header):
            project.append(line)
            origins.append(origin)
        elif not is_directive(line):
            system.append(line)
    return _UnitText("\n".join(project), origins, "\n".join(system))


def _is_unreadable_in_an_attribute(line: str) -> bool:
    return is_directive(line) or has_uncertain_literal_ends(line)


def editable_word_findings(src: CSource, where: str = "", preprocessed: str = "") -> list[Finding]:
    system_text = _unit_text(preprocessed, lambda file: False).system
    uncertain = lines_where(src.code, has_uncertain_literal_ends)
    return [
        *_word_findings(src.code, _WORD_RULES, where),
        *_declared_name_findings(src.code, system_text, where),
        *_attribute_findings(src.code, src.nocomment, uncertain, _EDITABLE_ATTRIBUTES_RE, where),
        *_use_findings(extended_float_uses(src.code, uncertain), where),
        *_use_findings(typeof_uses(src.code, uncertain), where),
        *_use_findings(escape_uses(src.nocomment), where),
    ]


def verified_text_word_sites(
    verified_text: str, in_project: Callable[[str], bool], *, char_is_unsigned: bool = False
) -> list[WordSite]:
    text, origins, system_text = _unit_text(verified_text, in_project)
    code = without_certain_literals(text)
    unreadable = lines_where(text, _is_unreadable_in_an_attribute)
    found = [
        *_word_findings(code, _VERIFIED_RULES, ""),
        *_declared_name_findings(code, system_text, ""),
        *_attribute_findings(code, text, unreadable, _VERIFIED_ATTRIBUTES_RE, ""),
        *_use_findings(extended_float_uses(without_directives(code), unreadable), ""),
        *_use_findings(typeof_uses(code, unreadable), ""),
        *_use_findings(escape_uses(text, char_is_unsigned=char_is_unsigned), ""),
    ]
    line_ends = [line_end.start() for line_end in re.finditer("\n", text)]
    return list(
        dict.fromkeys(
            WordSite(finding.message, origins[bisect.bisect_left(line_ends, finding.offset)])
            for finding in sorted(found, key=lambda item: item.offset)
        )
    )
