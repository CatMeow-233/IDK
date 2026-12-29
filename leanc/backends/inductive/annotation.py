from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace

from leanc.lang.c_expr import ObjectUpto, ObjectWhole, names_in, used_pointers
from leanc.rules.loop_contracts import LoopContract
from leanc.rules.loop_fronts import (
    BEHIND_A_LOOP,
    IN_FRONT_OF_A_LOOP,
    in_front_of_a_contracted_loop,
    is_run_by_another_loop,
    tests_for_bit_fields,
    written_conditions,
)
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
    merged,
)
from leanc.rules.named_arrays import variables_set_inside
from leanc.rules.pointer_uses import NO_KNOWN_PLACE, known_place, not_null
from leanc.rules.unit_view import UnitView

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


def _set_by_the_loop(unit: EditableUnit, item: MatchedLoop) -> list[str]:
    return NAME_RE.findall(FIRST_CLAUSE_RE.match(unit.pp, item.site.start).group()) if item.site.keyword == FOR else []


def _checks_before(unit: EditableUnit, item: MatchedLoop) -> dict[str, None]:
    pointers = [pointer for clause in item.contract.clauses for pointer in used_pointers(clause)]
    kept = [pointer.render() for pointer in pointers if names_in(pointer).isdisjoint(_set_by_the_loop(unit, item))]
    return dict.fromkeys(map(not_null, kept))


def _place_checks_before(unit: EditableUnit, item: MatchedLoop) -> dict[str, None]:
    ranges = [target.pointer for target in item.contract.assigns if isinstance(target, (ObjectUpto, ObjectWhole))]
    pointers = [*(pointer for clause in item.contract.clauses for pointer in used_pointers(clause)), *ranges]
    moved = {*_set_by_the_loop(unit, item), *(target.render() for target in item.contract.assigns)}
    are_kept = [names_in(pointer).isdisjoint(moved) and pointer.render() not in moved for pointer in pointers]
    return dict.fromkeys(known_place(pointer.render()) if is_kept else NO_KNOWN_PLACE for pointer, is_kept in zip(pointers, are_kept))


def with_clause_pointers_checked(
    unit: EditableUnit, matched: Sequence[MatchedLoop], *, copies_pointer_bytes: bool = False
) -> EditableUnit:
    texts: dict[int, str] = defaultdict(str)
    for item in _in_unit(unit, matched):
        texts[item.site.body_close + 1] += " }"
    for item in _in_unit(unit, matched):
        places = _place_checks_before(unit, item) if copies_pointer_bytes else {}
        texts[item.site.start] += "{ " + "".join([*_checks_before(unit, item), *places])
    return replace(unit, pp=annotate(unit.pp, [Insertion(offset, text) for offset, text in texts.items()]))


@dataclass(frozen=True)
class _Loops:
    behind: list[Insertion]
    contracts: list[Insertion]
    in_front: list[Insertion]
    conditions: list[Insertion]
    tests: list[Insertion]


def _loop_insertions(unit: EditableUnit, loops: Sequence[MatchedLoop], run_by_loops: Collection[str], *, are_compared: bool) -> _Loops:
    view = UnitView(unit.pp)
    set_inside = [variables_set_inside(unit.pp[item.site.body_open : item.site.body_close]) for item in loops]
    compared = [are_compared and is_run_by_another_loop(view, item, loops, run_by_loops) for item in loops]
    fronts = [in_front_of_a_contracted_loop(view, item) if is_compared else IN_FRONT_OF_A_LOOP for item, is_compared in zip(loops, compared)]
    return _Loops(
        behind=[Insertion(item.site.body_close + 1, BEHIND_A_LOOP) for item in loops],
        contracts=[contract_insertion(item, variables) for item, variables in zip(loops, set_inside)],
        in_front=[Insertion(item.site.start, front) for item, front in zip(loops, fronts)],
        conditions=written_conditions(view, loops),
        tests=[Insertion(item.site.body_offset, tests_for_bit_fields(item)) for item in loops],
    )


def verify_text(
    unit: EditableUnit, matched: Sequence[MatchedLoop], entries: Sequence[Insertion] = (), run_by_loops: Collection[str] = frozenset()
) -> str:
    loops = _in_unit(unit, matched)
    own = _loop_insertions(unit, loops, run_by_loops, are_compared=True)
    jumps = jump_insertions(unit.pp, loops)
    return annotate(unit.pp, merged(own.behind, jumps, entries, own.tests, own.contracts, own.conditions, own.in_front))


def vacuity_text(unit: EditableUnit, matched: Sequence[MatchedLoop], entries: Sequence[FunctionEntry]) -> str:
    loops = _in_unit(unit, matched)
    own = _loop_insertions(unit, loops, (), are_compared=False)
    probes = [loop_probe_insertion(item) for item in loops]
    probes += [function_probe_insertion(entry) for entry in entries if entry.file == unit.rel]
    return annotate(unit.pp, merged(own.behind, probes, own.contracts, own.conditions, own.in_front))


def loop_probe_labels(matched: Sequence[MatchedLoop]) -> list[str]:
    return [loop_probe_label(item.site.file, item.site.line) for item in matched]


def function_probe_labels(claimed: Sequence[str]) -> list[str]:
    return [function_probe_label(name) for name in claimed]
