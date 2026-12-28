from __future__ import annotations

import json
from collections.abc import Collection, Mapping

from leanc.backends.cbmc.loop_bounds import BoundsSearch, MetLoop, MetLoops, SearchEnd, is_a_loop
from leanc.backends.cbmc.symbol_table import without_link_suffix

__all__ = ["listed_bounds", "remedy_for_the_loops", "with_link_names_explained"]

MAX_LISTED_LOOPS = 5
USUAL_ROUNDS, USUAL_DEPTH = 8, 3
LEAST_ENTRY = 3
LINK_MARK = "$link"
LINK_NAMES = "CBMC calls the second function of one name f$link1 and the third f$link2"
NEEDS_MORE = (
    "For some input {loop} needs more than its bound of {bound}, so a longer time limit or more memory cannot give a success: check that it ends for "
    "every input; if it does, give it a larger bound, for example verification.unwindset: {entry}"
)
LOWERED = "CBMC reached this limit although Lean C had already lowered the loops to {bounds}."
NOTHING_LOWER = "Lean C found no bounds below those that the loops have: {bounds}."
IN_BETWEEN = "Lean C did not try the numbers in between."
AT_THE_FULL_BOUND = "CBMC unrolled these loops to their full bound: {loops}."
STILL_UNROLLING = "CBMC was stopped before it was done with these loops: {loops}."
NOT_TRIED = "Lean C did not try smaller bounds."
TRIED = "Lean C tried smaller bounds and was not done in the time for it; too small were {too_small}."
TRIED_ONCE = "Lean C tried smaller bounds and was not done in the time for it."
NO_ANSWER_EITHER = "Lean C tried smaller bounds, but CBMC gave no answer there either (it ran out of memory or failed)."
DID_NOT_HOLD = "Lean C tried smaller bounds, which did not hold."
WRITE_AN_ENTRY = (
    "If you know how often such a loop runs, write it into the spec, for example verification.unwindset: {entry} for {what}. CBMC checks the "
    "number: one that is too small ends UNKNOWN, never as a success. The changed spec needs a new approval"
)
NO_ENTRY = "Smaller entries in verification.unwindset will hardly help: make the inputs of the harness smaller"
A_LOOP = "a loop that runs at most {rounds} times (the number of its rounds plus one)"
A_RECURSION = "a function that calls itself at most {depth} levels deep"


def with_link_names_explained(text: str) -> str:
    return f"{text} ({LINK_NAMES})" if LINK_MARK in text else text


def _listed(items: Collection[str], separator: str) -> str:
    more = f" (+{len(items) - MAX_LISTED_LOOPS} more)" if len(items) > MAX_LISTED_LOOPS else ""
    return separator.join([*items][:MAX_LISTED_LOOPS]) + more


def listed_bounds(bounds: Mapping[str, int], too_small: Mapping[str, int] | None = None) -> str:
    known = too_small or {}
    return _listed([f"{loop}: {bounds[loop]}" + (f" ({known[loop]} is too small)" if loop in known else "") for loop in sorted(bounds)], ", ")


def _described(loop: str, met: MetLoop, so_far: str = "") -> str:
    what, rounds = (loop, met.iteration) if is_a_loop(loop) else (f"{loop}() (it calls itself)", met.iteration - 1)
    return f"{what}{f' at {met.place}' if met.place else ''}, {rounds} times{so_far}"


def _what_was_tried(search: BoundsSearch) -> str:
    if not search.rounds:
        return NOT_TRIED
    if search.end is not None:
        return NO_ANSWER_EITHER if search.end is SearchEnd.NO_ANSWER else DID_NOT_HOLD
    return TRIED.format(too_small=listed_bounds(search.too_small)) if search.too_small else TRIED_ONCE


def _needs_more(search: BoundsSearch) -> str:
    bounds = {loop: search.approved(loop) for loop in search.needs_more}
    loops = " or ".join(bounds)
    return NEEDS_MORE.format(
        loop=f"one of {loops}" if len(bounds) > 1 else loops,
        bound=" or ".join(map(str, sorted(set(bounds.values())))),
        entry=json.dumps({loop: 2 * bound for loop, bound in bounds.items()}),
    )


def _how_to_write_an_entry(bounds: Mapping[str, int], too_small: Mapping[str, int]) -> str:
    entries = {}
    for loop, bound in bounds.items():
        usual, least = USUAL_ROUNDS + 1 if is_a_loop(loop) else USUAL_DEPTH, max(LEAST_ENTRY, too_small.get(loop, 0) + 1)
        if least < bound:
            entries[loop] = min(bound - 1, max(least, usual))
    if not entries:
        return ""
    loop = min(entries, key=lambda name: (too_small.get(name, 0) - bounds[name], not is_a_loop(name), name))
    what = A_LOOP.format(rounds=entries[loop] - 1) if is_a_loop(loop) else A_RECURSION.format(depth=entries[loop])
    return WRITE_AN_ENTRY.format(entry=json.dumps({loop: entries[loop]}), what=what)


def _after_the_search(met: MetLoops, search: BoundsSearch, smaller: Mapping[str, int]) -> str:
    still_cut = {loop for loop in search.too_small if (loop if is_a_loop(loop) else without_link_suffix(loop)) in met.cut}
    bounds = {loop: smaller.get(loop, search.approved(loop)) for loop in {*search.tried, *still_cut}}
    how = _how_to_write_an_entry(bounds, search.too_small)
    lead = (LOWERED if smaller else NOTHING_LOWER).format(bounds=listed_bounds(bounds, search.too_small))
    return " ".join([lead, IN_BETWEEN, how] if how else [lead, NO_ENTRY])


def _with_symbols(met: Mapping[str, MetLoop], search: BoundsSearch) -> dict[str, MetLoop]:
    symbols = {loop: [name for name in sorted(search.recursions) if without_link_suffix(name) == loop] for loop in met}
    known = {name: MetLoop("", search.approved(name) + 1) for names in symbols.values() for name in names}
    return known | {loop: met[loop] for loop, names in symbols.items() if not names}


def _without_the_answer(met: MetLoops, search: BoundsSearch, shared_names: Collection[str]) -> str | None:
    if not met.cut and not met.unfinished:
        return None
    groups = [_with_symbols(loops, search) for loops in (met.cut, met.unfinished)]
    cut, unfinished = (sorted(group, key=lambda loop: (not is_a_loop(loop), loop)) for group in groups)
    said = [AT_THE_FULL_BOUND.format(loops=_listed([_described(loop, groups[0][loop]) for loop in cut], "; "))] if cut else []
    if unfinished:
        said.append(STILL_UNROLLING.format(loops=_listed([_described(loop, groups[1][loop], " so far") for loop in unfinished], "; ")))
    known = [{loop: search.approved(loop) for loop in group if loop not in shared_names or loop in search.recursions} for group in groups]
    how = _how_to_write_an_entry(known[0], search.too_small) or _how_to_write_an_entry(known[1], search.too_small)
    return " ".join([*said, _what_was_tried(search), how or NO_ENTRY])


def remedy_for_the_loops(
    met: MetLoops, search: BoundsSearch | None, smaller: Mapping[str, int], shared_names: Collection[str] = ()
) -> str | None:
    if search is None or (search.end is not None and not search.tried):
        return None
    if search.end is SearchEnd.NOT_ENOUGH:
        remedy = _needs_more(search)
    elif smaller or search.end is SearchEnd.NOT_LOWER:
        remedy = _after_the_search(met, search, smaller)
    else:
        remedy = _without_the_answer(met, search, shared_names)
    return with_link_names_explained(remedy) if remedy else None
