from __future__ import annotations

from collections.abc import Iterator, Sequence
from itertools import pairwise

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, VAR_DECL
from leanc.rules.clang_nodes import ARRAY_DECAY, CALL, REFERENCE, inner, is_automatic, nodes, taken_addresses, variables
from leanc.rules.clang_tree import CASTS, PARENTHESES, Wrap, source_offset
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, DECLARATION, GOTO, LABEL, statement_end
from leanc.rules.skipped_declarations import CASES

__all__ = ["BLOCK", "LABELS", "blocks_of_skipped_variables"]

BLOCK, LABELS = ("{ ", " }"), CASES | {LABEL}


def _labels_of(statement: dict) -> Iterator[dict]:
    while statement["kind"] in LABELS:
        yield statement
        statement = inner(statement)[-1]


def _behind_its_labels(statement: dict) -> dict:
    return next((inner(label)[-1] for label in reversed(list(_labels_of(statement)))), statement)


def _skipped_ranges(statements: Sequence[dict]) -> Iterator[tuple[int, int]]:
    cases = [at for at, statement in enumerate(statements) if any(label["kind"] in CASES for label in _labels_of(statement))]
    yield from pairwise(cases)
    jumps = [{node["targetLabelDeclId"] for node in nodes(statement) if node["kind"] == GOTO} for statement in statements]
    for at, statement in enumerate(statements):
        named = {label["declId"] for label in _labels_of(statement) if label["kind"] == LABEL}
        first = next((source for source, targets in enumerate(jumps[:at]) if targets & named), None)
        if first is not None:
            yield first + 1, at


def _handed_to_calls(function: dict) -> set[int]:
    handed: set[int] = set()
    for call in (node for node in nodes(function) if node["kind"] == CALL):
        for argument in inner(call)[1:]:
            while argument["kind"] in (PARENTHESES, *CASTS) and argument.get("castKind") != ARRAY_DECAY:
                [argument] = inner(argument)
            handed.add(id(argument))
    return handed


def _kept_variables(function: dict) -> set[str]:
    handed = _handed_to_calls(function)
    return {declared["id"] for taken in taken_addresses(function) if id(taken) not in handed for declared in variables(inner(taken)[0])}


def _is_needed_behind(declaration: dict, behind: Sequence[dict], kept: set[str]) -> bool:
    names = {variable["id"] for variable in inner(declaration)}
    is_plain = all(variable["kind"] == VAR_DECL for variable in inner(declaration))
    used = (node["referencedDecl"]["id"] for statement in behind for node in nodes(statement) if node["kind"] == REFERENCE)
    return not is_plain or not names.isdisjoint(kept) or not names.isdisjoint(used)


def _block(statements: Sequence[dict], begin: int, end: int, kept: set[str]) -> tuple[dict, dict] | None:
    skipped = [_behind_its_labels(statement) for statement in statements[begin:end]]
    declared = [statement for statement in skipped if statement["kind"] == DECLARATION]
    if not any(is_automatic(variable) for statement in declared for variable in inner(statement) if variable["kind"] == VAR_DECL):
        return None
    keeps_a_literal = any(node["kind"] == COMPOUND_LITERAL for statement in skipped for node in nodes(statement))
    if keeps_a_literal or any(_is_needed_behind(statement, statements[end:], kept) for statement in declared):
        return None
    return declared[0], statements[end - 1]


def blocks_of_skipped_variables(function: dict, data: bytes) -> Iterator[Wrap]:
    code = list(nodes(function))
    places = {node["declId"]: source_offset(node) for node in code if node["kind"] == LABEL}
    if any(places[node["targetLabelDeclId"]] < source_offset(node) for node in code if node["kind"] == GOTO):
        return
    kept = _kept_variables(function)
    for statements in (inner(node) for node in code if node["kind"] == FUNCTION_BODY_KIND):
        found = [_block(statements, begin, end, kept) for begin, end in _skipped_ranges(statements) if begin < end]
        blocks = sorted({(source_offset(first), statement_end(last, data)) for first, last in filter(None, found)}, key=lambda place: place[0] - place[1])
        chosen: list[tuple[int, int]] = []
        for begin, end in blocks:
            if all(end <= other or other_end <= begin or (other <= begin and end <= other_end) for other, other_end in chosen):
                chosen.append((begin, end))
                yield Wrap(begin, end, *BLOCK)
