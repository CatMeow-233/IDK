from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from typing import NamedTuple

from leanc.lang.c_lexer import CSource, escape_invisible_characters
from leanc.rules.definitions import function_definition_sites

__all__ = ["Mutant", "MutationOperator", "source_mutants"]


class MutationOperator(str, Enum):
    COMPARISON = "comparison"
    LOGICAL = "logical"
    ARITHMETIC = "arithmetic"
    CONSTANT = "constant"
    DROPPED_BRANCH = "dropped-branch"
    FORCED_BRANCH = "forced-branch"
    ZERO_RESULT = "zero-result"
    DROPPED_CODE = "dropped-code"
    LATER_CALL = "later-call"


class _Edit(NamedTuple):
    start: int
    end: int
    operator: MutationOperator
    replacement: str


@dataclass(frozen=True)
class Mutant:
    file: str
    line: int
    column: int
    function: str
    operator: MutationOperator
    before: str
    replacement: str
    start: int
    end: int
    original: str = field(repr=False)

    @property
    def after(self) -> str:
        return _shown(self.replacement)

    @property
    def text(self) -> str:
        lost_lines = self.original.count("\n", self.start, self.end) - self.replacement.count("\n")
        return self.original[: self.start] + self.replacement + "\n" * lost_lines + self.original[self.end :]


_COMPARISONS = {"<": "<=", "<=": "<", ">": ">=", ">=": ">", "==": "!=", "!=": "=="}
_LOGICAL = {"&&": "||", "||": "&&"}
_ARITHMETIC = {"+": "-", "-": "+", "*": "+", "/": "*", "%": "/", "<<": ">>", ">>": "<<", "&": "|", "|": "&", "^": "|"}
_SWAPS = {
    **{token: (MutationOperator.COMPARISON, other) for token, other in _COMPARISONS.items()},
    **{token: (MutationOperator.LOGICAL, other) for token, other in _LOGICAL.items()},
    **{token: (MutationOperator.ARITHMETIC, other) for token, other in _ARITHMETIC.items()},
    **{f"{token}=": (MutationOperator.ARITHMETIC, f"{other}=") for token, other in _ARITHMETIC.items()},
}
_OPERATOR_TOKEN_RE = re.compile(r"->|\+\+|--|(?:<<|>>)=?|&&|\|\||[-+*/%&|^<>=!]=|[-+*/%&|^<>]")
_INTEGER_RE = re.compile(r"(?<![\w.])(?:0[xX][0-9a-fA-F]+|\d+)[uUlL]*(?![\w.])")
_BRANCH_RE = re.compile(r"(?<!\w)if\s*\(")
_RETURN_RE = re.compile(r"(?<!\w)return\b([^;{}]+);")
_DROPPABLE_RE = re.compile(r"(?<=[;{})])\s*(?!(?:return|if|for|while|switch)\b)(?=([A-Za-z_*][^;{}]*);)")
_VOID_RESULT_RE = re.compile(r"\bvoid\s*$")
_ZERO = " 0"
_LATER_CALL_FLAG = "mutant_called_before"


def _swapped_operators(code: str, start: int, end: int) -> Iterator[_Edit]:
    for token in _OPERATOR_TOKEN_RE.finditer(code, start, end):
        if token.group() in _SWAPS:
            yield _Edit(*token.span(), *_SWAPS[token.group()])


def _larger_constants(code: str, start: int, end: int) -> Iterator[_Edit]:
    for number in _INTEGER_RE.finditer(code, start, end):
        yield _Edit(*number.span(), MutationOperator.CONSTANT, f"({number.group()} + 1)")


def _fixed_branches(source: CSource, start: int, end: int) -> Iterator[_Edit]:
    for branch in _BRANCH_RE.finditer(source.code_nodirectives, start, end):
        closing = source.pairs_nodirectives.get(branch.end() - 1)
        if closing is not None:
            condition = source.text[branch.end() : closing]
            yield _Edit(branch.end(), closing, MutationOperator.DROPPED_BRANCH, f"0 && ({condition})")
            yield _Edit(branch.end(), closing, MutationOperator.FORCED_BRANCH, f"1 || ({condition})")


def _zero_results(code: str, start: int, end: int) -> Iterator[_Edit]:
    for result in _RETURN_RE.finditer(code, start, end):
        if result.group(1).strip() != _ZERO.strip():
            yield _Edit(*result.span(1), MutationOperator.ZERO_RESULT, _ZERO)


def _dropped_code(code: str, start: int, end: int) -> Iterator[_Edit]:
    for statement in _DROPPABLE_RE.finditer(code, start, end):
        text = statement.group(1)
        if text.count("(") == text.count(")"):
            yield _Edit(*statement.span(1), MutationOperator.DROPPED_CODE, "")


def _early_return_from_later_calls(code: str, name_offset: int, body_start: int) -> _Edit:
    result = "" if _VOID_RESULT_RE.search(code, 0, name_offset) else _ZERO
    inserted = f" static unsigned char {_LATER_CALL_FLAG}; if ({_LATER_CALL_FLAG}) {{ return{result}; }} {_LATER_CALL_FLAG} = 1;"
    return _Edit(body_start, body_start, MutationOperator.LATER_CALL, inserted)


def _shown(text: str) -> str:
    return escape_invisible_characters(" ".join(text.split()))


def _mutant(file: str, source: CSource, function: str, edit: _Edit) -> Mutant:
    start = source.raw_offset(edit.start)
    return Mutant(
        file=file,
        line=source.line_of(edit.start),
        column=start - source.raw.rfind("\n", 0, start),
        function=function,
        operator=edit.operator,
        before=_shown(source.nocomment[edit.start : edit.end]),
        replacement=edit.replacement,
        start=start,
        end=source.raw_offset(edit.end),
        original=source.raw,
    )


def source_mutants(file: str, raw: str) -> list[Mutant]:
    source = CSource(raw)
    code, pairs = source.code_nodirectives, source.pairs_nodirectives
    mutants: list[Mutant] = []
    for site in function_definition_sites(source):
        start, end = site.body_open + 1, pairs.get(site.body_open, len(code))
        edits = (
            _early_return_from_later_calls(code, site.offset, start),
            *_swapped_operators(code, start, end),
            *_larger_constants(code, start, end),
            *_fixed_branches(source, start, end),
            *_zero_results(code, start, end),
            *_dropped_code(code, start, end),
        )
        mutants += [_mutant(file, source, site.name, edit) for edit in edits]
    return mutants
