from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from goto_pipeline_support import instrumented, linked, run_tool
from native_replay_support import SIMPLE, replay_project

import leanc.backends.cbmc.library_models as model_choice
from leanc.backends.cbmc import gate_state, run_cbmc
from leanc.backends.cbmc.execution import CbmcRun, execute_cbmc
from leanc.backends.cbmc.gate import NOTHING_CHECKED
from leanc.backends.cbmc.library_models import (
    BLOCK_SIZE_CHECK, BLOCKS_OF_BYTES_NOTE, WRONG_BLOCK_SIZE, LibraryModels, beside_the_block_sizes, called_library_functions, inductive_library, library_models,
)
from leanc.backends.cbmc.object_sizes import ObjectSizes, object_sizes
from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED
from leanc.backends.cbmc.program_inputs import LIBRARY_UNIT
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, parse_symbol_table
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.toolchain.tools import find_cbmc

ALLOCATIONS = Path(__file__).resolve().parent / "fixtures" / "library_models" / "allocations.c"
MANY_BLOCKS = ("--object-bits", "12")
RESULT_RE = re.compile(r"^\[(?P<function>[^\s.]+)\S*\] (?:file \S+ )?(?:line \d+ )?(?P<text>.*): (?P<status>SUCCESS|FAILURE)$", re.M)
SIZE_CHECK_RE = re.compile(r'__CPROVER_assert\((?P<holds>__CPROVER_OBJECT_SIZE\(allocated\) == \w+), "leanc_model: [^"]*"\);')
NOTICED = "size_is_wrong"
CHECKED_SIZES = {f"malloc {BLOCK_SIZE_CHECK}", f"calloc {BLOCK_SIZE_CHECK}"}
CHECKED_BLOCKS = 470
SMALLER = "long enough: "
LARGER = "not longer: "
MISREAD_BY_CBMC = {
    f"{SMALLER}malloc((k + 1) * 2 * sizeof(int))",
    f"{LARGER}malloc(k * (unsigned char)sizeof(char[260]))",
    f"{SMALLER}malloc(k * 2 * width)",
    f"{SMALLER}malloc(__builtin_expect(2 * k, 1) * sizeof(int))",
    f"{SMALLER}malloc(2 * sizeof row)",
    f"{SMALLER}malloc(2 * sizeof(line[1]))",
    f"{LARGER}malloc(__builtin_offsetof(struct table, row[k]))",
    f"{LARGER}malloc(__CPROVER_POINTER_OFFSET(&table->row[k]))",
    f"{SMALLER}malloc(((struct record){{.value = 2 * k}}).value * sizeof(int))",
    f"{SMALLER}malloc(((union width)(2 * k)).cells[0] * sizeof(int))",
    f"{LARGER}malloc(k * given)",
    f"{SMALLER}malloc(given * k)",
    f"{LARGER}malloc(assumed)",
}


def _bounded(directory: Path, *defines: str) -> list[str]:
    return [str(ALLOCATIONS), "library.i", *defines]


def _inductive(directory: Path, *defines: str) -> list[str]:
    instrumented(directory, linked(directory, [*defines, str(ALLOCATIONS), "library.i"]))
    return ["dfcc.goto", "--no-library"]


def _bounded_models(called: frozenset[str], defined: frozenset[str], objects: ObjectSizes) -> LibraryModels:
    return library_models(called, defined, malloc_may_fail=False, objects=lambda: objects)


def _inductive_models(called: frozenset[str], defined: frozenset[str], objects: ObjectSizes) -> LibraryModels:
    return inductive_library(called, defined, frozenset(), objects, assigns_ranges=False)


GATES = {"bounded": (_bounded, _bounded_models), "inductive": (_inductive, _inductive_models)}


@pytest.fixture(params=sorted(GATES))
def gate(request, tmp_path, needs_cbmc) -> tuple[LibraryModels, Callable[..., dict[str, str]]]:
    program, models = GATES[request.param]
    table = parse_symbol_table(run_tool([str(find_cbmc()), str(ALLOCATIONS), *SHOW_SYMBOL_TABLE], tmp_path).stdout)

    def results(text: str, *defines: str) -> dict[str, str]:
        (tmp_path / "library.i").write_text(text)
        done = run_tool([str(find_cbmc()), *program(tmp_path, *defines), *MANY_BLOCKS], tmp_path)
        found = list(RESULT_RE.finditer(done.stdout))
        assert sum(item["text"].startswith((SMALLER, LARGER)) for item in found) == CHECKED_BLOCKS, done.stdout[-2000:]
        return {(item["text"] if item["function"] == "main" else f"{item['function']} {item['text']}"): item["status"] for item in found}

    return models(*called_library_functions([table]), object_sizes([table])), results


def _failed(results: dict[str, str]) -> set[str]:
    return {name for name, status in results.items() if status != PROPERTY_HOLDS}


def test_the_allocators_notice_every_block_of_a_wrong_size(gate):
    models, results = gate
    failed = _failed(results(models.text))
    assert MISREAD_BY_CBMC | CHECKED_SIZES <= failed
    noticing, checks = SIZE_CHECK_RE.subn(rf"{NOTICED} = !(\g<holds>);", models.text)
    assert checks == len(CHECKED_SIZES)
    assert _failed(results(f"_Bool {NOTICED};\n{noticing}", f"-DNOTICED={NOTICED}")) == set()


def test_a_block_of_bytes_has_the_size_the_program_asks_for(gate):
    models, results = gate
    found = results(models.with_blocks_of_bytes())
    assert CHECKED_SIZES <= set(found) and _failed(found) == set()


def _size_check(allocator: str, status: str = PROPERTY_HOLDS) -> dict[str, str]:
    return {"property": f"{allocator}.assertion.1", "description": BLOCK_SIZE_CHECK, "status": status}


@pytest.mark.parametrize("blocks_are_bytes", [False, True])
def test_a_run_counts_only_where_every_size_check_holds(blocks_are_bytes):
    def counted(results: list[dict], *allocators: str) -> list[dict] | None:
        return beside_the_block_sizes(results, allocators, blocks_are_bytes=blocks_are_bytes)

    malloc, calloc = _size_check("malloc"), _size_check("calloc")
    other = {"property": "main.assertion.1", "description": "assertion x > 0", "status": PROPERTY_VIOLATED}
    assert counted([calloc, malloc, other], "malloc", "calloc") == counted([malloc, other], "malloc") == counted([other]) == [other]
    assert counted([malloc, other], "calloc", "malloc") is counted([malloc, malloc, other], "calloc", "malloc") is None
    assert counted([calloc, malloc, other], "malloc") is counted([_size_check("main"), other], "malloc") is None
    assert counted([calloc, _size_check("malloc", PROPERTY_VIOLATED)], "calloc", "malloc") is None
    for status in ("UNKNOWN", "ERROR"):
        undecided = _size_check("malloc", status)
        assert counted([undecided, calloc, other], "calloc", "malloc") == ([other, undecided] if blocks_are_bytes else None)


BLOCK_IN_TWICE = """#include "p.h"
#include <stdlib.h>
int twice(int value)
{{
    char *block = malloc({size});
    block[{last}] = (char)value;
    value = block[{last}];
    free(block);
    return value * 2;
}}
"""
HALF_IN_CBMC = BLOCK_IN_TWICE.format(size="((size_t)value + 1) * 2 * sizeof(int)", last="8 * value + 7")
LONGER_IN_CBMC = BLOCK_IN_TWICE.format(size="(size_t)value * (unsigned char)sizeof(short[130])", last="4 * value")
CBMC_FAILS = BLOCK_IN_TWICE.format(size="(size_t)value * sizeof(char[260])", last="4 * value")
READ_RIGHT = BLOCK_IN_TWICE.format(size="((size_t)value + 1) * sizeof(int)", last="4 * value + 3")


def _verify_runs(result: StageResult) -> int:
    return sum(LIBRARY_UNIT in " ".join(run.argv) and "--bounds-check" in run.argv for run in result.invocations)


@pytest.mark.parametrize(
    "source, outcome, runs",
    [(READ_RIGHT, Outcome.PASS, 1), (HALF_IN_CBMC, Outcome.PASS, 2), (LONGER_IN_CBMC, Outcome.FAIL, 2), (CBMC_FAILS, Outcome.PASS, 2)],
    ids=["read right", "half the size", "a longer block", "cbmc fails on the type"],
)
def test_the_gate_repeats_a_misread_program_with_blocks_of_bytes(tmp_path, needs_cbmc, needs_dwarfdump, source, outcome, runs):
    result = run_cbmc(replay_project(tmp_path, SIMPLE, source))
    assert result.outcome is outcome, result.summary
    assert _verify_runs(result) == runs and (BLOCKS_OF_BYTES_NOTE in result.details["notes"]) == (runs == 2)
    assert all("dereference failure" in failure.description for failure in result.failures)
    assert result.details["library_models"]["own"] == ["malloc"]


@pytest.mark.parametrize("source", [HALF_IN_CBMC, LONGER_IN_CBMC], ids=["half the size", "a longer block"])
def test_a_block_of_a_wrong_size_never_gives_a_verdict(tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch, source):
    monkeypatch.setattr(model_choice, "BLOCKS_OF_BYTES", model_choice.BLOCKS_OF_ELEMENTS)
    result = run_cbmc(replay_project(tmp_path, SIMPLE, source))
    assert (result.outcome, result.summary, result.failures) == (Outcome.ERROR, WRONG_BLOCK_SIZE, [])
    assert [found.rule_id for found in result.diagnostics] == ["heap-block-size"]


def _gate_with_changed_verify_runs(tmp_path, monkeypatch, source: str, change: Callable[[CbmcRun], CbmcRun]) -> StageResult:
    def changed(ctx, mode, *given) -> CbmcRun:
        run = execute_cbmc(ctx, mode, *given)
        return change(run) if mode == "verify" else run

    monkeypatch.setattr(gate_state, "execute_cbmc", changed)
    return run_cbmc(replay_project(tmp_path, SIMPLE, source))


def _with_an_undecided_size(run: CbmcRun) -> CbmcRun:
    for result in run.output.results:
        result["status"] = "ERROR" if result["description"] == BLOCK_SIZE_CHECK else result["status"]
    return run


@pytest.mark.parametrize(
    "source, outcome, summary",
    [(READ_RIGHT, Outcome.ERROR, "could not decide 1 property(ies)"), (LONGER_IN_CBMC, Outcome.FAIL, "1 property(ies) could not be decided")],
    ids=["a correct program", "a counterexample"],
)
def test_an_undecided_size_of_a_block_of_bytes_hides_no_verdict(
    tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch, source, outcome, summary
):
    result = _gate_with_changed_verify_runs(tmp_path, monkeypatch, source, _with_an_undecided_size)
    assert result.outcome is outcome and summary in result.summary, result.summary
    assert _verify_runs(result) == 2 and BLOCKS_OF_BYTES_NOTE in result.details["notes"]


def test_a_timed_out_run_is_not_repeated_with_blocks_of_bytes(tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch):
    result = _gate_with_changed_verify_runs(
        tmp_path, monkeypatch, HALF_IN_CBMC, lambda run: replace(run, proc=replace(run.proc, timed_out=True))
    )
    blocks_of_any_size_and_blocks_by_size = 2
    assert result.outcome is Outcome.TIMEOUT and _verify_runs(result) == blocks_of_any_size_and_blocks_by_size, result.summary
    assert BLOCKS_OF_BYTES_NOTE not in result.details["notes"]


def _with_nothing_to_check(tmp_path: Path, statements: str) -> StageResult:
    harness = f'#include <stdio.h>\nint main(void)\n{{\n    int result = twice(nondet_int());\n    {statements}\n    LEANC_REACH("called");\n    return 0;\n}}\n'
    result = run_cbmc(replay_project(tmp_path, harness, '#include "p.h"\nint twice(int value) { return value; }\n'))
    assert result.outcome is Outcome.INCONCLUSIVE and result.summary.endswith(NOTHING_CHECKED), result.summary
    return result


def test_the_size_checks_are_no_property_of_the_program(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _with_nothing_to_check(tmp_path, "(void)result; (void)malloc(3);")
    assert result.details["properties_total"] == 0


def test_the_checks_of_a_library_model_are_no_property_of_the_program(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _with_nothing_to_check(tmp_path, 'printf("twice() = %d\\n", result); puts("done");')
    assert result.details["properties_total"] > 0


KEPT, ADDED = "the bytes that stay", "the bytes that realloc adds"
MOVED = """#include <stdlib.h>
#include <string.h>
size_t nondet_size_t(void);
int main(void)
{{
    size_t n = nondet_size_t(), k = nondet_size_t();
    __CPROVER_assume(n >= 1 && n <= 3 && k < n);
    {body}
    return 0;
}}
"""
CLAIMS = f'__CPROVER_assert({{kept}}, "{KEPT}"); __CPROVER_assert({{added}}, "{ADDED}"); free(p);'
MOVES = {
    "a cleared block of any size": ("int *p = realloc(calloc(n, sizeof *p), (n + 1) * sizeof *p);", "p[k] == 0", "p[n] != 77"),
    "a cleared block of a known size": ("char *p = realloc(calloc(200, 1), 200 + n);", "p[199] == 0", "p[200] != 7"),
    "a known size to any size": ("int *p = malloc(8); p[1] = 5; p = realloc(p, 8 + 4 * n);", "p[1] == 5", "p[2] != 77"),
    "a known size to a known size": ("int *p = malloc(16); p[3] = 5; p = realloc(p, 32);", "p[3] == 5", "p[5] != 77"),
    "any size to a known size": ("int *p = malloc(4 * n); p[k] = 5; p = realloc(p, 32);", "p[k] == 5", "p[n] != 77"),
    "two added bytes": ("char *p = malloc(8); p[7] = 5; p = realloc(p, 32);", "p[7] == 5", "p[24] == p[25]"),
    "a long set block": ("char *p = malloc(100); memset(p, 0, 100); p = realloc(p, 200);", "p[99] == 0", "p[150] != 7"),
    "a block that shrinks and grows": (
        "char *p = malloc(n + 1); p[k] = 5; p[n] = 7; p = realloc(realloc(p, n), n + 1);", "p[k] == 5", "p[n] == 7",
    ),
    "one of two blocks": (
        "char *q = calloc(3, 1), *r = calloc(6, 1), *p = realloc(k ? q : r, 8); free(k ? r : q);", "p[2] == 0 && (k || p[5] == 0)", "p[k ? 3 : 6] != 7",
    ),
    "one of two blocks, the longer one first": (
        "char *q = calloc(6, 1), *r = calloc(3, 1), *p = realloc(k ? q : r, 8); free(k ? r : q);", "p[2] == 0 && (!k || p[5] == 0)", "p[k ? 6 : 3] != 7",
    ),
    "a block that ends inside a member": (
        "struct { long id; struct { int kind; long size; } type; } *p = calloc(10, 1); p = realloc(p, 2 * sizeof *p);",
        "p[0].id == 0 && ((char *)p)[9] == 0", "((char *)p)[10] != 7",
    ),
    "no byte": ("char *p = realloc(malloc(0), n);", "n < 4", "p[0] != 7"),
}


@pytest.mark.parametrize("gate_name", sorted(GATES))
@pytest.mark.parametrize("name", sorted(MOVES))
def test_realloc_keeps_the_old_bytes_and_adds_arbitrary_ones(tmp_path, needs_cbmc, monkeypatch, gate_name, name):
    program, models_of = GATES[gate_name]
    source, (body, kept, added) = tmp_path / "moved.c", MOVES[name]
    source.write_text(MOVED.format(body=f"{body} {CLAIMS.format(kept=kept, added=added)}"))
    monkeypatch.setitem(globals(), "ALLOCATIONS", source)
    table = parse_symbol_table(run_tool([str(find_cbmc()), str(source), *SHOW_SYMBOL_TABLE], tmp_path).stdout)
    models = models_of(*called_library_functions([table]), object_sizes([table]))
    (tmp_path / "library.i").write_text(models.text)
    done = run_tool([str(find_cbmc()), *program(tmp_path), *MANY_BLOCKS], tmp_path)
    found = {item["text"]: item["status"] for item in RESULT_RE.finditer(done.stdout) if item["function"] == "main"}
    assert {text: found.get(text) for text in (KEPT, ADDED)} == {KEPT: PROPERTY_HOLDS, ADDED: PROPERTY_VIOLATED}, done.stdout[-2000:]
