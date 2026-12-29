from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from itertools import product
from pathlib import Path

import pytest
from loop_bounds_support import ENDED, UNWIND, command, ended, message, unwinding_results, verification
from record_layout_support import layout_project, tally_source

from leanc.backends.cbmc import bounded_runs, verdict_runs
from leanc.backends.cbmc.block_size_search import COSTLY_ARRAYS_S, FIRST_TRY_S, LISTED_TRY_S, MOST_BLOCKS_AT_ONCE, QUICK_SEARCH_S, SEARCH_S
from leanc.backends.cbmc.bounded_runs import LOOP_BOUNDS_RULE, SHARE_OF_THE_TIME_LIMIT, begin_another_text
from leanc.backends.cbmc.execution import CbmcRun, tool_problem
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import BLOCK_SIZE_CHECK, LibraryModels
from leanc.backends.cbmc.listed_blocks import OTHER_SIZE_CHECK, FoundSizes
from leanc.backends.cbmc.loop_bounds import FREE_SEARCH_S, SHARE_OF_THE_RUN, BoundsSearch, SearchEnd
from leanc.backends.cbmc.output import CbmcOutput
from leanc.backends.cbmc.program_inputs import ProgramInputs
from leanc.backends.cbmc.verdict_runs import run_for_the_verdict, time_of_a_step_s
from leanc.foundation.models import ToolInvocation
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome

ANY_SIZE, LISTED = "any size", "listed sizes"
APPROVED, SMALLER = "approved", "smaller"
LOOP = "f.0"
FOUND = {LOOP: 4}
TIME_LIMIT_S = 90.0
OUT_OF_MEMORY = "Out of memory"
MEMORY, NEVER = -1.0, math.inf
HOLDS, FAILS = "SUCCESS", "FAILURE"
CLAIM = {"property": "main.assertion.1", "description": "assertion x > 0", "status": HOLDS}
SIZE = {"property": "malloc.assertion.1", "description": BLOCK_SIZE_CHECK, "status": HOLDS}
OTHER_SIZE = {"property": "leanc_library_other_size.assertion.1", "description": OTHER_SIZE_CHECK, "status": HOLDS}
A_RECORD_FROM_A_BYTE = {"messageText": "warning: ignoring typecast\n  * type: struct_tag\n      * identifier: tag-flags", "messageType": "WARNING"}
TEXTS = tuple(product((ANY_SIZE, LISTED), (APPROVED, SMALLER)))


@dataclass
class Program:
    gate: CbmcGate
    needs_s: dict[tuple[str, str], float]
    found_beside_s: float = NEVER
    is_worth_a_restart: bool = True
    is_found_after_a_limit: bool = False
    sizes: FoundSizes | None = field(default_factory=lambda: FoundSizes({"malloc": (1, 2)}, 1))
    arrays_s: float = COSTLY_ARRAYS_S
    quick_question_is_enough: bool = True
    lists: int = 0
    first_complete_list: float = 1
    needed_bound: int = FOUND[LOOP]
    needs_more_than_approved: bool = False
    runs_away_beside_it: tuple[str, ...] = ()
    claim: str = HOLDS
    has_a_record_of_a_byte: bool = False
    rounds: list[ProcResult] = field(default_factory=list)
    ran: list[tuple[str, str, float]] = field(default_factory=list)

    def _searches(self, *, is_found: bool) -> None:
        tried = {LOOP: FOUND[LOOP] if is_found else 2}
        search = BoundsSearch(command(verification()), verification(), tried=tried, rounds=self.rounds, end=SearchEnd.FOUND if is_found else None)
        if self.needs_more_than_approved:
            search = replace(search, tried={LOOP: UNWIND}, end=SearchEnd.NOT_ENOUGH, needs_more=(LOOP,))
        if self.runs_away_beside_it:
            search = replace(search, tried=tried | dict.fromkeys(self.runs_away_beside_it, UNWIND), end=SearchEnd.NOT_ENOUGH, needs_more=self.runs_away_beside_it)
        self.gate.use_search(search)

    def _results(self, blocks: str) -> list[dict]:
        listed = [OTHER_SIZE | {"status": HOLDS if self.lists >= self.first_complete_list else FAILS}] if blocks == LISTED else []
        shown = unwinding_results({LOOP: self.gate.smaller_bounds.get(LOOP, UNWIND) >= self.needed_bound})
        return [CLAIM | {"status": self.claim}, SIZE, *listed, *shown]

    def execute_checked(self, mode, limits):
        gate = self.gate
        blocks, bounds = LISTED if gate.models.sizes_are_listed else ANY_SIZE, SMALLER if gate.smaller_bounds else APPROVED
        self.ran.append((blocks, bounds, limits.timeout_s))
        needs_s = self.needs_s[blocks, bounds]
        texts, errors, results = [message(LOOP, cut=True), ENDED, f"Runtime Post-process: {self.arrays_s}s"], [], None
        searches = bounds == APPROVED and (gate.search is None or gate.search.end is None)
        is_found = searches and self.found_beside_s < min(limits.timeout_s, 1.0 if needs_s == MEMORY else needs_s)
        if is_found or (searches and self.rounds):
            self._searches(is_found=is_found)
        is_stopped = is_found and self.is_worth_a_restart
        if is_stopped:
            used_s = self.found_beside_s
        elif needs_s == MEMORY:
            used_s, errors = 1.0, [{"messageText": OUT_OF_MEMORY, "messageType": "ERROR"}]
        else:
            used_s = min(needs_s, limits.timeout_s)
            results = self._results(blocks) if needs_s <= limits.timeout_s else None
        is_over_time = not is_stopped and needs_s > limits.timeout_s
        proc = ProcResult([], "/", 0, None, is_over_time, False, used_s, "", "", cpu_s=used_s, stopped=is_stopped)
        gate.used_s += used_s + (FREE_SEARCH_S + SHARE_OF_THE_RUN * used_s if searches else 0)
        messages = [{"messageText": text} for text in texts] + [A_RECORD_FROM_A_BYTE] * (self.has_a_record_of_a_byte and blocks == ANY_SIZE)
        output = CbmcOutput(messages, results=results, errors=errors)
        run = CbmcRun(mode, [blocks], proc, Path(), "", output, ToolInvocation(tool="cbmc", argv=[], cwd="/"), dict(gate.smaller_bounds))
        return run, tool_problem(run, limits, gate.ctx, expect="result")

    def found_sizes(self, gate, _, *, quickly: bool = False) -> FoundSizes | None:
        gate.used_s += QUICK_SEARCH_S if quickly else SEARCH_S
        if quickly and not self.quick_question_is_enough:
            return None
        self.lists += 1
        return self.sizes

    def search_after_the_limit(self, gate, *_):
        gate.used_s += SHARE_OF_THE_TIME_LIMIT * TIME_LIMIT_S
        if gate.search is None or gate.search.end is None:
            self._searches(is_found=self.is_found_after_a_limit)


@pytest.fixture(scope="module")
def begun(tmp_path_factory) -> CbmcGate:
    return CbmcGate.start(layout_project(tmp_path_factory.mktemp("plan"), source=tally_source("")))


@pytest.fixture
def program(begun, monkeypatch):
    def made(needs: dict[tuple[str, str], float], **known) -> Program:
        gate = replace(begun, limits=replace(begun.limits, timeout_s=TIME_LIMIT_S), details={**begun.details, "notes": [], "loop_bounds": {"used": {}, "search": None}}, search=None, used_s=0.0)
        gate.diagnostics = []
        gate.inputs = ProgramInputs(as_preprocessed=(), verify=(), vacuity=(), sites=())
        gate.models = LibraryModels(("malloc",), ANY_SIZE, with_blocks_by_size=lambda sizes: LISTED)
        simulated = Program(gate, needs, **known)

        monkeypatch.setattr(gate, "execute_checked", simulated.execute_checked)
        monkeypatch.setattr(verdict_runs, "found_sizes", simulated.found_sizes)
        monkeypatch.setattr(bounded_runs, "_search_after_the_limit", simulated.search_after_the_limit)
        return simulated

    monkeypatch.setattr(CbmcGate, "replace_models", lambda gate, models, note: setattr(gate, "models", models) or gate.note(note))
    monkeypatch.setattr(verdict_runs, "misread_union_problem_in", lambda *_: None)
    monkeypatch.setattr(verdict_runs, "keep_the_zeros", lambda gate: None)
    return made


def _needs(*seconds: float) -> dict[tuple[str, str], float]:
    return dict(zip(TEXTS, seconds))


AN_ANSWER = [ended("")]
SHORT, LISTED_TRY, FULL = FIRST_TRY_S, LISTED_TRY_S, TIME_LIMIT_S
LITTLE = {"is_worth_a_restart": False}
A_BYTE = {"has_a_record_of_a_byte": True}
PLANS = {
    "ends in the short try": (_needs(3, 1, 1, 1), {}, [(ANY_SIZE, APPROVED, SHORT)]),
    "bounds beside the short try": (_needs(NEVER, 2, 3, 1), {"found_beside_s": 3}, [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, SMALLER, SHORT)]),
    "the arrays are cheap": (_needs(50, 20, 3, 1), {"arrays_s": 0.5}, [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, APPROVED, FULL)]),
    "the arrays are dear": (_needs(50, 20, 3, 1), {}, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY)]),
    "bounds beside the listed blocks": (
        _needs(NEVER, NEVER, NEVER, 9), {"found_beside_s": 5.5}, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY), (LISTED, SMALLER, LISTED_TRY)],
    ),
    "bounds after the listed blocks ran out of memory": (
        _needs(NEVER, NEVER, MEMORY, 9), {"is_found_after_a_limit": True},
        [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY), (LISTED, SMALLER, LISTED_TRY)],
    ),
    "only blocks of any size at the bounds of the listed ones": (
        _needs(NEVER, 60, NEVER, MEMORY), {"found_beside_s": 5.5},
        [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY), (LISTED, SMALLER, LISTED_TRY), (ANY_SIZE, SMALLER, FULL)],
    ),
    "a long run with listed blocks": (
        _needs(NEVER, NEVER, 70, NEVER), {},
        [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY), (ANY_SIZE, APPROVED, FULL), (LISTED, APPROVED, FULL)],
    ),
    "a search that still answers beside a list that is found quickly": (
        _needs(NEVER, 20, 3, 1), {"rounds": AN_ANSWER, "is_found_after_a_limit": True}, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY)],
    ),
    "a search that still answers beside no list": (
        _needs(NEVER, 3, NEVER, 1), {"rounds": AN_ANSWER, "is_found_after_a_limit": True, "sizes": None}, [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, SMALLER, SHORT)],
    ),
    "a search that still answers beside cheap arrays": (
        _needs(NEVER, 3, 9, 1), {"rounds": AN_ANSWER, "is_found_after_a_limit": True, "arrays_s": 0.0}, [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, SMALLER, SHORT)],
    ),
    "a quick question without an answer": (
        _needs(NEVER, 1, 3, 1), {"rounds": AN_ANSWER, "quick_question_is_enough": False}, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY)],
    ),
    "bounds that save little beside a run that ends": (_needs(4, 1, 1, 1), {"found_beside_s": 3} | LITTLE, [(ANY_SIZE, APPROVED, SHORT)]),
    "bounds that save little beside the short try and cheap arrays": (
        _needs(NEVER, 9, 1, 1), {"found_beside_s": 3, "arrays_s": 0.0} | LITTLE, [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, SMALLER, FULL)],
    ),
    "bounds that save little beside the short try and dear arrays": (
        _needs(NEVER, 9, 1, 1), {"found_beside_s": 3} | LITTLE, [(ANY_SIZE, APPROVED, SHORT), (LISTED, SMALLER, LISTED_TRY)],
    ),
    "bounds that save little beside a run that reaches the full limit": (
        _needs(NEVER, 9, 1, 1), {"found_beside_s": 9, "arrays_s": 0.0} | LITTLE,
        [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, APPROVED, FULL), (ANY_SIZE, SMALLER, FULL)],
    ),
    "a record of one byte": (_needs(3, 1, 2, 1), A_BYTE, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, FULL)]),
    "a record of one byte whose listed blocks take too long": (_needs(3, 1, NEVER, NEVER), A_BYTE, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, FULL)]),
    "a record of one byte whose list is incomplete": (
        _needs(3, 1, 2, 1), A_BYTE | {"first_complete_list": NEVER}, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, FULL)],
    ),
    "a record of one byte without a list": (_needs(3, 1, 2, 1), A_BYTE | {"sizes": None}, [(ANY_SIZE, APPROVED, SHORT)]),
    "a record of one byte after a limit and cheap arrays": (
        _needs(50, 20, 3, 1), A_BYTE | {"arrays_s": 0.5}, [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, APPROVED, FULL), (LISTED, APPROVED, FULL)],
    ),
    "a record of one byte at found bounds": (
        _needs(NEVER, 2, NEVER, 1), A_BYTE | {"found_beside_s": 3}, [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, SMALLER, SHORT), (LISTED, SMALLER, FULL)],
    ),
    "a record of one byte beside listed blocks": (_needs(NEVER, NEVER, 9, 1), A_BYTE, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY)]),
    "no list of sizes": (_needs(60, 1, 1, 1), {"sizes": None}, [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, APPROVED, FULL)]),
    "many blocks": (
        _needs(NEVER, 1, 8, 1), {"sizes": FoundSizes({"malloc": (1,)}, MOST_BLOCKS_AT_ONCE + 1)},
        [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, APPROVED, FULL), (LISTED, APPROVED, FULL)],
    ),
    "the first try runs out of memory": (_needs(MEMORY, 1, 60, 1), {}, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, FULL)]),
    "an incomplete list": (
        _needs(60, 1, 1, 1), {"first_complete_list": NEVER}, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY), (ANY_SIZE, APPROVED, FULL)],
    ),
    "a new list at other bounds after an incomplete one": (
        _needs(NEVER, NEVER, 1, 9), {"first_complete_list": 2, "found_beside_s": 50},
        [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, LISTED_TRY), *((ANY_SIZE, bounds, FULL) for bounds in (APPROVED, SMALLER)), (LISTED, SMALLER, FULL)],
    ),
}


@pytest.mark.parametrize("name", PLANS)
def test_the_order_of_the_runs_for_a_verdict(program, name):
    needs, known, runs = PLANS[name]
    simulated = program(needs, **known)
    run, problem = run_for_the_verdict(simulated.gate, "verify")
    assert simulated.ran == runs and problem is None
    assert [result["property"] for result in run.output.results] == [CLAIM["property"], "f.unwind.0"]
    assert run.argv == [simulated.gate.models.text]


def _ends_within(program: Program, blocks: str, bounds: str, limit_s: float) -> bool:
    return 0 <= program.needs_s[blocks, bounds] <= limit_s


DEAR = (3.0, 30.0, TIME_LIMIT_S - 1, NEVER, MEMORY)
COSTS = [(approved, smaller) for place, approved in enumerate(DEAR) for smaller in DEAR[: place + 1]]
HOW_BOUNDS_ARE_FOUND = (
    {}, {"found_beside_s": 3.0}, {"found_beside_s": 20.0}, {"is_found_after_a_limit": True}, {"is_found_after_a_limit": True, "rounds": AN_ANSWER},
    {"found_beside_s": 3.0} | LITTLE, {"found_beside_s": 20.0} | LITTLE,
)


@pytest.mark.parametrize("known", HOW_BOUNDS_ARE_FOUND, ids=lambda known: ", ".join(known) or "never")
@pytest.mark.parametrize("arrays_s", [0.0, COSTLY_ARRAYS_S])
def test_no_answer_is_lost_and_no_run_is_made_twice_in_the_time_of_a_step(program, known, arrays_s):
    for of_any_size, listed in product(COSTS, repeat=2):
        seconds = (*of_any_size, *listed)
        simulated = program(_needs(*seconds), arrays_s=arrays_s, **known)
        run, problem = run_for_the_verdict(simulated.gate, "verify")
        reached = {(blocks, bounds) for blocks, bounds, _ in simulated.ran}
        assert problem is None or not any(_ends_within(simulated, *text, TIME_LIMIT_S) for text in reached), (seconds, simulated.ran)
        assert problem is None or {blocks for blocks, _ in reached} == {ANY_SIZE, LISTED}, (seconds, simulated.ran)
        assert problem is None or not simulated.is_found_after_a_limit or SMALLER in {bounds for _, bounds in reached}, (seconds, simulated.ran)
        limits = {text: [limit_s for *ran, limit_s in simulated.ran if tuple(ran) == text] for text in reached}
        assert all(sorted(set(given)) == given for given in limits.values()), (seconds, simulated.ran)
        assert simulated.gate.used_s <= time_of_a_step_s(TIME_LIMIT_S), (seconds, simulated.ran)
        assert problem is None or (run.argv, simulated.gate.models.text) == ([ANY_SIZE], ANY_SIZE), (seconds, simulated.ran)


def test_a_step_ends_when_its_time_is_used_and_tells_of_the_blocks_of_any_size(program, monkeypatch):
    monkeypatch.setattr(verdict_runs, "time_of_a_step_s", lambda _: 6 * SEARCH_S)
    simulated = program(_needs(NEVER, NEVER, NEVER, NEVER))
    run, problem = run_for_the_verdict(simulated.gate, "verify")
    assert problem.outcome is Outcome.TIMEOUT and [blocks for blocks, *_ in simulated.ran] == [ANY_SIZE, LISTED]
    assert simulated.gate.used_s <= 6 * SEARCH_S
    assert (run.argv, simulated.gate.models.text) == ([ANY_SIZE], ANY_SIZE)


@pytest.mark.parametrize("known, questions", [({}, 1), ({"is_found_after_a_limit": True}, 2)], ids=["approved bounds", "approved and smaller bounds"])
def test_sizes_are_looked_for_once_at_the_same_bounds(program, known, questions):
    simulated = program(_needs(NEVER, NEVER, NEVER, NEVER), sizes=None, **known)
    assert run_for_the_verdict(simulated.gate, "verify")[1] is not None and simulated.lists == questions


@pytest.mark.parametrize("known, told", [
    ({}, "CBMC unrolled these loops to their full bound: f.0"),
    ({"is_found_after_a_limit": True}, "Lean C had already lowered the loops to f.0: 4"),
], ids=["no bounds found", "bounds found"])
def test_only_a_step_without_an_answer_gives_advice_about_the_loops_and_only_once(program, known, told):
    simulated = program(_needs(NEVER, NEVER, NEVER, NEVER), **known)
    _, problem = run_for_the_verdict(simulated.gate, "verify")
    advice = [item.message for item in problem.diagnostics if item.rule_id == LOOP_BOUNDS_RULE]
    assert len(advice) == 1 and told in advice[0] and not simulated.gate.diagnostics
    answered = program(_needs(NEVER, NEVER, NEVER, 9), is_found_after_a_limit=True)
    assert run_for_the_verdict(answered.gate, "verify")[1] is None and not answered.gate.diagnostics


def test_bounds_and_sizes_of_one_step_are_the_guess_of_the_next(program):
    simulated = program(_needs(NEVER, NEVER, NEVER, 9), is_found_after_a_limit=True)
    assert run_for_the_verdict(simulated.gate, "verify")[1] is None
    simulated.ran.clear()
    assert run_for_the_verdict(simulated.gate, "pointers")[1] is None and simulated.ran == [(LISTED, SMALLER, FULL)]
    simulated.needed_bound, simulated.needs_s[LISTED, APPROVED] = 9, 50
    simulated.ran.clear()
    run, problem = run_for_the_verdict(simulated.gate, "pointers")
    assert problem is None and simulated.ran == [(LISTED, SMALLER, FULL), (LISTED, APPROVED, FULL)] and not run.smaller
    goes_on = simulated.gate.search
    assert (goes_on.end, goes_on.tried, goes_on.too_small) == (None, {LOOP: 6}, FOUND)


@pytest.mark.parametrize("seconds, first, before", [
    ((3, 1, 2, 1), A_BYTE, [(ANY_SIZE, APPROVED, SHORT), (LISTED, APPROVED, FULL)]),
    ((50, 1, 2, 1), {"arrays_s": 0.5}, [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, APPROVED, FULL)]),
], ids=["behind an old list", "behind blocks of any size"])
def test_a_later_text_that_reads_a_record_of_one_byte_gets_a_list_of_its_own(program, seconds, first, before):
    simulated = program(_needs(*seconds), **first)
    assert run_for_the_verdict(simulated.gate, "verify")[1] is None and simulated.ran == before
    lists = simulated.lists
    simulated.first_complete_list, simulated.has_a_record_of_a_byte = lists + 1, True
    simulated.ran.clear()
    run, problem = run_for_the_verdict(simulated.gate, "stores")
    refuted = [(LISTED, APPROVED, FULL)] * bool(lists)
    assert problem is None and run.argv == [LISTED] and simulated.ran == [*refuted, (ANY_SIZE, APPROVED, FULL), (LISTED, APPROVED, FULL)]


def test_what_a_loop_needs_in_one_text_is_not_said_of_the_next_one(program):
    simulated = program(_needs(NEVER, 2, 9, 1), arrays_s=0.0, is_found_after_a_limit=True, needs_more_than_approved=True, needed_bound=2 * UNWIND, claim=FAILS)
    assert run_for_the_verdict(simulated.gate, "verify")[0].smaller == {LOOP: 8} and simulated.gate.search.needs_more == (LOOP,)
    simulated.needs_more_than_approved, simulated.needed_bound, simulated.claim = False, FOUND[LOOP], HOLDS
    simulated.ran.clear()
    run, problem = run_for_the_verdict(simulated.gate, "stores")
    assert problem is None and run.smaller == FOUND and simulated.ran[0] == (ANY_SIZE, APPROVED, FULL)
    assert simulated.gate.details["loop_bounds"]["search"]["end"] == SearchEnd.FOUND.value


def test_what_a_loop_needs_in_a_run_that_does_not_count_is_not_said_of_the_next_one(program, monkeypatch):
    simulated = program(_needs(NEVER, NEVER, 9, 9), needs_more_than_approved=True, found_beside_s=5.5, first_complete_list=NEVER)
    ended_at = []
    monkeypatch.setattr(verdict_runs, "begin_another_text", lambda gate, mode: (ended_at.append(gate.search and gate.search.end), begin_another_text(gate, mode)))
    _, problem = run_for_the_verdict(simulated.gate, "verify")
    assert problem is not None and LISTED in {blocks for blocks, *_ in simulated.ran} and ended_at == [None, SearchEnd.NOT_ENOUGH]


def test_found_bounds_that_a_run_does_not_show_are_given_up_for_every_later_run(program):
    simulated = program(_needs(NEVER, 2, 9, 1), found_beside_s=3, needed_bound=FOUND[LOOP] + 1)
    for mode in ("verify", "pointers"):
        run, problem = run_for_the_verdict(simulated.gate, mode)
        assert problem is None and not run.smaller
    refuted = [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, SMALLER, SHORT), (ANY_SIZE, APPROVED, SHORT)]
    assert simulated.ran == [*refuted, (LISTED, APPROVED, LISTED_TRY), (LISTED, APPROVED, FULL)]


def test_bounds_that_are_given_up_take_the_run_with_a_few_rounds_along(program):
    simulated = program(_needs(NEVER, 2, 9, 1), found_beside_s=3, needed_bound=FOUND[LOOP] + 1, runs_away_beside_it=("g.0",))
    assert run_for_the_verdict(simulated.gate, "verify")[1] is None
    refuted = [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, SMALLER, SHORT), (ANY_SIZE, SMALLER, SHORT), (ANY_SIZE, APPROVED, SHORT)]
    assert simulated.ran == [*refuted, (LISTED, APPROVED, LISTED_TRY)] and simulated.gate.search.end is SearchEnd.NOT_SHOWN
    simulated.ran.clear()
    assert run_for_the_verdict(simulated.gate, "pointers")[1] is None and simulated.ran == [(LISTED, APPROVED, FULL)]
    simulated.needs_s[LISTED, APPROVED] = MEMORY
    simulated.ran.clear()
    assert run_for_the_verdict(simulated.gate, "pointers")[1] is not None and SMALLER not in {bounds for _, bounds, _ in simulated.ran}


@pytest.mark.parametrize("claim, last", [(FAILS, []), (HOLDS, [(LISTED, APPROVED, FULL)])], ids=["an error within a few rounds", "no error within a few rounds"])
def test_a_few_rounds_come_first_where_a_loop_needs_more_than_its_approved_bound(program, claim, last):
    simulated = program(_needs(NEVER, 2, 9, 1), arrays_s=0.0, is_found_after_a_limit=True, needs_more_than_approved=True, needed_bound=2 * UNWIND, claim=claim)
    run, problem = run_for_the_verdict(simulated.gate, "verify")
    assert problem is None and simulated.ran == [(ANY_SIZE, APPROVED, SHORT), (ANY_SIZE, APPROVED, FULL), (ANY_SIZE, SMALLER, FULL), *last]
    assert run.smaller == ({LOOP: 8} if claim == FAILS else {})
    assert simulated.gate.smaller_bounds == run.smaller and [result["status"] for result in run.output.results] == [claim, FAILS]
