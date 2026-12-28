from __future__ import annotations

import json
import re

import pytest
from loop_bounds_support import ENDED, Program, command, cut_at_the_bound, ended, message, printed, searched, verification

from leanc.backends.cbmc.loop_bounds import BoundsSearch, MetLoop, MetLoops, SearchBeside, SearchEnd, met_loops
from leanc.backends.cbmc.loop_remedies import IN_BETWEEN, LINK_NAMES, NO_ENTRY, remedy_for_the_loops
from leanc.foundation.runner import ProcResult
from leanc.specs.model import VerificationConfig

ENTRY_RE = re.compile(r"for example verification\.unwindset: (\{.*?\}) for a (?:loop that runs|function that calls itself) at most (\d+) ")


def stopped_search(config: VerificationConfig, tried: dict[str, int], end: SearchEnd | None = None, *, rounds: int = 1, **known) -> BoundsSearch:
    return BoundsSearch(command(config), config, tried, [ended("")] * rounds, end, **known)


def entry_in(remedy: str | None) -> dict[str, int]:
    found = ENTRY_RE.search(remedy or "")
    if found is None:
        return {}
    [(loop, bound)] = json.loads(found[1]).items()
    assert int(found[2]) == (bound - 1 if "." in loop else bound)
    return {loop: bound}


def unrolled(config: VerificationConfig, *loops: str) -> MetLoops:
    approved = BoundsSearch(command(config), config).approved
    return MetLoops({loop: MetLoop("src/m.c:7", approved(loop) if "." in loop else approved(loop) + 1) for loop in loops})


@pytest.mark.parametrize(("unwind", "end"), [(30, SearchEnd.NOT_LOWER), (64, SearchEnd.FOUND)])
def test_a_need_between_two_bounds_of_the_search_is_no_reason_to_say_that_no_entry_helps(unwind, end):
    config = verification(unwind)
    search = searched(Program({"f.0": 17, "f.1": 17}), config, "f.0", "f.1")
    smaller = search.tried if end is SearchEnd.FOUND else {}
    remedy = remedy_for_the_loops(cut_at_the_bound("f.0", "f.1"), search, smaller) or ""
    bound = min(unwind, 32)
    assert search.end is end and f"f.0: {bound} (16 was too small), f.1: {bound} (16 was too small)" in remedy
    assert IN_BETWEEN in remedy and entry_in(remedy) == {"f.0": 17} and NO_ENTRY not in remedy


def test_a_loop_that_keeps_its_bound_beside_a_lowered_one_can_have_the_entry_that_helps():
    config = verification(30)
    search = searched(Program({"f.0": 17, "g.0": 3}), config, "f.0", "g.0")
    assert search.tried == {"g.0": 3}
    remedy = remedy_for_the_loops(cut_at_the_bound("f.0", "g.0"), search, search.tried)
    assert "f.0: 30 (16 was too small), g.0: 3 (2 was too small)" in (remedy or "") and entry_in(remedy) == {"f.0": 17}
    ends_by_itself = remedy_for_the_loops(cut_at_the_bound("g.0"), search, search.tried) or ""
    assert "f.0" not in ends_by_itself and NO_ENTRY in ends_by_itself


@pytest.mark.parametrize(("needs", "unwind"), [({"f.0": 4}, 4), ({"f.0": 4, "down": 3}, 40), ({"f.0": 2}, 2)])
def test_smaller_inputs_are_the_advice_when_no_number_is_left_to_try(needs, unwind):
    search = searched(Program(needs), verification(unwind), *needs)
    assert search.end is (SearchEnd.FOUND if unwind == 40 else SearchEnd.NOT_LOWER)
    remedy = remedy_for_the_loops(cut_at_the_bound(*needs), search, search.tried if unwind == 40 else {}) or ""
    assert remedy.endswith(NO_ENTRY) and IN_BETWEEN not in remedy and entry_in(remedy) == {}


@pytest.mark.parametrize(
    ("config", "entry"),
    [
        (verification(40), {"f.0": 9}),
        (verification(8), {"f.0": 7}),
        (verification(5), {"f.0": 4}),
        (verification(8, f__0=4), {"g.0": 7}),
        (verification(3, down=6), {"down": 3}),
        (verification(4, f__0=2, g__0=3), {"down": 3}),
        (verification(3), {}),
    ],
)
def test_the_example_is_below_the_bound_that_its_loop_has(config, entry):
    remedy = remedy_for_the_loops(unrolled(config, "f.0", "g.0", "down"), stopped_search(config, {"f.0": 2}), {})
    assert entry_in(remedy) == entry and (NO_ENTRY in (remedy or "")) == (not entry)


def test_the_example_is_above_the_bounds_that_were_too_small():
    config = verification(20)
    known = {"f.0": 16, "g.0": 19}
    remedy = remedy_for_the_loops(unrolled(config, *known), stopped_search(config, {}, too_small=known), {})
    assert entry_in(remedy) == {"f.0": 17} and "too small were f.0: 16, g.0: 19" in (remedy or "")
    assert entry_in(remedy_for_the_loops(unrolled(config, "g.0"), stopped_search(config, {}, too_small=known), {})) == {}


def test_a_run_stopped_while_unrolling_names_the_loops_at_their_bound_apart_from_the_others():
    config = verification(30)
    texts = [message("three.0", cut=False, iteration=3), message("leaves", cut=False, iteration=30), message("leaves", cut=True, iteration=31)]
    remedy = remedy_for_the_loops(met_loops(texts), stopped_search(config, {"leaves": 2}), {}) or ""
    at_the_bound, _, others = remedy.partition("CBMC was stopped before it was done with these loops: ")
    assert "to their full bound: leaves() (it calls itself), 30 times." in at_the_bound and "three.0" not in at_the_bound
    assert others.startswith("three.0 at src/a b.c:7, 3 times so far.") and entry_in(remedy) == {"leaves": 3}
    nothing_cut = remedy_for_the_loops(met_loops(texts[:1]), stopped_search(config, {"three.0": 2}), {}) or ""
    assert "to their full bound" not in nothing_cut and entry_in(nothing_cut) == {"three.0": 9}
    assert "to their full bound" in (remedy_for_the_loops(met_loops([*texts, ENDED]), stopped_search(config, {}), {}) or "")


def test_a_recursion_is_named_as_the_search_found_it():
    config = verification(30, leaves=4)
    met = met_loops([message("leaves", cut=True, iteration=31)])
    unknown = remedy_for_the_loops(met, stopped_search(config, {"leaves": 2}), {}, {"leaves"}) or ""
    assert "leaves() (it calls itself), 30 times" in unknown and entry_in(unknown) == {} and LINK_NAMES not in unknown
    known = remedy_for_the_loops(met, stopped_search(config, {}, recursions=frozenset({"leaves$link1"})), {}, {"leaves"}) or ""
    assert "leaves$link1() (it calls itself), 30 times" in known and entry_in(known) == {"leaves$link1": 3} and LINK_NAMES in known
    both = remedy_for_the_loops(met, stopped_search(config, {}, recursions=frozenset({"leaves", "leaves$link1"})), {}, {"leaves"}) or ""
    assert "leaves() (it calls itself), 4 times; leaves$link1() (it calls itself), 30 times" in both and entry_in(both) == {"leaves$link1": 3}


def test_what_was_tried_is_told_in_the_remedy():
    config, met = verification(40), cut_at_the_bound("f.0", "down")

    def told(end: SearchEnd | None = None, **options) -> str:
        return remedy_for_the_loops(met, stopped_search(config, {"f.0": 6, "down": 2}, end, **options), {}) or ""

    still_open = told(too_small={"f.0": 4, "down": 1})
    assert "f.0 at src/m.c:7, 40 times" in still_open and "down() (it calls itself), 40 times" in still_open
    assert "too small were down: 1, f.0: 4" in still_open and "new approval" in still_open
    assert "did not try smaller bounds" in told(rounds=0) and "no answer there either" in told(SearchEnd.NO_ANSWER)
    assert "which did not hold" in told(SearchEnd.FOUND)
    more = told(SearchEnd.NOT_ENOUGH, needs_more=("f.0",))
    assert "f.0 needs more than its bound of 40" in more and 'verification.unwindset: {"f.0": 80}' in more
    assert remedy_for_the_loops(MetLoops({}), None, {}) is None


def test_a_search_that_goes_on_keeps_what_the_earlier_one_learned():
    config, program = verification(40), Program({"f.0": 9, "down$link1": 5})
    first = SearchBeside(command(config), config).search()
    first.start(cut_at_the_bound("f.0", "down$link1"))
    for _ in range(4):
        first.one_round(program, 10)
    first.keeps_others_small = True
    later = SearchBeside(command(config), config, first).search()
    assert (later.tried, later.too_small, later.recursions, later.keeps_others_small) == (first.tried, first.too_small, {"down$link1"}, True)
    assert later.rounds == [] and first.too_small == {"f.0": 6, "down$link1": 4}
    later.one_round(lambda _: ProcResult([], "/", 0, None, True, False, 9.0, printed([], None), "", cpu_s=9.0), 9)
    assert later.next_round_s > first.next_round_s and later.too_small == first.too_small
