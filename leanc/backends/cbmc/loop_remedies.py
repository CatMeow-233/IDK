from __future__ import annotations

import json
from collections.abc import Mapping

from leanc.backends.cbmc.loop_bounds import BoundsSearch, SearchEnd, is_a_loop

__all__ = ["listed_bounds", "remedy_for_the_loops"]

MAX_LISTED_LOOPS = 5
EXAMPLE_ROUNDS, EXAMPLE_DEPTH = 8, 3
SMALLER_INPUTS = "make the inputs of the harness smaller"
NO_ENTRY_HELPS = (
    "CBMC reached this limit although it unrolled the loops only as often as they need ({bounds}), so no entry in verification.unwindset helps: "
    f"{SMALLER_INPUTS}"
)
NOTHING_LOWER = "Every loop needs the bound that it has ({bounds}), so no smaller entry in verification.unwindset helps: {inputs}"
NEEDS_MORE = (
    "For some input {loop} needs more than its bound of {bound}, so a longer time limit or more memory cannot give a success: check that it ends for "
    "every input; if it does, give it a larger bound, for example verification.unwindset: {entry}"
)
STILL_OPEN = (
    "CBMC unrolled these loops to their full bound: {loops}. {tried} If you know how often such a loop runs, write it into the spec: "
    "verification.unwindset: {entry} for {what}. CBMC checks the number: one that is too small ends UNKNOWN, never as a success. The changed spec "
    "needs a new approval"
)
NOT_TRIED = "Lean C did not try smaller bounds."
TRIED = "Lean C tried smaller bounds and was not done in the time for it; too small were {too_small}."
TRIED_ONCE = "Lean C tried smaller bounds and was not done in the time for it."
NO_ANSWER_EITHER = "Lean C tried smaller bounds, but CBMC gave no answer there either (it ran out of memory or failed)."
A_LOOP = f"a loop that runs at most {EXAMPLE_ROUNDS} times (the number of its rounds plus one)"
A_RECURSION = f"a function that calls itself at most {EXAMPLE_DEPTH} levels deep"


def listed_bounds(bounds: Mapping[str, int]) -> str:
    names = sorted(bounds)
    shown = ", ".join(f"{name}: {bounds[name]}" for name in names[:MAX_LISTED_LOOPS])
    return shown + (f" (+{len(names) - MAX_LISTED_LOOPS} more)" if len(names) > MAX_LISTED_LOOPS else "")


def _described(name: str, place: str, bound: int) -> str:
    what = name if is_a_loop(name) else f"{name}() (it calls itself)"
    return f"{what}{f' at {place}' if place else ''}, {bound} times"


def _what_was_tried(search: BoundsSearch) -> str:
    if not search.rounds:
        return NOT_TRIED
    if search.end is SearchEnd.NO_ANSWER:
        return NO_ANSWER_EITHER
    return TRIED.format(too_small=listed_bounds(search.too_small)) if search.too_small else TRIED_ONCE


def _entry(name: str, bound: int) -> str:
    return json.dumps({name: bound})


def remedy_for_the_loops(cut: Mapping[str, str], search: BoundsSearch | None, smaller: Mapping[str, int]) -> str | None:
    if smaller:
        return NO_ENTRY_HELPS.format(bounds=listed_bounds(smaller))
    if search is None or not cut or (search.end is not None and not search.tried):
        return None
    if search.end is SearchEnd.NOT_LOWER:
        return NOTHING_LOWER.format(bounds=listed_bounds(search.tried), inputs=SMALLER_INPUTS)
    if search.end is SearchEnd.NOT_ENOUGH:
        bound = search.approved(search.needs_more)
        return NEEDS_MORE.format(loop=search.needs_more, bound=bound, entry=_entry(search.needs_more, 2 * bound))
    names = sorted(cut, key=lambda name: (not is_a_loop(name), name))
    loops = "; ".join(_described(name, cut[name], search.approved(name)) for name in names[:MAX_LISTED_LOOPS])
    more = f" (+{len(names) - MAX_LISTED_LOOPS} more)" if len(names) > MAX_LISTED_LOOPS else ""
    entry, what = (_entry(names[0], EXAMPLE_ROUNDS + 1), A_LOOP) if is_a_loop(names[0]) else (_entry(names[0], EXAMPLE_DEPTH), A_RECURSION)
    return STILL_OPEN.format(loops=loops + more, tried=_what_was_tried(search), entry=entry, what=what)
