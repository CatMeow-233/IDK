from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import replace

import pytest

from leanc.backends.cbmc import loop_bounds
from leanc.backends.cbmc.argv import unwind_args
from leanc.backends.cbmc.loop_bounds import BoundsSearch, SearchBeside, SearchEnd, MetLoops, loop_of_property, loops_not_shown_to_end, met_loops
from leanc.backends.cbmc.loop_remedies import remedy_for_the_loops
from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.run_ahead import Command
from leanc.foundation.runner import Limits, ProcResult, minimal_env
from leanc.rules.library_models import LOOP_OF_THE_ARRAY_CHECK, LOOP_OF_THE_TEXT_CHECK
from leanc.specs.model import VerificationConfig

ENDED = "size of program expression: 90 steps"
UNWIND = 40


def verification(unwind: int = UNWIND, **unwindset: int) -> VerificationConfig:
    return VerificationConfig(harness="h.c", unwind=unwind, unwindset={name.replace("__", "."): bound for name, bound in unwindset.items()})


def message(loop: str, *, cut: bool, iteration: int = 3) -> str:
    kind, place = ("loop", f" file src/a b.c line 7 function {loop.partition('.')[0]} thread 0") if "." in loop else ("recursion", "")
    return f"{'Not unwinding' if cut else 'Unwinding'} {kind} {loop} iteration {iteration}{place}"


def printed(texts: Iterable[str], results: Sequence[dict] | None, status: str = "") -> str:
    messages: list[dict] = [{"program": "CBMC 5.95.1 (cbmc-5.95.1)"}, *({"messageText": text, "messageType": "STATUS-MESSAGE"} for text in texts)]
    messages += [{"result": list(results)}] if results is not None else []
    return json.dumps(messages + ([{"cProverStatus": status}] if status else []))


def ended(stdout: str, cpu_s: float = 0.1, *, timed_out: bool = False) -> ProcResult:
    return ProcResult([], "/", 0, None, timed_out, False, cpu_s, stdout, "", cpu_s=cpu_s)


class Program:
    def __init__(self, needs: dict[str, int], behind: dict[str, tuple[str, int]] | None = None, cost_s: float = 0.1):
        self.needs, self.behind, self.cost_s = needs, behind or {}, cost_s
        self.asked: list[dict[str, int]] = []
        self.limits: list[float] = []

    def bound(self, argv: Sequence[str], loop: str) -> int:
        given = argv[argv.index("--unwindset") + 1].split(",") if "--unwindset" in argv else []
        bounds = {name: int(value) for name, _, value in (entry.rpartition(":") for entry in given)}
        return bounds.get(loop, int(argv[argv.index("--unwind") + 1]))

    def __call__(self, command: Command, *_: object) -> ProcResult:
        argv = command.argv
        self.asked.append({loop: self.bound(argv, loop) for loop in self.needs})
        self.limits.append(command.limits.timeout_s)
        met = [loop for loop in self.needs if loop not in self.behind or self.bound(argv, self.behind[loop][0]) >= self.behind[loop][1]]
        texts = [message(loop, cut=True, iteration=self.bound(argv, loop)) for loop in met]
        results = [
            {"property": f"{loop.replace('.', '.unwind.')}" if "." in loop else f"{loop}.recursion", "status": status}
            for loop in met
            if (status := "SUCCESS" if self.bound(argv, loop) >= self.needs[loop] else "FAILURE")
        ]
        return ended(printed([*texts, ENDED], results), self.cost_s)


def command(config: VerificationConfig) -> Command:
    argv = ("cbmc", "h.i", *unwind_args(config), "--unwinding-assertions", "--json-ui")
    return Command(argv, "/", Limits(timeout_s=60, memory_mb=4096), minimal_env())


def searched(program: Program, config: VerificationConfig, *loops: str, rounds: int = 40) -> BoundsSearch:
    search = SearchBeside(command(config), config).search()
    assert search.start(MetLoops(dict.fromkeys(loops, '')))
    for _ in range(rounds):
        if search.end is None:
            search.one_round(program, 10)
    return search


def test_only_loops_cut_at_the_bound_count_once_symex_has_ended():
    texts = [message("f.0", cut=False), message("f.0", cut=True), message("g.1", cut=False), message("down", cut=True)]
    assert met_loops([*texts, ENDED]) == MetLoops({"f.0": "src/a b.c:7", "down": ""}, frozenset({"g.1"}))
    assert met_loops(texts) == MetLoops({"f.0": "src/a b.c:7", "g.1": "src/a b.c:7", "down": ""})
    assert met_loops(["Starting Bounded Model Checking"]) == MetLoops({})


@pytest.mark.parametrize(
    ("property_id", "loop"),
    [("f.unwind.3", "f.3"), ("down.recursion", "down"), ("down$link1.recursion", "down"), ("a.unwind.0.unwind.1", "a.unwind.0.1"), ("main.assertion.1", "")],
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
    assert search.end is SearchEnd.NOT_ENOUGH and search.needs_more == "f.0"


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
    assert search.start(MetLoops({"f.0": ""}, frozenset({"g.0"})))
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


def test_two_static_functions_of_one_name_share_the_property_and_are_raised_together():
    class Linked(Program):
        def __call__(self, command: Command, *_: object) -> ProcResult:
            enough = min(self.bound(command.argv, loop) for loop in ("f.0", "f$link1.0")) >= 4
            texts = [message("f.0", cut=True), message("f$link1.0", cut=True), ENDED]
            return ended(printed(texts, [{"property": "f.unwind.0", "status": "SUCCESS" if enough else "FAILURE"}]))

    assert searched(Linked({"f.0": 4}), verification(), "f.0", "f$link1.0").tried == {"f.0": 4, "f$link1.0": 4}


@pytest.mark.parametrize("status", ["UNKNOWN", "ERROR", "FAILURE", None])
def test_every_status_but_success_asks_for_more(status):
    results = [{"property": "f.unwind.0", "status": status}, {"property": "f.unwind.1", "status": "SUCCESS"}, {"property": "f.assertion.1", "status": status}]
    assert loops_not_shown_to_end(results) == ["f.0"]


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
    assert remedy_for_the_loops({"f.0": "src/m.c:7"}, without_a_loop, {}) is None
    program = Program({"f.0": 3, "g.0": 5}, behind={"g.0": ("f.0", UNWIND)})
    assert searched(program, verification(), "f.0", "g.0").tried == {"f.0": 3}


def test_the_bounds_do_not_depend_on_the_loops_that_were_known_at_the_start():
    needs = {"f.0": 9, "f.1": 3, "g.0": 7, "down": 4}
    found = [searched(Program(needs, behind={"f.1": ("f.0", 9), "g.0": ("f.1", 3)}), verification(), *known) for known in (["f.0"], ["down", "g.0"], needs)]
    assert [search.tried for search in found] == [{"f.0": 16, "f.1": 3, "g.0": 8, "down": 4}] * 3


def test_a_round_that_reaches_its_limit_says_nothing_about_the_loops():
    search = SearchBeside(command(verification()), verification()).search()
    search.start(MetLoops({"f.0": ""}))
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


def test_the_search_never_uses_more_than_its_share_of_the_run():
    program = Program({"f.0": 38, "g.0": 39, "h.0": 40}, cost_s=1.0)
    for run_s in (3, 10, 40):
        program.limits.clear()
        look, _ = looked_at(program, [step / 4 for step in range(4 * run_s)], output_of(message("f.0", cut=True), ENDED))
        allowed_s = loop_bounds.FREE_SEARCH_S + loop_bounds.SHARE_OF_THE_RUN * run_s
        assert 0 < look.used_s <= allowed_s and max(program.limits) <= allowed_s


def test_the_search_gets_a_part_of_the_memory():
    assert SearchBeside(command(verification()), verification()).search().command.limits.memory_mb == 4096 // loop_bounds.SHARE_OF_THE_MEMORY


def remedy(end: SearchEnd | None, tried: dict[str, int], *, too_small: dict[str, int] | None = None, smaller: dict[str, int] | None = None, rounds: int = 1) -> str:
    search = BoundsSearch(command(verification()), verification(), tried, [ended("")] * rounds, end, needs_more="f.0", too_small=too_small or {})
    return remedy_for_the_loops({"f.0": "src/m.c:7", "down": ""}, search, smaller or {}) or ""


def test_the_remedies_name_the_loops_the_bounds_and_the_entry_that_helps():
    still_open = remedy(None, {"f.0": 6, "down": 2}, too_small={"f.0": 4, "down": 1})
    assert "f.0 at src/m.c:7, 40 times" in still_open and "down() (it calls itself), 40 times" in still_open
    assert "too small were down: 1, f.0: 4" in still_open and 'verification.unwindset: {"f.0": 9}' in still_open and "new approval" in still_open
    assert "did not try smaller bounds" in remedy(None, {}, rounds=0) and "no answer there either" in remedy(SearchEnd.NO_ANSWER, {"f.0": 2})
    more = remedy(SearchEnd.NOT_ENOUGH, {"f.0": 40})
    assert "f.0 needs more than its bound of 40" in more and 'verification.unwindset: {"f.0": 80}' in more
    assert "no smaller entry" in remedy(SearchEnd.NOT_LOWER, {"f.0": 40}) and "f.0: 40" in remedy(SearchEnd.NOT_LOWER, {"f.0": 40})
    used = remedy(SearchEnd.FOUND, {"f.0": 3}, smaller={"f.0": 3})
    assert "f.0: 3" in used and "no entry in verification.unwindset helps" in used
    assert remedy_for_the_loops({}, None, {}) is None


def test_the_remedy_for_a_recursion_gives_an_entry_with_the_name_of_the_function():
    search = BoundsSearch(command(verification()), verification(), {"down": 2}, [ended("")])
    text = remedy_for_the_loops({"down": ""}, search, {}) or ""
    assert 'verification.unwindset: {"down": 3} for a function that calls itself at most 3 levels deep' in text
