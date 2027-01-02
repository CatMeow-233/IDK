from __future__ import annotations

from types import SimpleNamespace

import pytest
from loop_bounds_support import search_at_once, search_of, stop_at, used_bounds
from record_layout_support import HARNESS, layout_project

from leanc.backends.cbmc import exact_stores, known_zeros, lost_stores, run_cbmc
from leanc.backends.cbmc.argv import JSON_OUTPUT
from leanc.backends.cbmc.bounded_runs import LOOP_BOUNDS_RULE
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.loop_bounds import SearchEnd
from leanc.backends.cbmc.lost_stores import UnreadableListing
from leanc.foundation.status import Outcome
from leanc.rules.pointer_stores import LostStore

CUT = "*(struct ends *)((unsigned char *)&tally + 4) = ends;"
FIELDS = """#include "w.h"
#include <stdlib.h>
struct tally { unsigned long total; unsigned count, last; };
struct ends { unsigned count, last; };
struct frame { unsigned length, words[4]; };
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct tally tally = {0, 0, 0};
    struct ends ends = {(unsigned)count, count ? table[count - 1] : 0};
    for (size_t i = 0; i < count; i++)
        tally.total += table[i];
    STORE
    return (unsigned)(tally.total >> 32) + (unsigned)tally.total;
}
"""
READ_ACROSS = "ends = *(struct ends *)((unsigned char *)&tally + 4);"
GATES = {
    "a store across members": (CUT.replace("ends;", "(struct ends){9999, 0};"), Outcome.FAIL, True, "src/w.c:12"),
    "a store of two members": (CUT.replace("+ 4", "+ 8"), Outcome.PASS, False, ""),
    "a read across members": (READ_ACROSS, Outcome.PASS, False, ""),
    "a read across members and a member of a short block": (
        f"{READ_ACROSS} struct frame *frame = malloc(8); if (!frame) return 0; frame->words[0] = ends.last; free(frame);",
        Outcome.FAIL, False, "pointer outside object bounds in frame->words",
    ),
    "a store across members and a member of a short block": (
        f"{CUT}\n struct frame *frame = malloc(8); if (!frame) return 0; frame->words[0] = ends.last; free(frame); tally.total = 0;",
        Outcome.FAIL, True, "pointer outside object bounds in frame->words",
    ),
    "a store that ends behind its object": (CUT.replace("+ 4", "+ 14"), Outcome.FAIL, False, "pointer outside object bounds in *"),
    "a store that only a lost value puts outside its object": (
        "struct tally other = {100ul << 32, 0, 0};\n *(struct ends *)((unsigned char *)&other + 4) = (struct ends){8, (unsigned)count};\n"
        " for (unsigned i = 0, at = 4; i < 2; i++, at = other.total >> 32) *(struct ends *)((unsigned char *)&tally + at) = (struct ends){9999, 0};",
        Outcome.FAIL, True, "main.assertion",
    ),
    "a shorter record over a longer one": (
        "struct { unsigned count, last, other; } box = {1, 2, 3}; *(struct ends *)&box = ends; if (box.other != 3) tally.total = 9999;",
        Outcome.PASS, True, "struct ends",
    ),
}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("fields", GATES)
def test_the_bounded_gate_takes_the_verdict_of_the_exact_stores(tmp_path, fields):
    statements, outcome, has_a_second_run, text = GATES[fields]
    result = run_cbmc(layout_project(tmp_path, source=FIELDS.replace("STORE", statements)))
    assert result.outcome is outcome and ("stores" in result.details["raw"]) == has_a_second_run, result.summary
    assert any("only runs with them count" in note for note in result.details["notes"]) == has_a_second_run
    assert text in result.summary + " ".join(result.details["notes"])


def test_the_run_with_the_exact_stores_takes_the_place_of_the_first(monkeypatch):
    left = [frozenset({LostStore("src/w.c", 12, "w_tally")}), frozenset()]
    first, exact = (SimpleNamespace(output=SimpleNamespace(messages=[], results=[{"status": status}]), smaller={}) for status in ("FAILURE", None))
    monkeypatch.setattr(exact_stores, "_lost_in", lambda *_: left.pop(0))
    monkeypatch.setattr(exact_stores, "_lost", lambda *_: left.pop(0))
    texts = SimpleNamespace(verify=("exact texts",))
    monkeypatch.setattr(exact_stores, "with_exact_stores", lambda *_: texts)
    monkeypatch.setattr(exact_stores, "run_for_the_verdict", lambda gate, mode: (exact, None) if mode == "stores" else (first, None))
    done = []
    monkeypatch.setattr(exact_stores, "keep_the_zeros", lambda gate: done.append(gate.inputs))
    gate = SimpleNamespace(
        inputs=SimpleNamespace(unconverted=None, read=()), ctx=SimpleNamespace(pool=SimpleNamespace(discard=lambda: done.append("discard"))),
        runs={"verify": first}, models=None, smaller_bounds={}, note=done.append,
    )
    assert exact_stores.run_with_exact_stores(gate, first) == (exact, None)
    assert (gate.runs["verify"], gate.inputs) == (exact, texts)
    assert done[:2] == [texts, "discard"] and "src/w.c:12" in done[2]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("is_shown", [True, False])
def test_the_list_of_lost_stores_covers_the_bounds_of_the_run_that_counts(tmp_path, monkeypatch, is_shown):
    listed_at, listing, finished = [], exact_stores._lost, CbmcGate.execute

    def listed(gate, *limits):
        listed_at.append(dict(gate.smaller_bounds))
        return listing(gate, *limits)

    def judged(gate, mode, *given, **limits):
        run = finished(gate, mode, *given, **limits)
        for item in run.output.results or []:
            item["status"] = "UNKNOWN" if mode == "stores" and run.smaller and not is_shown and ".unwind." in item["property"] else item["status"]
        return run

    search_at_once(monkeypatch)
    monkeypatch.setattr(exact_stores, "_lost", listed)
    monkeypatch.setattr(CbmcGate, "execute", judged)
    ctx = layout_project(tmp_path, source=FIELDS.replace("STORE", f"{CUT} tally.total = 0;"))
    ctx.spec.verification.unwind = 20
    result = run_cbmc(ctx)
    used = used_bounds(result)
    smaller = used["verify"]
    assert result.outcome is Outcome.PASS, result.summary
    assert "w_tally.0" in smaller and used["stores"] == used["vacuity"] == (smaller if is_shown else {})
    assert listed_at == [smaller, smaller] + ([] if is_shown else [{}])


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("verify_run_s, first_list_s", [(1.0, 20.0), (30.0, 30.0)])
def test_only_the_first_typed_list_gets_little_time(tmp_path, monkeypatch, verify_run_s, first_list_s):
    given, listing, finished = [], exact_stores.listed_byte_operations, CbmcGate.execute

    def listed(gate, limits, argv):
        given.append((argv[-1] == JSON_OUTPUT, limits.timeout_s))
        return listing(gate, limits, argv)

    def timed(gate, mode, *arguments, **limits):
        run = finished(gate, mode, *arguments, **limits)
        run.proc.cpu_s = verify_run_s
        return run

    monkeypatch.setattr(known_zeros, "LISTING_S", 20.0)
    monkeypatch.setattr(lost_stores, "stores_into_parts", lambda *_: frozenset({LostStore("src/w.c", 12, "w_tally")}))
    monkeypatch.setattr(exact_stores, "listed_byte_operations", listed)
    monkeypatch.setattr(CbmcGate, "execute", timed)
    ctx = layout_project(tmp_path, source=FIELDS.replace("STORE", CUT))
    result, whole_s = run_cbmc(ctx), ctx.spec.verification.timeout_s
    assert "stores" in result.details["raw"] and whole_s > first_list_s, result.summary
    assert given == [(False, whole_s), (True, first_list_s), (False, whole_s), (True, whole_s)]


LOST_BYTES_CHOOSE_THE_ROUNDS = """#include <string.h>
#include "w.h"
struct tally { unsigned long total; unsigned count, last; };
struct ends { unsigned count, last; };
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct tally tally;
    struct ends ends = {(unsigned)count, 9};
    unsigned sum = 0;
    memset(&tally, 0, 4);
    *(struct ends *)((unsigned char *)&tally + 4) = ends;
    for (size_t i = 0; i < tally.total >> 32; i++)
        sum += table[i];
    return sum;
}
"""


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("limit", [None, "the time"])
def test_a_loop_that_runs_too_often_only_where_bytes_are_lost_is_not_blamed(tmp_path, monkeypatch, limit):
    search_at_once(monkeypatch)
    if limit is not None:
        stop_at(monkeypatch, limit, lambda run: run.mode == "stores")
    ctx = layout_project(tmp_path, source=LOST_BYTES_CHOOSE_THE_ROUNDS)
    ctx.spec.verification.unwind = 30
    result = run_cbmc(ctx)
    advice = " ".join(item.message for item in result.diagnostics if item.rule_id == LOOP_BOUNDS_RULE)
    assert result.outcome is (Outcome.PASS if limit is None else Outcome.TIMEOUT) and "w_tally.0 needs more" not in result.summary + advice, result.summary
    assert any("(verify run) found an input for which w_tally.0 needs more than the approved bound" in note for note in result.details["notes"])
    assert search_of(result)["end"] == SearchEnd.FOUND.value and used_bounds(result)["stores"] == {"w_tally.0": 6}
    assert (limit is None) == (not advice) and (limit is None or "already lowered the loops to w_tally.0: 6 (4 was too small)" in advice)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_second_run_without_a_result_is_no_verdict(tmp_path, monkeypatch):
    finished = CbmcGate.execute_checked

    def stopped(gate, mode, *arguments, **limits):
        run, problem = finished(gate, mode, *arguments, **limits)
        return run, ToolProblem(Outcome.TIMEOUT, "CBMC timed out") if mode == "stores" else problem

    monkeypatch.setattr(CbmcGate, "execute_checked", stopped)
    result = run_cbmc(layout_project(tmp_path, source=FIELDS.replace("STORE", CUT)))
    assert result.outcome is Outcome.TIMEOUT and result.summary.startswith("CBMC timed out. CBMC loses bytes"), result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("claim, refuted", [("total <= 4u * 255u", False), ("total < 9", True)])
@pytest.mark.parametrize("answer, outcome", [("the same again", Outcome.INCONCLUSIVE), ("no list", Outcome.ERROR)])
def test_a_store_that_stays_lost_or_unknown_never_passes_and_hides_no_counterexample(tmp_path, monkeypatch, claim, refuted, answer, outcome):
    def lost_again(*_):
        if answer == "no list":
            raise UnreadableListing(answer)
        return frozenset({LostStore("src/w.c", 9, "w_tally")})

    monkeypatch.setattr(exact_stores, "lost_stores", lost_again)
    result = run_cbmc(layout_project(tmp_path, source=FIELDS.replace("STORE", CUT), harness=HARNESS.replace("total <= 4u * 255u", claim)))
    problem = result.details["store_problem"]
    assert result.outcome is (Outcome.FAIL if refuted else outcome) and "stores" not in result.details["raw"], result.summary
    assert problem and (refuted or problem in result.summary)
