from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

import pytest
from loop_bounds_support import ENDED, UNWIND, Program, command, cut_at_the_bound, ended, message, printed, searched, unwinding_results, verification

from leanc.backends.cbmc import loop_bounds
from leanc.backends.cbmc.loop_bounds import (
    BoundsSearch,
    MetLoop,
    MetLoops,
    SearchBeside,
    SearchEnd,
    entries_without_effect,
    loop_of_property,
    met_loops,
    open_loops,
)
from leanc.backends.cbmc.loop_remedies import remedy_for_the_loops
from leanc.backends.cbmc.output import interpret_output
from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.run_ahead import Command
from leanc.foundation.runner import ProcResult
from leanc.rules.library_models import LOOP_OF_THE_ARRAY_CHECK, LOOP_OF_THE_TEXT_CHECK


def test_the_loops_cut_at_their_bound_are_told_from_those_that_symex_only_met():
    texts = [message("f.0", cut=False), message("f.0", cut=True, iteration=9), message("g.1", cut=False, iteration=5), message("g.1", cut=False)]
    texts += [message("down$link1", cut=True, iteration=4), message("down", cut=True, iteration=7)]
    cut = {"f.0": MetLoop("src/a b.c:7", 9), "down": MetLoop("", 7)}
    assert met_loops([*texts, ENDED]) == MetLoops(cut, end_by_themselves=frozenset({"g.1"}))
    assert met_loops(texts) == MetLoops(cut, {"g.1": MetLoop("src/a b.c:7", 5)})
    assert met_loops(["Starting Bounded Model Checking"]) == MetLoops({})


@pytest.mark.parametrize(
    ("property_id", "loop"),
    [
        ("f.unwind.3", "f.3"),
        ("down.recursion", "down"),
        ("down$link1.recursion", "down$link1"),
        ("a.unwind.0.unwind.1", "a.unwind.0.1"),
        ("main.assertion.1", ""),
    ],
)
def test_the_loop_of_an_unwinding_assertion(property_id, loop):
    assert loop_of_property(property_id) == loop


def test_each_loop_gets_the_least_step_that_is_enough_and_never_more_than_its_approved_bound():
    program = Program({"f.0": 9, "g.1": 3, "main.0": 2, "down": 1, "up": 5})
    search = searched(program, verification(), *program.needs)
    assert search.end is SearchEnd.FOUND
    assert search.tried == {"f.0": 16, "g.1": 3, "main.0": 2, "down": 2, "up": 6}
    assert search.too_small == {"f.0": 8, "g.1": 2, "up": 4}
    assert program.asked[0] == dict.fromkeys(program.needs, 2)


def test_a_bound_stops_at_the_entry_of_the_user_and_an_entry_above_unwind_counts_too():
    program = Program({"f.0": 5, "g.0": 12, "down": 3})
    config = verification(4, f__0=5, g__0=13, down=3)
    search = searched(program, config, *program.needs)
    assert search.end is SearchEnd.NOT_LOWER and search.tried == {"f.0": 5, "g.0": 13, "down": 3}
    assert max(asked["f.0"] for asked in program.asked) == 5
    assert searched(Program({"f.0": 5, "g.0": 12}), verification(20, f__0=9), "f.0", "g.0").tried == {"f.0": 6, "g.0": 16}


def test_the_loops_of_inserted_checks_stop_at_the_bound_that_their_texts_give_them():
    config = verification(4, puts__0=42)
    program = Program({LOOP_OF_THE_TEXT_CHECK: 30, LOOP_OF_THE_ARRAY_CHECK: 7})
    search = searched(program, config, *program.needs)
    assert search.approved(LOOP_OF_THE_TEXT_CHECK) == 42 and search.approved(LOOP_OF_THE_ARRAY_CHECK) == 7
    assert search.end is SearchEnd.FOUND and search.tried == {LOOP_OF_THE_TEXT_CHECK: 32}


def test_a_loop_that_needs_more_than_its_approved_bound_ends_the_search_and_is_named():
    search = searched(Program({"f.0": 7, "g.0": 2}), verification(6), "f.0", "g.0")
    assert search.end is SearchEnd.NOT_ENOUGH and search.needs_more == ("f.0",) and search.smaller == {"g.0": 2}


def test_the_other_loops_are_raised_to_their_need_beside_one_that_needs_more_than_its_approved_bound():
    search = searched(Program({"f.0": 9, "g.0": 5, "down": 3}), verification(f__0=3, down=3), "f.0", "g.0", "down")
    assert search.end is SearchEnd.NOT_ENOUGH and search.needs_more == ("f.0",) and search.smaller == {"g.0": 6}
    assert search.with_few_rounds == {}
    longer = searched(Program({"f.0": 99, "g.0": 5}), verification(), "f.0", "g.0")
    assert longer.end is SearchEnd.NOT_ENOUGH and longer.with_few_rounds == {"f.0": 8, "g.0": 6} and longer.smaller == {"g.0": 6}


def test_the_bounds_of_a_search_without_an_end_are_not_used():
    search = searched(Program({"f.0": 9}), verification(), "f.0", rounds=2)
    assert search.end is None and search.tried and search.smaller == {} and search.is_answering
    assert {end: bool(replace(search, end=end).smaller) for end in SearchEnd} == {end: end in (SearchEnd.FOUND, SearchEnd.NOT_ENOUGH) for end in SearchEnd}
    assert not replace(search, keeps_others_small=True).is_answering and not replace(search, rounds=[]).is_answering


def test_a_loop_that_appears_only_after_another_bound_was_raised_joins_the_search():
    program = Program({"f.0": 6, "f.1": 3}, behind={"f.1": ("f.0", 6)})
    search = searched(program, verification(), "f.0")
    assert search.end is SearchEnd.FOUND and search.tried == {"f.0": 6, "f.1": 3}
    assert [asked["f.1"] for asked in program.asked] == [UNWIND] * 4 + [2, 3] and program.asked[-1]["f.0"] == 6


class Explodes(Program):
    def __call__(self, command: Command, *_: object) -> ProcResult:
        answered = super().__call__(command)
        is_too_large = self.bound(command.argv, "g.0") > 9
        return replace(answered, stdout=answered.stdout[:-1], timed_out=self.runs_out_of_time) if is_too_large else answered

    runs_out_of_time = True


@pytest.mark.parametrize("runs_out_of_time", [True, False])
def test_a_round_without_an_answer_makes_the_next_ones_keep_unknown_loops_small(runs_out_of_time):
    program = Explodes({"f.0": 6, "g.0": 5}, behind={"g.0": ("f.0", 3)})
    program.runs_out_of_time = runs_out_of_time
    search = searched(program, verification(), "f.0")
    assert [asked["g.0"] for asked in program.asked] == [UNWIND, 2, 2, 3, 4, 6]
    assert search.end is SearchEnd.FOUND and search.tried == {"f.0": 6, "g.0": 6}


def test_a_loop_that_ends_by_itself_keeps_its_approved_bound_until_it_is_cut():
    program = Program({"f.0": 6, "g.0": 5}, behind={"g.0": ("f.0", 6)})
    search = SearchBeside(command(verification()), verification()).search()
    assert search.start(replace(cut_at_the_bound("f.0"), end_by_themselves=frozenset({"g.0"})))
    search.keeps_others_small = True
    while search.end is None:
        search.one_round(program, 10)
    assert program.asked[0] == {"f.0": 2, "g.0": UNWIND} and program.asked[4:] == [{"f.0": 6, "g.0": bound} for bound in (2, 3, 4, 6)]
    assert search.end is SearchEnd.FOUND and search.tried == {"f.0": 6, "g.0": 6}


def test_no_round_exceeds_an_approved_bound_below_the_first_one():
    program = Program({"f.0": 1, "g.0": 1, "main.0": 3})
    assert searched(program, verification(9, f__0=1), "main.0").tried == {"g.0": 2, "main.0": 3} and {asked["f.0"] for asked in program.asked} == {1}
    assert BoundsSearch(command(verification(1)), verification(1), keeps_others_small=True)._bounds_of_a_round() == ["--unwind", "1"]
    assert searched(Program({"f.0": 1}), verification(1), "f.0").end is SearchEnd.NOT_LOWER


def test_both_functions_of_a_mutual_recursion_are_raised():
    program = Program({"even": 3, "odd": 5}, behind={"odd": ("even", 3)})
    assert searched(program, verification(), "even").tried == {"even": 3, "odd": 6}


def test_a_recursion_that_a_round_did_not_reach_keeps_its_small_bound():
    program = Program({"f.0": 4, "down": 3}, behind={"down": ("f.0", 4)})
    search = searched(program, verification(), "f.0", "down")
    assert [asked["down"] for asked in program.asked] == [2, 2, 2, 3] and search.tried == {"f.0": 4, "down": 3}


@pytest.mark.parametrize(
    ("needs", "found"),
    [
        ({"f.0": 3, "f$link1.0": 6}, {"f.0": 3, "f$link1.0": 6}),
        ({"f.0": 6, "f$link1.0": 3}, {"f.0": 6, "f$link1.0": 3}),
        ({"down": 3, "down$link1": 6}, {"down": 3, "down$link1": 6}),
        ({"down$link1": 6}, {"down$link1": 6}),
    ],
)
def test_functions_of_one_name_in_two_files_are_raised_each_on_its_own(needs, found):
    search = searched(Program(needs), verification(), *needs)
    assert search.end is SearchEnd.FOUND and search.tried == found
    assert all(search.too_small[loop] == bound - (1 if bound < 5 else 2) for loop, bound in found.items())


def test_the_entry_of_one_function_is_no_bound_of_another_with_its_name():
    config = verification(8, f__0=3, down=2)
    needs = {"f.0": 3, "f$link1.0": 7, "down$link1": 5}
    search = searched(Program(needs), config, "f$link1.0", "down$link1")
    assert search.end is SearchEnd.FOUND and search.tried == {"down$link1": 6} and search.too_small["f$link1.0"] == 6
    beyond = searched(Program({**needs, "f$link1.0": 9}), config, "f$link1.0")
    assert beyond.end is SearchEnd.NOT_ENOUGH and beyond.needs_more == ("f$link1.0",)


class OfAHeader(Program):
    def __call__(self, command: Command, *_: object) -> ProcResult:
        return ended(super().__call__(command).stdout.replace("src/c.c", "src/a b.c"), self.cost_s)


def test_two_loops_of_one_name_and_one_place_cannot_be_told_and_are_raised_together():
    needs = {"f.0": 2, "f$link1.0": 4}
    search = searched(OfAHeader(needs), verification(), *needs)
    assert search.tried == {"f.0": 4, "f$link1.0": 4} and search.too_small == {}
    config = verification(12, f__0=3)
    assert searched(OfAHeader({"f.0": 3, "f$link1.0": 6}), config, *needs).tried == {"f$link1.0": 6}
    beyond = searched(OfAHeader({"f.0": 3, "f$link1.0": 13}), config, *needs)
    assert beyond.end is SearchEnd.NOT_ENOUGH and beyond.needs_more == ("f$link1.0", "f.0")
    told = remedy_for_the_loops(MetLoops({}), beyond, {}) or ""
    assert "one of f$link1.0 or f.0 needs more than its bound of 3 or 12" in told and '{"f$link1.0": 24, "f.0": 6}' in told


def output_of_results(results: list[dict], *texts: str):
    return interpret_output(printed([*texts, ENDED], results))


def test_another_text_gets_the_found_bounds_as_a_guess_and_no_conclusion_about_the_first_one():
    found = searched(Program({"f.0": 4, "g.0": 3}), verification(), "f.0", "g.0")
    guess = found.for_another_text()
    assert (guess.end, guess.smaller, guess.too_small) == (SearchEnd.FOUND, {"f.0": 4, "g.0": 3}, {}) and found.too_small == {"f.0": 3, "g.0": 2}
    refuted = searched(Program({"f.0": 99, "g.0": 5}), verification(), "f.0", "g.0")
    assert refuted.needs_more == ("f.0",) and refuted.too_small["f.0"] == UNWIND and refuted.rounds and not refuted.for_another_text().rounds
    again = SearchBeside(command(verification()), verification(), refuted.for_another_text()).search()
    assert (again.end, again.tried, again.needs_more, again.too_small, again.is_answering) == (None, {"g.0": 6}, (), {}, False)
    program = Program({"f.0": 3, "g.0": 5})
    while again.end is None:
        again.one_round(program, 10)
    assert (again.end, again.tried, again.too_small) == (SearchEnd.FOUND, {"f.0": 3, "g.0": 6}, {"f.0": 2})


def test_a_run_that_refutes_its_bounds_tells_the_search_where_to_go_on():
    search = replace(searched(Program({"f.0": 4, "g.0": 3}), verification(), "f.0", "g.0"), needs_more=("h.0",))
    refuting = output_of_results(unwinding_results({"f.0": False, "g.0": True}), message("f.0", cut=True), message("g.0", cut=True))
    goes_on = search.after_a_run_at_its_bounds(refuting)
    assert (goes_on.end, goes_on.tried, goes_on.too_small, goes_on.needs_more) == (None, {"f.0": 6, "g.0": 3}, {"f.0": 4, "g.0": 2}, ())
    assert (search.end, search.tried, search.too_small) == (SearchEnd.FOUND, {"f.0": 4, "g.0": 3}, {"f.0": 3, "g.0": 2})


@pytest.mark.parametrize("status", ["UNKNOWN", "ERROR", "FAILURE", None])
def test_every_status_but_success_leaves_a_loop_open(status):
    results = [{"property": "f.unwind.0", "status": status}, {"property": "f.unwind.1", "status": "SUCCESS"}, {"property": "f.assertion.1", "status": status}]
    [found] = open_loops(output_of_results(results))
    assert str(found) == "f.0" and found.is_violated == (status == "FAILURE")


@pytest.mark.parametrize("status", ["UNKNOWN", "ERROR", None])
def test_only_a_violated_assertion_says_that_a_loop_needs_more(status):
    results = [{"property": "f.unwind.0", "status": status}]
    search = searched(lambda command: ended(printed([message("f.0", cut=True), ENDED], results)), verification(6), "f.0")
    assert search.end is SearchEnd.NO_ANSWER and search.too_small == {} and search.needs_more == ()


def test_an_entry_for_a_recursion_is_reported_when_only_another_function_of_its_name_calls_itself():
    second = output_of_results(unwinding_results({"down$link1": True}), message("down", cut=True))
    [told] = entries_without_effect(second, {"down": 3, "f.0": 4})
    assert "function identifier down provided with unwindset does not match the recursion that CBMC cut" in told and "that is down$link1" in told
    assert entries_without_effect(second, {"down$link1": 3}) == []
    both = output_of_results(unwinding_results({"down": True, "down$link1": True}), message("down", cut=True))
    ends_by_itself = output_of_results([], message("down", cut=False))
    assert entries_without_effect(both, {"down": 3}) == entries_without_effect(ends_by_itself, {"down": 3}) == []
    assert "CBMC met no call of up() inside up()" in entries_without_effect(both, {"up": 3})[0]


@pytest.mark.parametrize(
    "stdout",
    ["", "not json", printed([ENDED], None), printed([ENDED], None, "failure"), printed([ENDED], [{"property": "other.unwind.4", "status": "FAILURE"}])],
    ids=["nothing", "no json", "no result", "a failure without a result", "an unknown loop"],
)
def test_an_answer_that_cannot_be_read_finds_no_bounds(stdout):
    search = searched(lambda command: ended(stdout), verification(), "f.0")
    assert search.end is SearchEnd.NO_ANSWER and len(search.rounds) <= 2


def test_loops_that_end_by_themselves_get_no_bound():
    without_a_loop = searched(lambda command: ended(printed([ENDED], None, "success")), verification(), "f.0")
    assert without_a_loop.end is SearchEnd.NOT_LOWER and without_a_loop.tried == {}
    assert remedy_for_the_loops(cut_at_the_bound("f.0"), without_a_loop, {}) is None
    program = Program({"f.0": 3, "g.0": 5}, behind={"g.0": ("f.0", UNWIND)})
    assert searched(program, verification(), "f.0", "g.0").tried == {"f.0": 3}


def test_the_bounds_do_not_depend_on_the_loops_that_were_known_at_the_start():
    needs = {"f.0": 9, "f.1": 3, "g.0": 7, "down": 4}
    found = [searched(Program(needs, behind={"f.1": ("f.0", 9), "g.0": ("f.1", 3)}), verification(), *known) for known in (["f.0"], ["down", "g.0"], needs)]
    assert [search.tried for search in found] == [{"f.0": 16, "f.1": 3, "g.0": 8, "down": 4}] * 3


def test_a_round_that_reaches_its_limit_says_nothing_about_the_loops():
    search = SearchBeside(command(verification()), verification()).search()
    search.start(cut_at_the_bound("f.0"))
    for next_round_is_long in (False, True):
        search.one_round(lambda command: ended("", 3.0, timed_out=True), 3.0)
        assert search.end is None and search.tried == {"f.0": 2} and (search.next_round_s > 3) == next_round_is_long


def output_of(*texts: str) -> bytearray:
    return bytearray(printed(texts, None).encode())


def looked_at(program: Program, cpu_times: Iterable[float], output: bytearray):
    look = SearchBeside(command(verification()), verification()).begin(program)
    meter = CpuMeter(1, 0.0)
    for cpu_s in cpu_times:
        if look(output, replace(meter, sampled_s=cpu_s)):
            return look, cpu_s
    return look, None


def test_the_search_starts_after_the_first_look_and_ends_the_run_only_with_smaller_bounds():
    cut = output_of(message("f.0", cut=True), ENDED)
    seconds = [step / 4 for step in range(200)]
    look, stopped_at = looked_at(Program({"f.0": 3}), seconds, cut)
    assert look.ends_the_run and stopped_at is not None and stopped_at >= loop_bounds.FIRST_LOOK_S
    look, stopped_at = looked_at(Program({"f.0": UNWIND}), seconds, cut)
    assert stopped_at is None and look.told.end is SearchEnd.NOT_LOWER and not look.ends_the_run
    look, stopped_at = looked_at(Program({"f.0": 3}), seconds, output_of(message("f.0", cut=False), ENDED))
    assert stopped_at is None and not look.told.rounds


@pytest.mark.parametrize(
    ("needs", "other_rounds", "has_unrolled", "goes_on"),
    [
        ({"f.0": 3, "g.0": UNWIND, "h.0": UNWIND}, 0, True, True),
        ({"f.0": 3, "g.0": UNWIND, "h.0": UNWIND}, 1, True, False),
        ({"f.0": 3, "g.0": UNWIND, "h.0": UNWIND}, 0, False, False),
        ({"f.0": 3, "g.0": 3, "h.0": UNWIND, "i.0": UNWIND}, 0, True, False),
    ],
    ids=["one of three loops", "a quarter of the rounds saved", "still unrolling", "two of four loops"],
)
def test_bounds_that_would_save_little_do_not_end_the_run_and_are_kept(needs, other_rounds, has_unrolled, goes_on):
    texts = [*(message(loop, cut=True) for loop in needs), *[message("k.0", cut=False)] * other_rounds, *[ENDED] * has_unrolled]
    look, stopped_at = looked_at(Program(needs), [step / 4 for step in range(200)], output_of(*texts))
    assert look.told.end is SearchEnd.FOUND and look.told.smaller == {loop: 3 for loop, rounds in needs.items() if rounds == 3}
    assert (stopped_at is None) == goes_on == (not look.ends_the_run)


def test_a_run_that_cannot_succeed_ends_however_little_the_bounds_save():
    needs = {"f.0": 3, "g.0": UNWIND, "h.0": 2 * UNWIND}
    look, stopped_at = looked_at(Program(needs), [step / 4 for step in range(200)], output_of(*(message(loop, cut=True) for loop in needs), ENDED))
    assert look.told.end is SearchEnd.NOT_ENOUGH and look.told.smaller == {"f.0": 3} and look.ends_the_run and stopped_at is not None


def test_the_search_never_uses_more_than_its_share_of_the_run():
    program = Program({"f.0": 38, "g.0": 39, "h.0": 40}, cost_s=1.0)
    for run_s in (3, 10, 40):
        program.limits.clear()
        look, _ = looked_at(program, [step / 4 for step in range(4 * run_s)], output_of(message("f.0", cut=True), ENDED))
        allowed_s = loop_bounds.FREE_SEARCH_S + loop_bounds.SHARE_OF_THE_RUN * run_s
        assert 0 < look.used_s <= allowed_s and max(program.limits) <= allowed_s


def test_the_search_gets_a_part_of_the_memory():
    assert SearchBeside(command(verification()), verification()).search().command.limits.memory_mb == 4096 // loop_bounds.SHARE_OF_THE_MEMORY
