from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple

import pytest
from front_end_words_support import run_in
from record_layout_support import HARNESS, layout_project, tally_source

from leanc.backends.cbmc import block_size_search, exact_stores, gate_state, known_objects, known_zeros, run_cbmc, verdict_runs
from leanc.backends.cbmc.arbitrary_values import ArbitraryValue
from leanc.backends.cbmc.argv import CHECK_FLAGS, SHOW_BYTE_OPERATIONS, VERIFY_MODES
from leanc.backends.cbmc.execution import ToolProblem, execute_cbmc
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import BLOCK_SIZE_CHECK, NO_LISTED_SIZES, WRONG_BLOCK_SIZE, LibraryModels
from leanc.backends.cbmc.listed_blocks import OTHER_SIZE_CHECK, FoundSizes
from leanc.backends.cbmc.lost_stores import names_a_byte_twice
from leanc.backends.cbmc.program_inputs import ProgramInputs
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL, OUTSIDE_THE_NAMED_ARRAY
from leanc.rules.union_arrays import LONG_ARRAY_IN_A_UNION
from leanc.toolchain.tools import find_cbmc

ALREADY_OVER, BY_SIZE = 0.001, "heap blocks whose size"
HOLDS, FAILS = "SUCCESS", "FAILURE"
CLAIM = {"property": "main.assertion.1", "description": "assertion x > 0", "status": HOLDS}
SIZE = {"property": "malloc.assertion.1", "description": BLOCK_SIZE_CHECK, "status": HOLDS}
COMPLETE = {"property": "leanc_library_other_size.assertion.1", "description": OTHER_SIZE_CHECK, "status": HOLDS}
WITH_ANY_SIZE, BY_LISTED_SIZE = "any size", "by size"
OUT_OF_MEMORY = "SAT checker ran out of memory"


def _results(*checks: dict, **changed: str) -> list[dict]:
    return [CLAIM, *(check | changed for check in checks)]


@pytest.fixture
def gate(tmp_path, monkeypatch) -> CbmcGate:
    gate = CbmcGate.start(layout_project(tmp_path, source=tally_source("")))
    gate.inputs = ProgramInputs(as_preprocessed=(), verify=(), vacuity=(), sites=())
    gate.models = LibraryModels(("malloc",), WITH_ANY_SIZE, with_blocks_by_size=lambda sizes: BY_LISTED_SIZE)
    monkeypatch.setattr(block_size_search, "_found_sizes", lambda *_: FoundSizes({"malloc": (1, 2)}, 1))
    monkeypatch.setattr(verdict_runs, "long_union_problem_in", lambda *_: None)
    return gate


def _answers(monkeypatch, answers: list[list[dict] | Outcome]) -> list[tuple[str, str]]:
    asked = []

    def execute_checked(gate, mode, limits):
        asked.append((mode, gate.models.text))
        answer = answers.pop(0)
        stopped = isinstance(answer, Outcome)
        output = SimpleNamespace(results=None if stopped else answer, messages=[], error_texts=lambda: [OUT_OF_MEMORY] * stopped)
        run = SimpleNamespace(proc=SimpleNamespace(timed_out=answer is Outcome.TIMEOUT, stderr=""), output=output)
        return run, ToolProblem(answer, OUT_OF_MEMORY) if stopped else None

    monkeypatch.setattr(CbmcGate, "execute_checked", execute_checked)
    return asked


OF_ANY_SIZE = {
    "complete": ([_results(SIZE)], [WITH_ANY_SIZE], None),
    "no size check": ([_results()], [WITH_ANY_SIZE], WRONG_BLOCK_SIZE),
    "a wrong size": ([_results(SIZE, status=FAILS)], [WITH_ANY_SIZE], WRONG_BLOCK_SIZE),
    "too long, then by size": ([Outcome.TIMEOUT, _results(SIZE, COMPLETE)], [WITH_ANY_SIZE, BY_LISTED_SIZE], None),
    "too long, then an incomplete list": (
        [Outcome.TIMEOUT, _results(SIZE, COMPLETE | {"status": FAILS}), _results(SIZE)], [WITH_ANY_SIZE, BY_LISTED_SIZE, WITH_ANY_SIZE], None,
    ),
    "too long, then a list without its check": ([Outcome.TIMEOUT, _results(SIZE), _results(SIZE)], [WITH_ANY_SIZE, BY_LISTED_SIZE, WITH_ANY_SIZE], None),
    "too long, then no size check beside the list": (
        [Outcome.TIMEOUT, _results(COMPLETE), _results(SIZE)], [WITH_ANY_SIZE, BY_LISTED_SIZE, WITH_ANY_SIZE], None,
    ),
}


@pytest.mark.parametrize("name", OF_ANY_SIZE)
@pytest.mark.parametrize("mode", VERIFY_MODES)
def test_every_run_for_the_verdict_counts_only_with_the_sizes_of_its_blocks(gate, monkeypatch, mode, name):
    answers, texts, problem = OF_ANY_SIZE[name]
    asked = _answers(monkeypatch, list(answers))
    run, found = verdict_runs.run_for_the_verdict(gate, mode)
    assert asked == [(mode, text) for text in texts] and (found and found.summary) == problem
    assert problem is not None or run.output.results == [CLAIM]


@pytest.mark.parametrize("mode", VERIFY_MODES)
@pytest.mark.parametrize("answers, texts", [
    ([_results(SIZE, COMPLETE)], [BY_LISTED_SIZE]),
    ([_results(SIZE, COMPLETE, status=FAILS), _results(SIZE)], [BY_LISTED_SIZE, WITH_ANY_SIZE]),
    ([_results(SIZE), _results(SIZE)], [BY_LISTED_SIZE, WITH_ANY_SIZE]),
], ids=["complete", "incomplete", "no check of the list"])
def test_a_list_that_an_earlier_run_found_must_be_complete_in_a_later_one_too(gate, monkeypatch, mode, answers, texts):
    gate.models = LibraryModels(("malloc",), BY_LISTED_SIZE, of_any_size=LibraryModels(("malloc",), WITH_ANY_SIZE))
    asked = _answers(monkeypatch, list(answers))
    run, problem = verdict_runs.run_for_the_verdict(gate, mode)
    assert problem is None and run.output.results == [CLAIM] and asked == [(mode, text) for text in texts]
    assert gate.details["notes"] == [NO_LISTED_SIZES] * (len(texts) - 1)


@pytest.mark.parametrize("by_size, listed_try_s, tries", [
    (Outcome.ERROR, 0.5, 1), (_results(SIZE), 0.5, 1), (Outcome.TIMEOUT, 0.5, 2), (Outcome.TIMEOUT, 2.0, 1),
], ids=["out of memory", "an incomplete list", "a short try", "a try with the full limit"])
def test_only_a_short_try_by_size_that_took_too_long_is_made_again(gate, monkeypatch, by_size, listed_try_s, tries):
    monkeypatch.setattr(block_size_search, "FIRST_TRY_S", ALREADY_OVER)
    monkeypatch.setattr(block_size_search, "LISTED_TRY_S", listed_try_s)
    gate.limits = replace(gate.limits, timeout_s=1.0)
    asked = _answers(monkeypatch, [Outcome.TIMEOUT, by_size, Outcome.TIMEOUT, Outcome.TIMEOUT])
    _, problem = verdict_runs.run_for_the_verdict(gate, "verify")
    assert problem is not None and problem.outcome is Outcome.TIMEOUT
    assert [text for _, text in asked] == [WITH_ANY_SIZE, BY_LISTED_SIZE, WITH_ANY_SIZE, BY_LISTED_SIZE][: 2 + tries]


@pytest.mark.parametrize("mode", VERIFY_MODES)
@pytest.mark.parametrize("listed, counts", [(_results(SIZE, COMPLETE), True), (_results(SIZE), False), (Outcome.TIMEOUT, False)], ids=["complete", "incomplete", "too long"])
def test_a_record_that_cbmc_cannot_read_is_read_in_blocks_of_the_listed_sizes(gate, monkeypatch, mode, listed, counts):
    monkeypatch.setattr(verdict_runs, "arbitrary_values", lambda _: [ArbitraryValue("typecast", is_a_record_from_a_byte=True)])
    asked = _answers(monkeypatch, [_results(SIZE), listed])
    run, problem = verdict_runs.run_for_the_verdict(gate, mode)
    assert problem is None and run.output.results == [CLAIM] and asked == [(mode, WITH_ANY_SIZE), (mode, BY_LISTED_SIZE)]
    assert gate.runs[mode] is run and gate.models.text == (BY_LISTED_SIZE if counts else WITH_ANY_SIZE)
    assert gate.details["notes"][1:] == [] if counts else [NO_LISTED_SIZES]


def _sources(directory: str) -> list[str]:
    return [path.read_text(encoding="utf-8") for path in sorted(Path(directory).glob("*.py"))]


def test_no_other_code_starts_a_run_for_the_verdict_or_reads_its_results():
    package = str(Path(verdict_runs.__file__).parent)
    for call in ("gate.results_that_count(", " = run_by_block_sizes(", " = run_with_records_that_are_read("):
        assert sum(text.count(call) for text in _sources(package)) == 1, call
    started = [mode for mode in VERIFY_MODES for text in _sources(package) if f'execute_checked("{mode}"' in text or f'execute("{mode}"' in text]
    assert started == [] and sum(text.count("run_for_the_verdict(gate, ") for text in _sources(package)) == len(VERIFY_MODES)


EVERY_PART = """#include <stdlib.h>
#include <string.h>
#include "w.h"
struct totals { unsigned long sum; unsigned count, last; };
struct summary { unsigned count, last; };
struct entry { char name[4]; unsigned used; };
struct view { char *name; };
unsigned w_tally(const unsigned char *table, size_t count)
{
    union { struct entry *p; unsigned long bits; } from, to;
    struct totals totals = {1, 0, 0};
    struct summary summary = {table[0] % 2u, 0};
    *(struct summary *)((char *)&totals + 4) = summary;
    from.p = calloc((totals.sum >> 32) + 1, sizeof(struct entry));
    if (from.p == NULL) {
        return 0;
    }
    from.p->used = 7;
    to.bits = from.bits;
    struct view view = {to.p[totals.sum >> 32].name};
    strcat(view.name, count > 2 ? "LONGEST" : "a");
    unsigned total = from.p->used;
    free(from.p);
    return total;
}
"""
CHECKS_OF_THE_POINTERS = {NOT_NULL, KNOWN_OBJECT}
LISTINGS_WITH_OTHER_BLOCKS = 4


class _Recorded(NamedTuple):
    mode: str
    units: list[str]
    copied_to: Path

    @property
    def is_listed(self) -> bool:
        return any(OTHER_SIZE_CHECK in unit.read_text(encoding="utf-8") for unit in self.copied_to.iterdir())


def _units(arguments: Iterable[str]) -> list[str]:
    return [argument for argument in arguments if argument.endswith(".i")]


def _recorded_decisions(monkeypatch) -> list[tuple[list[str], bool]]:
    decided = []

    def decide(argv, *rest):
        decided.append((_units(argv), names_a_byte_twice(argv, *rest)))
        return decided[-1][1]

    monkeypatch.setattr(known_zeros, "names_a_byte_twice", decide)
    return decided


def _recorded(monkeypatch, directory: Path) -> list[_Recorded]:
    recorded = []

    def execute(ctx, mode, limits, inputs, *rest):
        if mode in VERIFY_MODES:
            place = directory / f"{len(recorded)}"
            place.mkdir(parents=True)
            for number, unit in enumerate(inputs):
                (place / f"{number}.i").write_text(Path(unit).read_text(encoding="utf-8"), encoding="utf-8")
            recorded.append(_Recorded(mode, list(inputs), place))
        return execute_cbmc(ctx, mode, limits, inputs, *rest)

    monkeypatch.setattr(gate_state, "execute_cbmc", execute)
    return recorded


def _kind(description: str) -> str:
    return description.partition(" in ")[0].replace("leanc_listed_realloc", "realloc")


def _properties(place: Path) -> set[tuple[str, str, str]]:
    units = sorted(unit.name for unit in place.iterdir())
    done = run_in(place, [str(find_cbmc()), *units, *CHECK_FLAGS.values(), "--show-properties", "--json-ui"])
    listed = next(message["properties"] for message in json.loads(done.stdout) if "properties" in message)
    return {(item["name"].rpartition(".")[0], item["sourceLocation"].get("line", ""), _kind(item["description"])) for item in listed}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("longest, outcome", [("abc", Outcome.PASS), ("abcd", Outcome.FAIL)])
def test_every_text_for_the_verdict_holds_every_check_of_the_one_before(tmp_path, monkeypatch, longest, outcome):
    monkeypatch.setattr(block_size_search, "FIRST_TRY_S", ALREADY_OVER)
    recorded, decided = _recorded(monkeypatch, tmp_path / "texts"), _recorded_decisions(monkeypatch)
    harness = HARNESS.replace("total <= 4u * 255u", "total == 7")
    result: StageResult = run_cbmc(layout_project(tmp_path, source=EVERY_PART.replace("LONGEST", longest), harness=harness))
    assert result.outcome is outcome, result.summary
    assert (OUTSIDE_THE_NAMED_ARRAY in {failure.description for failure in result.failures}) == (outcome is Outcome.FAIL)
    assert [(run.mode, run.is_listed) for run in recorded] == [
        ("verify", False), ("verify", True), ("stores", True), ("stores", False), ("pointers", False),
    ]
    listings = [_units(run.argv) for run in result.invocations if SHOW_BYTE_OPERATIONS in run.argv and "--json-ui" not in run.argv]
    assert len(listings) == LISTINGS_WITH_OTHER_BLOCKS + len(decided)
    assert decided == [(run.units, False) for run in recorded if not run.is_listed]
    first, *others = (_properties(run.copied_to) for run in recorded)
    kinds = [{kind for *_, kind in place} for place in (first, *others)]
    assert {OUTSIDE_THE_NAMED_ARRAY, BLOCK_SIZE_CHECK} <= kinds[0] and CHECKS_OF_THE_POINTERS.isdisjoint(kinds[0]) and CHECKS_OF_THE_POINTERS <= kinds[-1]
    assert [first - later for later in others] == [set()] * len(others)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("module, changes_the_text", [(exact_stores, "with_exact_stores"), (known_objects, "with_pointer_checks")])
def test_a_union_with_a_long_array_that_only_a_later_text_holds_gives_no_verdict(tmp_path, monkeypatch, module, changes_the_text):
    written = getattr(module, changes_the_text)

    def with_a_union(*arguments):
        inputs = written(*arguments)
        with Path(inputs.verify[0]).open("a", encoding="utf-8") as unit:
            unit.write("union late { int number; char text[65]; } late;\n")
        return inputs

    monkeypatch.setattr(module, changes_the_text, with_a_union)
    harness = HARNESS.replace("total <= 4u * 255u", "total == 7")
    result = run_cbmc(layout_project(tmp_path, source=EVERY_PART.replace("LONGEST", "abc"), harness=harness))
    assert result.outcome is Outcome.ERROR and LONG_ARRAY_IN_A_UNION in result.summary and "union late" in result.summary, result.summary
