from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from enum_operand_support import SOURCE, DirectRuns, enum_context
from record_layout_support import layout_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.argv import SHOW_POINTS_TO_SETS
from leanc.backends.cbmc.cut_stores import cut_accesses, shortened_records
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import whole_place_model
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.operand_conversions import ReadUnit, operands_converted
from leanc.backends.cbmc.output import PROPERTY_HOLDS, CbmcOutput, interpret_output
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.backends.inductive import lost_accesses
from leanc.backends.inductive.lost_accesses import CUT_STORE, WrittenObjects, lost_access_problem
from leanc.backends.inductive.stand_ins import STEPS_HEADING
from leanc.foundation.status import Outcome
from leanc.rules.pointer_stores import WHOLE_PLACE

DECLARATIONS = f"""# 1 "{SOURCE}"
void *malloc(unsigned long); void *memcpy(void *, const void *, unsigned long); long strtol(const char *, char **, int);
void __CPROVER_assume(_Bool); void __CPROVER_assert(_Bool, const char *);
unsigned nondet_uint(void); int nondet_int(void);
struct message {{ unsigned long stamp; unsigned level, rest; }};
struct pair {{ unsigned first, second; }};
struct bits {{ unsigned low : 4, high : 28; unsigned second; }};
struct inside {{ struct {{ unsigned low : 4, high : 28; }}; unsigned second; }};
struct holder {{ struct bits part; }};
union word {{ struct pair pair; unsigned long number; }};
typedef struct {{ unsigned long stamp; }} unnamed_start;
struct start {{ unsigned long stamp; }};
struct message nondet_message(void);
static struct pair made(unsigned a, unsigned b) {{ return (struct pair){{a, b}}; }}
static void put(struct pair *to, struct pair pair) {{ *to = pair; }}
"""
PLACE = "((char *)&m + 4)"
NUMBER = "(a | (unsigned long)b << 32)"
CLEARED = "m.stamp &= 0xffffffff; m.level = 0;"
STORES = {
    "a struct": f"*(struct pair *){PLACE} = p;",
    "the result of a call": f"*(struct pair *){PLACE} = made(a, b);",
    "a parameter": f"put((struct pair *){PLACE}, p);",
    "a function pointer": f"void (*f)(struct pair *, struct pair) = put; f((struct pair *){PLACE}, p);",
    "an element": f"((struct pair *){PLACE})[0] = p;",
    "a pointer that moves": f"struct pair *q = (struct pair *){PLACE}; *q++ = p;",
    "a number": f"*(unsigned long *){PLACE} = {NUMBER};",
    "an addition": f"{CLEARED} *(unsigned long *){PLACE} += {NUMBER};",
    "a step": f"a = 1; b = 0; {CLEARED} ++*(unsigned long *){PLACE};",
    "a member of a union": f"((union word *){PLACE})->number = {NUMBER};",
    "a checked addition": f"__builtin_add_overflow({NUMBER}, 0ul, (unsigned long *){PLACE});",
    "an atomic store": f"__atomic_store_n((unsigned long *){PLACE}, {NUMBER}, 5);",
    "an atomic addition": f"a = 1; b = 0; {CLEARED} __sync_fetch_and_add((unsigned long *){PLACE}, 1ul);",
    "an end pointer": f"const char *text = \"7x\"; char *end; strtol(text, (char **){PLACE}, 10); memcpy(&end, {PLACE}, 8); a = m.stamp >> 32; b = m.level;"
    " __CPROVER_assert(end == text + 1, \"the end pointer is lost\");",
    "a bit-field": f"((struct bits *){PLACE})->high = a >> 4; a = (a & ~15u) | (o.stamp >> 32 & 15); b = o.level;",
    "a bit-field of a member": f"((struct holder *){PLACE})->part.high = a >> 4; a = (a & ~15u) | (o.stamp >> 32 & 15); b = o.level;",
    "a place that a condition gives": "int i = nondet_int(); if (i < 4 || i > 4) return 0; *(struct pair *)((char *)&m + i) = p;",
    "one of two objects": f"struct message n = o; struct pair *q = (struct pair *)(nondet_int() ? {PLACE} : (char *)&n + 4); *q = p; if (n.level != o.level) m = n;"
    f" if (m.level == o.level) *(struct pair *){PLACE} = p;",
}
EXACT_BEFORE = {
    "a member": f"((struct pair *){PLACE})->first = a; ((struct pair *){PLACE})->second = b;",
    "a bit-field without a name around it": f"((struct inside *){PLACE})->high = a >> 4; a = (a & ~15u) | (o.stamp >> 32 & 15); b = o.level;",
    "a place that symex does not know": "int i = nondet_int(); if (i < 0 || i > 8 || i % 8 != 4) return 0; *(struct pair *)((char *)&m + i) = p;",
}
STORED = (
    '__CPROVER_assert((unsigned)m.stamp == (unsigned)o.stamp && m.rest == o.rest, "a neighbour is changed");'
    ' __CPROVER_assert(m.stamp >> 32 == a, "the first half is lost"); __CPROVER_assert(m.level == b, "the second half is lost");'
)
SHORTENED = "a neighbour of the shorter record is lost"
SHORTER_RECORDS = {
    "a struct": ("struct start s = {a}; *(struct start *)&m = s;", {"start"}, True),
    "an unnamed struct": ("unnamed_start s = {a}; *(unnamed_start *)&m = s;", {""}, True),
    "a member": ("((struct start *)&m)->stamp = a;", {"start"}, False),
}
RECORDS = {
    "numbers": ("long a; int b, c;", 16, 0),
    "small numbers": ("short a; char b[3]; int c; char d;", 16, 0),
    "records in an array": ("struct { short a; char b; } v[2]; long c;", 16, 0),
    "a union": ("union { long l; char c[8]; } u; short a, b; int c;", 16, 0),
    "bit-fields": ("struct { unsigned a : 3, b : 29; } f; short a, b; long c;", 16, 0),
    "a packed record": ("char a; long b; short c; int d;", 15, 0),
    "a long array": ("char name[70]; short a; int b;", 76, 66),
}
READS_ONLY = "struct pair q = *(struct pair *)((char *)&m + 4); a = q.first; b = q.second; put(&p, q); __CPROVER_assert(p.first == m.stamp >> 32, \"read\");"
MESSAGE_AT = "byte_extract_little_endian({}, {}, {})"
JUDGED = {
    ("main::1::m!0@1", 4, "struct tag-pair"): True,
    ("main::1::m!0@1", 0, "struct tag-pair"): False,
    ("main::1::m!0@1", 8, "struct tag-pair"): False,
    ("main::1::m!0@1", 0, "struct tag-message"): False,
    ("main::1::m!0@1", 4, "unsignedbv[32]"): False,
    ("main::1::m!0@1", 6, "unsignedbv[32]"): True,
    ("main::1::m!0@1", 4, "struct tag-pair*"): True,
    ("main::1::m!0@1", 7, "signedbv[8]"): False,
    ("main::1::m!0@1", 4, "signedbv[32][2]"): True,
    ("main$link1::1::m!0@1", 4, "struct tag-pair"): True,
    ("symex_dynamic::dynamic_object$1", 4, "struct tag-pair"): True,
    ("memcpy::1::1::bytes!0@1", 4, "struct tag-pair"): False,
    ("main::$tmp::literal!0@1", 4, "struct tag-pair"): True,
    ("main::1::m!0@1", 4, "struct tag-pair$link1"): True,
    ("main::1::m!0@1", 4, "struct tag-of_a_model"): False,
    ("main::1::m!0@1..rest", 0, "struct tag-pair"): True,
    ('"text"', 4, "struct tag-pair"): False,
}
STEP = "// 7 file src/a.c line 5 function f\n(1) m!0@1#3..stamp == byte_update_little_endian(m!0@1#2..stamp, {}, {}struct pair)\n"
WRITTEN_PAIR = "{ .first=a!0@1#1, .second=b!0@1#1 }, "
STEPS_OF_THE_PROOF = {
    "a store": ("4l", WRITTEN_PAIR, True, False),
    "a store at a place that symex does not know": ("__CPROVER_POINTER_OFFSET(q!0@1#2)", WRITTEN_PAIR, False, False),
    "an assigned record": ("4l", "nondet_symbol<struct pair>(symex::nondet5), ", True, True),
    "an assigned record with another name": ("4l", "nondet_symbol<pair_type>(symex::nondet5), ", True, True),
    "an assigned number": ("4l", "nondet_symbol<unsigned int>(symex::nondet5), ", True, False),
    "an assigned number with another name": ("4l", "nondet_symbol<number_type>(symex::nondet5), ", True, False),
    "an assigned record of another type": ("4l", "nondet_symbol<struct bits>(symex::nondet5), ", True, False),
    "a type that cannot be read": ("4l", "nondet_symbol<struct { unsigned int x; }>(symex::nondet5), ", True, True),
}
FIELDS = """#include "w.h"
struct tally { unsigned long total; unsigned count, last; };
struct ends { unsigned count, last; };
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct tally tally = {0, 0, 0};
    struct ends ends = {(unsigned)count, count ? table[count - 1] : 0};
    for (size_t i = 0; i < count; i++)
        tally.total += table[i];
    *(struct ends *)((unsigned char *)&tally + AT) = ends;
    return (unsigned)(tally.total >> 32) + (unsigned)tally.total;
}
"""


def read_unit(tmp_path: Path, text: str) -> ReadUnit:
    ctx = enum_context(tmp_path)
    return operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "unit", DirectRuns(ctx, []), ())


def program(statements: str) -> str:
    begin = "unsigned a = nondet_uint(), b = nondet_uint(); struct message m = nondet_message(), o = m; struct pair p = {a, b};"
    return f"{DECLARATIONS}int main(void) {{ {begin} {statements} return 0; }}\n"


def cbmc(tmp_path: Path, name: str, text: str, *arguments: str) -> str:
    unit = tmp_path / name
    unit.write_text(text, encoding="utf-8")
    return subprocess.run(["cbmc", str(unit), *arguments], capture_output=True, text=True, timeout=240, check=False).stdout


def verified(tmp_path: Path, name: str, text: str, *files: Path) -> CbmcOutput:
    checks = ("--unwind", "80", "--unwinding-assertions", "--object-bits", "10", "--pointer-check", SHOW_POINTS_TO_SETS, "--json-ui")
    return interpret_output(cbmc(tmp_path, name, text, *map(str, files), *checks))


def symbols(tmp_path: Path, text: str) -> SymbolTable:
    table = parse_symbol_table(cbmc(tmp_path, "table.i", text, *SHOW_SYMBOL_TABLE))
    assert not isinstance(table, str), table
    return table


def failed(output: CbmcOutput) -> set[str]:
    assert output.results, output.errors
    return {result["description"] for result in output.results if result["status"] != PROPERTY_HOLDS}


def both_runs(tmp_path: Path, text: str) -> tuple[set[str], list[str], set[str]]:
    read = read_unit(tmp_path, text)
    table, first = symbols(tmp_path, read.text), verified(tmp_path, "first.i", read.text)
    model = tmp_path / "+model.i"
    model.write_text(whole_place_model(object_sizes([table])), encoding="utf-8")
    shortened = shortened_records(first.messages) & {store.record for store in read.inserted.stores}
    second = verified(tmp_path, "second.i", read.with_exact_stores(shortened).text, model)
    return failed(first), cut_accesses(first.messages, [table], heap_is_bytes=False), failed(second)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("store", STORES)
def test_a_store_across_two_members_is_reported_and_exact_in_the_second_run(tmp_path, store):
    first, cut, second = both_runs(tmp_path, program(f"{STORES[store]} {STORED}"))
    assert first and first <= {"the first half is lost", "the end pointer is lost"}
    assert "byte 4 of main::1::m" in cut and second == set()


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("store", EXACT_BEFORE)
def test_a_store_that_cbmc_computes_stays_exact_in_the_second_run(tmp_path, store):
    first, _, second = both_runs(tmp_path, program(f"{EXACT_BEFORE[store]} {STORED}"))
    assert first == second == set()


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("store", SHORTER_RECORDS)
def test_a_record_written_over_the_start_of_a_longer_one_leaves_the_rest_as_it_was(tmp_path, store):
    statements, records, is_lost = SHORTER_RECORDS[store]
    claims = f'__CPROVER_assert(m.stamp == a, "the store is lost"); __CPROVER_assert(m.level == o.level && m.rest == o.rest, "{SHORTENED}");'
    text = program(f"{statements} {claims}")
    first, cut, second = both_runs(tmp_path, text)
    read = read_unit(tmp_path, text)
    stored = {place.record for place in read.inserted.stores}
    assert shortened_records(verified(tmp_path, "again.i", read.text).messages) == records and cut == []
    assert (first, second) == ({SHORTENED} if is_lost else set(), set()) and (stored >= records) == is_lost


def _every_place(members: str, size: int, first: int, attribute: str) -> str:
    functions, calls = [], []
    for at in range(first, size):
        for n in (2, 3, 4, 8, 12):
            if at + n > size:
                break
            functions.append(
                f"static void at_{at}_{n}(void) {{ struct record o, c; c = o; struct {{ unsigned char b[{n}]; }} v, *to = (void *)((char *)&o + {at}); *to = v; "
                f"_Bool same = 1; for (int i = 0; i < {size}; i++) same = same && ((unsigned char *)&o)[i] == "
                f"(i >= {at} && i < {at + n} ? v.b[i - {at}] : ((unsigned char *)&c)[i]); __CPROVER_assert(same, \"at_{at}_{n}\"); }}"
            )
            calls.append(f"at_{at}_{n}();")
    record = f"struct record {{ {members} }}{attribute}; _Static_assert(sizeof(struct record) == {size}, \"size\");"
    lines = [DECLARATIONS + record, *functions, f"int main(void) {{ {' '.join(calls)} return 0; }}"]
    return "\n".join(lines) + "\n"


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", RECORDS)
def test_every_place_of_a_record_that_loses_bytes_is_reported(tmp_path, name):
    members, size, start = RECORDS[name]
    attribute = " __attribute__((packed))" if "packed" in name else ""
    first, cut, second = both_runs(tmp_path, _every_place(members, size, start, attribute))
    reported = {place.partition(" of ")[2].partition("::")[0] for place in cut}
    assert first and first <= reported and second == set()


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("place", JUDGED)
def test_a_known_place_is_judged_by_the_types_of_its_object_and_of_the_access(tmp_path, place):
    text = program("struct message *h = malloc(sizeof *h); const int *l = (const int[]){1, 2}; *l;")
    name, at, accessed = place
    messages = [{"Pointer": "main::1::q!0@1", "Value": f"(x ? main::1::y!0@1 : {MESSAGE_AT.format(name, at, accessed)})"}]
    assert bool(cut_accesses(messages, [symbols(tmp_path, text)], heap_is_bytes=False)) == JUDGED[place]


@pytest.mark.usefixtures("needs_cbmc")
def test_the_accesses_of_a_model_and_of_blocks_of_bytes_are_not_judged(tmp_path):
    value = MESSAGE_AT.format("main::1::m!0@1", 4, "struct tag-pair")
    on_the_heap = MESSAGE_AT.format("symex_dynamic::dynamic_object", 4, "struct tag-pair")
    models = [{"Pointer": f"cast({scope}::dst!0@1, signedbv[8]*)", "Value": value} for scope in ("__VERIFIER_leanc_store", "__CPROVER_contracts_x")]
    own = "static void __VERIFIER_leanc_store(void) { }\n"
    plain, taken = (symbols(tmp_path, text) for text in (program("sizeof(struct message);"), program("__VERIFIER_leanc_store();").replace("int main", f"{own}int main")))
    assert cut_accesses(models, [plain], heap_is_bytes=False) == []
    assert cut_accesses(models, [taken], heap_is_bytes=False) == ["byte 4 of main::1::m"]
    block = [{"Pointer": "main::1::q!0@1", "Value": on_the_heap}]
    assert cut_accesses(block, [plain], heap_is_bytes=False) and cut_accesses(block, [plain], heap_is_bytes=True) == []


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("step", STEPS_OF_THE_PROOF)
def test_the_inductive_gate_refuses_a_cut_store_and_after_its_second_build_a_cut_assigns_entry(tmp_path, monkeypatch, step):
    at, value, is_refused_first, is_refused_then = STEPS_OF_THE_PROOF[step]
    declared = program("").replace("int main", "typedef struct pair pair_type; typedef unsigned number_type; pair_type *p_; number_type n_;\nint main")
    messages = [{"program": "CBMC"}, {"Pointer": "f::q!0@1", "PointsToSet": [], "Value": MESSAGE_AT.format("main::1::m!0@1", 4, "struct tag-pair")}]
    listing = json.dumps(messages)[:-1] + STEPS_HEADING + STEP.format(at, value)
    monkeypatch.setattr(lost_accesses, "cbmc_argv", lambda *_: [])
    monkeypatch.setattr(lost_accesses, "_listing", lambda *_: listing)
    tables = (symbols(tmp_path, declared),)
    builds = [WrittenObjects(tables, stores_are_exact=is_second) for is_second in (False, True)]
    first, then = (lost_access_problem(None, tmp_path, 1, [], written) for written in builds)
    assert [problem is not None for problem in (first, then)] == [is_refused_first, is_refused_then]
    assert all(problem.outcome is Outcome.INCONCLUSIVE and CUT_STORE in problem.describe() for problem in (first, then) if problem)


@pytest.mark.usefixtures("needs_clang")
def test_a_unit_that_spells_the_name_of_the_added_function_is_refused(tmp_path):
    read = read_unit(tmp_path, program("").replace("int main", f"static int {WHOLE_PLACE};\nint main"))
    assert isinstance(read.text, ToolProblem) and WHOLE_PLACE in read.text.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("at, outcome, runs", [(4, Outcome.FAIL, 2), (8, Outcome.PASS, 1)])
def test_the_bounded_gate_takes_the_verdict_of_the_exact_stores(tmp_path, at, outcome, runs):
    result = run_cbmc(layout_project(tmp_path, source=FIELDS.replace("AT", str(at))))
    assert result.outcome is outcome and len({"verify", "stores"} & result.details["raw"].keys()) == runs, result.summary
    assert any("byte 4 of w_tally::1::tally" in note for note in result.details["notes"]) == (runs == 2)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_second_run_without_a_result_is_no_verdict(tmp_path, monkeypatch):
    finished = CbmcGate.execute_checked

    def stopped(gate, mode, *arguments):
        run, problem = finished(gate, mode, *arguments)
        return run, ToolProblem(Outcome.TIMEOUT, "CBMC timed out") if mode == "stores" else problem

    monkeypatch.setattr(CbmcGate, "execute_checked", stopped)
    result = run_cbmc(layout_project(tmp_path, source=FIELDS.replace("AT", "4")))
    assert result.outcome is Outcome.TIMEOUT and result.summary.startswith("CBMC timed out. CBMC loses bytes"), result.summary
