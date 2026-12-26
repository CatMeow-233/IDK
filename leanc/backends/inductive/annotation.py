from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace

from leanc.lang.c_expr import Clause, ObjectUpto, ObjectWhole, names_in, used_pointers
from leanc.lang.c_lexer import CSource
from leanc.rules.loop_contracts import LoopContract
from leanc.rules.loop_sites import (
    FunctionEntry,
    Insertion,
    MatchedLoop,
    annotate,
    contract_insertion,
    function_entries,
    function_probe_insertion,
    function_probe_label,
    jump_insertions,
    loop_probe_insertion,
    loop_probe_label,
    loop_sites,
)
from leanc.rules.named_arrays import variables_set_inside
from leanc.rules.pointer_uses import NO_KNOWN_PLACE, known_place, not_null

FOR = "for"
FIRST_CLAUSE_RE = re.compile(r"[^;]*")
NAME_RE = re.compile(r"\w+")


@dataclass(frozen=True)
class EditableUnit:
    index: int
    rel: str
    pp: str
    source: str


@dataclass(frozen=True)
class ContractMatch:
    matched: tuple[MatchedLoop, ...] = ()
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClaimedEntries:
    entries: tuple[FunctionEntry, ...] = ()
    problems: tuple[str, ...] = ()


def match_contracts(units: Sequence[EditableUnit], contracts: Sequence[LoopContract]) -> ContractMatch:
    matched: list[MatchedLoop] = []
    problems: list[str] = []
    for unit in units:
        found = loop_sites(unit.rel, unit.pp, unit.source, contracts)
        matched += found.matched
        problems += [problem.describe() for problem in found.problems]
    located = {(item.contract.file, item.contract.line) for item in matched}
    for contract in contracts:
        reported = any(problem.startswith(f"{contract.location}:") for problem in problems)
        if (contract.file, contract.line) not in located and not reported:
            problems.append(f"{contract.location}: no editable translation unit holds this loop")
    return ContractMatch(tuple(matched), tuple(problems))


def claimed_entries(units: Sequence[EditableUnit], claimed: Sequence[str]) -> ClaimedEntries:
    entries: list[FunctionEntry] = []
    problems: list[str] = []
    for unit in units:
        found = function_entries(unit.rel, unit.pp, claimed)
        entries += found.entries
        problems += [problem.describe() for problem in found.problems]
    for name in claimed:
        definitions = [entry for entry in entries if entry.name == name]
        if len(definitions) != 1:
            where = ", ".join(f"{entry.file}:{entry.line}" for entry in definitions) or "none"
            problems.append(
                f"claimed function {name} must have exactly one definition in the editable sources, found "
                f"{len(definitions)} ({where})"
            )
    return ClaimedEntries(tuple(entries), tuple(problems))


def _in_unit(unit: EditableUnit, matched: Sequence[MatchedLoop]) -> list[MatchedLoop]:
    return [item for item in matched if item.site.file == unit.rel]


def _clauses(contract: LoopContract) -> tuple[Clause, ...]:
    return (*contract.assigns, *contract.invariant, contract.decreases)


def _set_by_the_loop(unit: EditableUnit, item: MatchedLoop) -> list[str]:
    return NAME_RE.findall(FIRST_CLAUSE_RE.match(unit.pp, item.site.start).group()) if item.site.keyword == FOR else []


def _checks_before(unit: EditableUnit, item: MatchedLoop) -> dict[str, None]:
    pointers = [pointer for clause in _clauses(item.contract) for pointer in used_pointers(clause)]
    kept = [pointer.render() for pointer in pointers if names_in(pointer).isdisjoint(_set_by_the_loop(unit, item))]
    return dict.fromkeys(map(not_null, kept))


def _place_checks_before(unit: EditableUnit, item: MatchedLoop) -> dict[str, None]:
    ranges = [target.pointer for target in item.contract.assigns if isinstance(target, (ObjectUpto, ObjectWhole))]
    pointers = [*(pointer for clause in _clauses(item.contract) for pointer in used_pointers(clause)), *ranges]
    moved = {*_set_by_the_loop(unit, item), *(target.render() for target in item.contract.assigns)}
    are_kept = [names_in(pointer).isdisjoint(moved) and pointer.render() not in moved for pointer in pointers]
    return dict.fromkeys(known_place(pointer.render()) if is_kept else NO_KNOWN_PLACE for pointer, is_kept in zip(pointers, are_kept))


def with_clause_pointers_checked(
    unit: EditableUnit, matched: Sequence[MatchedLoop], *, copies_pointer_bytes: bool = False
) -> EditableUnit:
    blocks = CSource(unit.pp).pairs_nodirectives
    texts: dict[int, str] = defaultdict(str)
    for item in _in_unit(unit, matched):
        texts[blocks[item.site.body_open] + 1] += " }"
    for item in _in_unit(unit, matched):
        places = _place_checks_before(unit, item) if copies_pointer_bytes else {}
        texts[item.site.start] += "{ " + "".join([*_checks_before(unit, item), *places])
    return replace(unit, pp=annotate(unit.pp, [Insertion(offset, text) for offset, text in texts.items()]))


def _contract_insertions(unit: EditableUnit, loops: Sequence[MatchedLoop]) -> list[Insertion]:
    blocks = CSource(unit.pp).pairs_nodirectives
    bodies = [unit.pp[item.site.body_open : blocks[item.site.body_open]] for item in loops]
    return [contract_insertion(item, variables_set_inside(body)) for item, body in zip(loops, bodies)]


def verify_text(unit: EditableUnit, matched: Sequence[MatchedLoop], entries: Sequence[Insertion] = ()) -> str:
    loops = _in_unit(unit, matched)
    return annotate(unit.pp, [*_contract_insertions(unit, loops), *jump_insertions(unit.pp, loops), *entries])


def vacuity_text(unit: EditableUnit, matched: Sequence[MatchedLoop], entries: Sequence[FunctionEntry]) -> str:
    loops = _in_unit(unit, matched)
    insertions: list[Insertion] = _contract_insertions(unit, loops)
    insertions += [loop_probe_insertion(item) for item in loops]
    insertions += [function_probe_insertion(entry) for entry in entries if entry.file == unit.rel]
    return annotate(unit.pp, insertions)


def loop_probe_labels(matched: Sequence[MatchedLoop]) -> list[str]:
    return [loop_probe_label(item.site.file, item.site.line) for item in matched]


def function_probe_labels(claimed: Sequence[str]) -> list[str]:
    return [function_probe_label(name) for name in claimed]
