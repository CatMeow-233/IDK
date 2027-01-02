from __future__ import annotations

import pytest
from record_layout_support import layout_project

from leanc.backends.cbmc import run_cbmc, watched_pointers
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import COPIED, STORED, model_sections, with_noted_stores
from leanc.backends.cbmc.watched_pointers import PARTS_DETAIL, PARTS_RULE_ID, WHOLE_POINTERS
from leanc.foundation.status import Outcome
from leanc.rules.known_forms import LIBRARY, Writes
from leanc.rules.library_models import OWN_MODELS, TEXT_WRITERS
from leanc.rules.pointer_parts import CLEARS_BYTES_WITHOUT_A_NOTE

VALUES = """#include "w.h"
struct value { int kind; union { unsigned number; const unsigned char *bytes; } as; };
struct pair { struct value value; int more; };
static unsigned total(struct value value) { return value.kind ? value.as.number : value.as.bytes[0]; }
unsigned w_tally(const unsigned char *table, size_t count)
{
    static const unsigned char zero[1];
    struct value value = {0, {.bytes = count ? table : zero}};
    unsigned first = value.as.bytes[0];
    if (first == 7) {
        value.as.number = KIND ? (unsigned)count : 0;
        value.kind = KIND;
    }
    STATEMENT
    return total(value);
}
"""
NO_PARTS = VALUES.replace("unsigned number; const", "const unsigned char *more; const").replace("value.as.number = KIND ? (unsigned)count : 0;", "").replace("value.as.number", "0u")
GATES = {
    "a number beside a pointer": (VALUES.replace("KIND", "1"), Outcome.PASS, True, ""),
    "a number read as a pointer": (VALUES.replace("KIND", "0"), Outcome.INCONCLUSIVE, True, "src/w.c:4 in total() reads a pointer after a store that wrote only a part of it"),
    "no number beside a pointer": (NO_PARTS.replace("KIND", "0"), Outcome.PASS, False, ""),
    "a record in a larger one": (
        VALUES.replace("KIND", "1").replace("STATEMENT", "struct pair pair = {value, 1}; value = pair.value;"), Outcome.INCONCLUSIVE, False,
        "src/w.c:14: a record stands in the braces of another value",
    ),
}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("values", GATES)
def test_the_bounded_gate_passes_only_where_no_part_of_a_pointer_is_read(tmp_path, values):
    source, outcome, has_a_run, text = GATES[values]
    result = run_cbmc(layout_project(tmp_path, source=source.replace("STATEMENT", "")))
    assert result.outcome is outcome and ("parts" in result.details["raw"]) == has_a_run, result.summary
    assert text in result.summary and (PARTS_DETAIL in result.details) == bool(text)
    assert [item.rule_id for item in result.diagnostics].count(PARTS_RULE_ID) == bool(text) and not result.failures


STOPPED = {
    "a limit": (lambda run: (run, ToolProblem(Outcome.TIMEOUT, "CBMC timed out")), Outcome.TIMEOUT, "gave no result: CBMC timed out; it is needed because of include"),
    "no answer": (lambda run: (_with_results(run, []), None), Outcome.ERROR, "cannot show that no store writes only a part"),
    "an open answer": (lambda run: (_with_results(run, [{"property": WHOLE_POINTERS, "status": "UNKNOWN"}]), None), Outcome.INCONCLUSIVE, "the program reads a pointer"),
}


def _with_results(run, results):
    run.output.results = results
    return run


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("stopped", STOPPED)
def test_a_run_without_an_answer_is_no_pass(tmp_path, monkeypatch, stopped):
    answer, outcome, text = STOPPED[stopped]
    finished = CbmcGate.execute_checked

    def stops(gate, mode, *arguments, **limits):
        run, problem = finished(gate, mode, *arguments, **limits)
        return answer(run) if mode == "parts" else (run, problem)

    monkeypatch.setattr(CbmcGate, "execute_checked", stops)
    result = run_cbmc(layout_project(tmp_path, source=VALUES.replace("KIND", "1").replace("STATEMENT", "")))
    assert result.outcome is outcome and text.replace("include", "src/w.c:2") in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_later_runs_keep_their_texts(tmp_path, monkeypatch):
    used = []
    looked = watched_pointers.cut_pointer_problem

    def with_a_look(gate):
        before = gate.inputs
        used.append(looked(gate))
        assert gate.inputs is before
        return used[-1]

    monkeypatch.setattr("leanc.backends.cbmc.gate.cut_pointer_problem", with_a_look)
    result = run_cbmc(layout_project(tmp_path, source=VALUES.replace("KIND", "1").replace("STATEMENT", "")))
    assert used == [None] and result.outcome is Outcome.PASS and result.details["cost"]["parts"], result.summary


NOTED = {
    "memcpy": [f"{COPIED}(dst, n, src);"], "memmove": [f"{COPIED}(dst, n, src);"], "memset": [f"{STORED}(s, n);"], "__builtin_memset": [f"{STORED}(s, n);"],
    "leanc_memory": [f"{STORED}(dst, n);"], "strcpy": [f"{STORED}(dst + i, 1);"], "strncpy": [f"{STORED}(dst + i, 1);"], "strcat": [f"{STORED}(end + j, 1);"],
    "strncat": [f"{STORED}(end + j, 1);", f"{STORED}(last, 1);"], "realloc": [f"{COPIED}(moved, __CPROVER_OBJECT_SIZE(ptr), ptr);"],
    "leanc_listed_sizes": [f"{COPIED}(allocated, __CPROVER_OBJECT_SIZE(leanc_library_moved), leanc_library_moved);"],
}


def test_every_library_function_that_writes_by_a_length_notes_it():
    by_a_length = {name for name, library in LIBRARY.items() if not {Writes.A_TEXT, Writes.BYTES, Writes.COPIED_BYTES}.isdisjoint(library.writes.values())}
    assert by_a_length - NOTED.keys() == {*TEXT_WRITERS, CLEARS_BYTES_WITHOUT_A_NOTE} and by_a_length - OWN_MODELS == {CLEARS_BYTES_WITHOUT_A_NOTE}


def test_every_model_that_writes_memory_notes_it():
    noted = {name: [line.strip().partition(";")[0] + ";" for line in with_noted_stores(section).split("\n")[1:] if line.strip().startswith((STORED, COPIED))] for name, section in model_sections().items()}
    assert {name: notes for name, notes in noted.items() if notes} == NOTED
