from __future__ import annotations

import dataclasses
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from cbmc_model_text_support import model_texts
from enum_operand_support import SOURCE, DirectRuns, enum_context
from loop_bounds_support import search_at_once, used_bounds
from record_layout_support import HARNESS, layout_project

from leanc.backends.cbmc import exact_stores, run_cbmc
from leanc.backends.cbmc.argv import JSON_OUTPUT, SHOW_BYTE_OPERATIONS, SHOW_POINTS_TO_SETS
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import hidden_place_model
from leanc.backends.cbmc.lost_stores import (
    TYPE_OF_A_SYSTEM_HEADER_RE, UnreadableListing, exact_lost_stores, lost_stores, may_lose_bytes, shortened_records, stores_into_parts,
)
from leanc.backends.cbmc.operand_conversions import PointerChecks, ReadUnit, operands_converted
from leanc.backends.cbmc.output import PROPERTY_HOLDS, CbmcOutput, interpret_output
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.backends.inductive import gate as inductive_gate
from leanc.backends.inductive import lost_accesses
from leanc.backends.inductive.build_result import InductiveBuild
from leanc.backends.inductive.gate import _Gate
from leanc.backends.inductive.lost_accesses import LOST_STORE, LOST_WRITE, MAY_LOSE_A_STORE, STORES_LABEL, lost_access_problem
from leanc.backends.inductive.problems import inconclusive, tool_error
from leanc.backends.inductive.stand_ins import STEPS_HEADING
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.library_models import HIDDEN_PLACE
from leanc.rules.pointer_bytes import CopiedPointers
from leanc.rules.pointer_stores import LostStore
from leanc.toolchain.tools import find_cbmc, find_clang

DECLARATIONS = f"""# 1 "{SOURCE}"
void *malloc(unsigned long); void *memcpy(void *, const void *, unsigned long); long strtol(const char *, char **, int);
void __CPROVER_assume(_Bool); void __CPROVER_assert(_Bool, const char *);
unsigned nondet_uint(void); int nondet_int(void);
typedef unsigned long word_type;
struct message {{ unsigned long stamp; unsigned level, rest; }};
struct pair {{ unsigned first, second; }};
struct bits {{ unsigned low : 4, high : 28; unsigned second; }};
struct inside {{ struct {{ unsigned low : 4, high : 28; }}; unsigned second; }};
struct holder {{ struct bits part; }};
struct nibbles {{ unsigned char low : 4, high : 4, others[7]; }};
struct answers {{ _Bool on : 1, fast : 1; unsigned char others[7]; }};
struct half {{ unsigned short parts[3]; }};
struct odd {{ unsigned short start; struct half halves[1]; }};
struct field {{ unsigned offset, size; }};
struct writer {{ char *data; unsigned long at; }};
union word {{ struct pair pair; unsigned long number; }};
typedef struct {{ unsigned long stamp; }} unnamed_start;
struct start {{ unsigned long stamp; }};
struct message nondet_message(void);
static struct pair made(unsigned a, unsigned b) {{ return (struct pair){{a, b}}; }}
static void put(struct pair *to, struct pair pair) {{ *to = pair; }}
"""
OPTIONS = ("--unwind", "80", "--unwinding-assertions", "--object-bits", "10")
CHECKS = ("--bounds-check", "--pointer-check")
PLACE = "((char *)&m + 4)"
NUMBER = "(a | (unsigned long)b << 32)"
CLEARED = "m.stamp &= 0xffffffff; m.level = 0;"
OTHER_BITS_KEPT = "a = (a & ~15u) | (o.stamp >> 32 & 15); b = o.level;"
TEXT_READ = f"memcpy(&end, {PLACE}, 8); a = m.stamp >> 32; b = m.level; __CPROVER_assert(end == text + 1, \"the first half is lost\");"
STORES = {
    "a struct": f"*(struct pair *){PLACE} = p;",
    "a statement of several lines": "*(struct pair *)\n((char *)&m\n+ 4)\n= p;",
    "the result of a call": f"*(struct pair *){PLACE} = made(a, b);",
    "a parameter": f"put((struct pair *){PLACE}, p);",
    "a function pointer": f"void (*f)(struct pair *, struct pair) = put; f((struct pair *){PLACE}, p);",
    "an element": f"((struct pair *){PLACE})[0] = p;",
    "a row of a matrix": f"unsigned long (*rows)[1] = (unsigned long (*)[1]){PLACE}; rows[0][0] = {NUMBER};",
    "an element of a member": f"((struct odd *){PLACE})->halves[0] = (struct half){{{{a, a >> 16, b}}}}; b = a >> 16 | b << 16; a = (o.stamp >> 32 & 0xffff) | a << 16;",
    "a pointer that moves": f"struct pair *q = (struct pair *){PLACE}; *q++ = p;",
    "a number": f"*(unsigned long *){PLACE} = {NUMBER};",
    "an addition": f"{CLEARED} *(unsigned long *){PLACE} += {NUMBER};",
    "a step": f"a = 1; b = 0; {CLEARED} ++*(unsigned long *){PLACE};",
    "a member of a union": f"((union word *){PLACE})->number = {NUMBER};",
    "a checked addition": f"__builtin_add_overflow({NUMBER}, 0ul, (unsigned long *){PLACE});",
    "a checked addition through a typedef": f"word_type *sum = (word_type *){PLACE}; __builtin_add_overflow({NUMBER}, 0ul, sum);",
    "an atomic store": f"word_type *q = (word_type *){PLACE}; __atomic_store_n(q, {NUMBER}, 3);",
    "an atomic addition": f"a = 1; b = 0; {CLEARED} __sync_fetch_and_add((unsigned long *){PLACE}, 1ul);",
    "an end pointer": f"const char *text = \"7x\"; char *end; strtol(text, (char **){PLACE}, 10); {TEXT_READ}",
    "an end pointer passed as void": f"char text[] = \"7x\", *end; void *at = {PLACE}; strtol(text, at, 10); {TEXT_READ}",
    "a bit-field": f"((struct bits *){PLACE})->high = a >> 4; {OTHER_BITS_KEPT}",
    "a bit-field behind a pointer that moves": f"struct bits *q = (struct bits *){PLACE}; (q++)->high = a >> 4; {OTHER_BITS_KEPT}",
    "a bit-field of a member": f"((struct holder *){PLACE})->part.high = a >> 4; {OTHER_BITS_KEPT}",
    "a bit-field of a byte": f"((struct nibbles *){PLACE})->high = a & 15; a = (o.stamp >> 32 & ~0xf0u) | (a & 15) << 4; b = o.level;",
    "a truth value of one bit": f"((struct answers *){PLACE})->fast = a & 1; a = (o.stamp >> 32 & ~2u) | (a & 1) << 1; b = o.level;",
    "a place that a condition gives": "int i = nondet_int(); if (i < 4 || i > 4) return 0; *(struct pair *)((char *)&m + i) = p;",
    "one of two objects": f"struct message n = o; struct pair *q = (struct pair *)(nondet_int() ? {PLACE} : (char *)&n + 4); *q = p;"
    f" if (n.level != o.level) m = n; if (m.level == o.level) *(struct pair *){PLACE} = p;",
    "an offset in a table": "static const struct field fields[] = {{0, 4}, {4, 8}}; const struct field *f = fields; *(struct pair *)((char *)&m + f[1].offset) = p;",
    "the place of a writer": f"struct writer writer = {{(char *)&m, 4}}, *w = &writer; *(unsigned long *)(w->data + w->at) = {NUMBER}; w->at += 8;",
    "a heap block": "struct message *h = malloc(sizeof *h); __CPROVER_assume(h != 0); *h = m; struct pair q; memcpy(&q, &p, 8);"
    " *(struct pair *)((char *)h + 4) = q; m = *h;",
}
WHOLE_MEMBERS = "m.stamp = (unsigned)o.stamp | (unsigned long)a << 32; m.level = b;"
EXACT_BEFORE = {
    "a member": f"((struct pair *){PLACE})->first = a; ((struct pair *){PLACE})->second = b;",
    "a bit-field without a name around it": f"((struct inside *){PLACE})->high = a >> 4; {OTHER_BITS_KEPT}",
    "a place that symex does not know": "int i = nondet_int(); if (i < 0 || i > 8 || i % 8 != 4) return 0; *(struct pair *)((char *)&m + i) = p;",
    "a number that ends inside a member": "*(unsigned *)((char *)&m + 7) = a; b = a >> 8 | (o.level & 0xff000000u);"
    " a = (o.stamp >> 32 & 0xffffff) | a << 24;",
    "a buffer": "unsigned char bytes[11]; *(struct pair *)(bytes + 3) = p; p = *(struct pair *)(bytes + 3); m.stamp = (unsigned)o.stamp | (unsigned long)p.first << 32; m.level = p.second;",
    "a literal that a library function writes": f"(void)strtol(\"7\", &(char *){{0}}, 10); {WHOLE_MEMBERS}",
    "a member of a literal": f"(&(struct pair){{0}})->first = a; {WHOLE_MEMBERS}",
    "two reads": f"struct pair q = *(struct pair *){PLACE}; m.stamp = (unsigned)o.stamp | (unsigned long)a << 32; m.level = b; put(&p, q);"
    " __CPROVER_assert(p.first == o.stamp >> 32 && p.second == o.level, \"read\");",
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
OUTSIDE = {
    "a member array of a short block": "struct part { int k; int a[4]; } *q = malloc(8); __CPROVER_assume(q != 0); q->a[0] = 1;",
    "a step in such an array": "struct part { int k; int a[4]; } *q = malloc(8); __CPROVER_assume(q != 0); q->k = 0; q->a[0] = 0; q->a[0]++;",
    "a member of its elements": "struct part { int k; struct pair a[2]; } *q = malloc(12); __CPROVER_assume(q != 0); q->a[0].first = 1;",
    "an array of a union": "union part { long l; int w[2]; } *q = malloc(4); __CPROVER_assume(q != 0); q->w[0] = 1;",
    "a row of a matrix": "int row[3] = {0}, (*q)[2] = (int (*)[2])(void *)row; q[1][0] = 1;",
    "an addition in a row": "int row[3] = {0}, (*q)[2] = (int (*)[2])(void *)row; q[1][0] += 1;",
    "a whole struct": "struct pair *q = malloc(4); __CPROVER_assume(q != 0); *q = p;",
    "an index behind the row": "int rows[2][2] = {0}, (*q)[2] = rows; q[0][a & 3] = 1;",
    "NULL": "struct pair *q = 0; q->second = 1;",
}
RECORDS = {
    "numbers": ("long a; int b, c;", 16, 0),
    "small numbers": ("short a; char b[3]; int c; char d;", 16, 0),
    "arrays of bytes": ("char name[66]; unsigned char rest[6];", 72, 62),
    "records in an array": ("struct { short a; char b; } v[2]; long c;", 16, 0),
    "a union": ("union { long l; char c[8]; } u; short a, b; int c;", 16, 0),
    "bit-fields": ("struct { unsigned a : 3, b : 29; } f; short a, b; long c;", 16, 0),
    "a packed record": ("char a; long b; short c; int d;", 15, 0),
    "a long array": ("char name[70]; short a; int b;", 76, 66),
}
MESSAGE_AT = "byte_extract_little_endian({}, {}, {})"
MAY_LOSE_BYTES = {
    ("main::1::m!0@1", "4", "struct tag-pair"): True,
    ("main::1::m!0@1", "pointer_offset(main::1::q!0@1) + 4", "unsignedbv[32]"): True,
    ("main::1::m!0@1", "7", "signedbv[8]"): False,
    ("main::1::m!0@1", "cast(cast(main::1::i!0@1, signedbv[8]), signedbv[64])", "c_bool[8]"): False,
    ("main::1::bytes!0@1", "4", "struct tag-pair"): False,
    ("main$link1::1::bytes!0@1", "4", "struct tag-pair"): False,
    ("main::1::names!0@1", "4", "unsignedbv[32]"): True,
    ("main::1::m!0@1..rest", "0", "struct tag-pair"): True,
    ("symex_dynamic::dynamic_object$1", "4", "struct tag-pair"): True,
    ('"text, (with) signs"', "4", "struct tag-pair"): False,
    ("(main::1::m!0@1", "4", "struct tag-pair"): True,
}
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
UPDATES = {
    "byte_update_little_endian(m!0@1#2..stamp, 4l, { .first=a!0@1#1, .second=b!0@1#1 }, struct pair)": True,
    "byte_update_little_endian(5ul, 4l, p, unsigned int)": True,
    "byte_update_little_endian(5ul, -4l, p, unsigned int)": True,
    "byte_update_little_endian({ .text=\"), }\\\"\", .sign=',' }, 4l, p, struct pair)": True,
    "byte_update_little_endian(m!0@1#2..stamp, 4l, p": True,
    "byte_update_little_endian(m!0@1#2..stamp, 4l, 7, unsigned char)": False,
    "byte_update_little_endian(m!0@1#2..stamp, -1l, 7, const char)": False,
    "byte_update_little_endian(m!0@1#2..stamp, 4l, 7, const volatile uint8_t)": False,
    "byte_update_little_endian(m!0@1#2..stamp, 4l, 7, const unsigned int)": True,
    "byte_update_little_endian(m!0@1#2..stamp, 4l, 7, octet)": True,
    "byte_update_little_endian(m!0@1#2..stamp, 0l, p, unsigned int)": False,
    "byte_update_little_endian(m!0@1#2..stamp, (signed long int)&x!0@1 % 2l, p, struct pair)": False,
    "byte_update_little_endian(m!0@1#2, 4l, p, struct pair)": False,
    "byte_update_little_endian(dynamic_object$1#2, 4l, p, struct pair)": False,
    "byte_update_little_endian(m!0@1#2..stamp, (signed long int)i!0@1#1, p, struct pair)": False,
    "byte_update_little_endian(m!0@1#2..stamp, 4l + POINTER_OFFSET(q!0@1#1), p, struct pair)": False,
}


NAMES = """typedef unsigned char octet, letter, uint; typedef unsigned long uint8_t; typedef struct { char c; } boxed;
int main(void) { octet a = 0; uint b = 0; uint8_t c = 0; boxed d = {0}; letter e = 0; { typedef unsigned letter; letter f = 0; f = f; } return a + b + c + d.c + e; }
"""
ARE_LEFT_OUT = {"octet": True, "boxed": True, "const octet": True, "letter": False, "uint": False, "uint8_t": False, "struct octet": False}
HEADER_RE = re.compile(r"^\s*#\s*include\s*<([^>]+)>", re.MULTILINE)
OF_ANOTHER_SYSTEM = {"intrin.h", "windows.h"}
ONE_BYTE = {"char", "signed char", "unsigned char"}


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


def symex(tmp_path: Path, name: str, text: str, *shown: str) -> str:
    model = tmp_path / "+model.i"
    model.write_text(hidden_place_model(), encoding="utf-8")
    return cbmc(tmp_path, name, text, str(model), *OPTIONS, *shown)


def verified(tmp_path: Path, name: str, text: str) -> CbmcOutput:
    return interpret_output(symex(tmp_path, name, text, *CHECKS, JSON_OUTPUT, SHOW_POINTS_TO_SETS))


def symbols(tmp_path: Path, text: str) -> SymbolTable:
    table = parse_symbol_table(cbmc(tmp_path, "table.i", text, *SHOW_SYMBOL_TABLE))
    assert not isinstance(table, str), table
    return table


def listed(tmp_path: Path, name: str, text: str, table: SymbolTable) -> frozenset[LostStore]:
    return lost_stores([JSON_OUTPUT, *CHECKS, SHOW_POINTS_TO_SETS], [table], lambda argv: symex(tmp_path, name, text, *argv))


def failed(output: CbmcOutput) -> set[str]:
    assert output.results, output.errors
    return {result["description"] for result in output.results if result["status"] != PROPERTY_HOLDS}


def every_line(text: str) -> frozenset[LostStore]:
    return frozenset(LostStore(SOURCE, line, "main") for line in range(1, text.count("\n") + 1))


def both_runs(tmp_path: Path, text: str) -> tuple[set[str], frozenset[LostStore], set[str]]:
    read, table = read_unit(tmp_path, text), symbols(tmp_path, text)
    first = verified(tmp_path, "first.i", read.text)
    records = shortened_records(first.messages) & {store.record for store in read.inserted.stores}
    lost = listed(tmp_path, "first.i", read.text, table)
    assert may_lose_bytes(first.messages, [table]) or not lost
    exact = read.with_exact_stores(lost or every_line(text), records).text
    assert listed(tmp_path, "second.i", exact, table) == frozenset()
    return failed(first), lost, failed(verified(tmp_path, "second.i", exact))


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("store", STORES)
def test_a_store_across_two_members_is_listed_and_exact_in_the_second_run(tmp_path, store):
    first, lost, second = both_runs(tmp_path, program(f"{STORES[store]} {STORED}"))
    assert first == {"the first half is lost"} and lost and second == set()


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("store", EXACT_BEFORE)
def test_what_cbmc_computes_is_not_listed_and_stays_exact_at_a_hidden_place(tmp_path, store):
    assert both_runs(tmp_path, program(f"{EXACT_BEFORE[store]} {STORED}")) == (set(), frozenset(), set())


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("store", OUTSIDE)
def test_a_hidden_place_keeps_every_check_of_the_access(tmp_path, store):
    read = read_unit(tmp_path, program(OUTSIDE[store]))
    first, second = (failed(verified(tmp_path, "unit.i", text)) for text in (read.text, read.with_exact_stores(every_line(read.text)).text))
    assert first and {check.partition(" in ")[0] for check in first} <= {check.partition(" in ")[0] for check in second}


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("store", SHORTER_RECORDS)
def test_a_record_written_over_the_start_of_a_longer_one_leaves_the_rest_as_it_was(tmp_path, store):
    statements, records, is_lost = SHORTER_RECORDS[store]
    claims = f'__CPROVER_assert(m.stamp == a, "the store is lost"); __CPROVER_assert(m.level == o.level && m.rest == o.rest, "{SHORTENED}");'
    text = program(f"{statements} {claims}")
    read = read_unit(tmp_path, text)
    stored = {place.record for place in read.inserted.stores}
    assert shortened_records(verified(tmp_path, "again.i", read.text).messages) == records and (stored >= records) == is_lost
    assert both_runs(tmp_path, text) == ({SHORTENED} if is_lost else set(), frozenset(), set())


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
def test_the_listed_places_of_a_record_are_exactly_those_that_lose_bytes(tmp_path, name):
    members, size, start = RECORDS[name]
    text = _every_place(members, size, start, " __attribute__((packed))" if "packed" in name else "")
    first, lost, second = both_runs(tmp_path, text)
    assert first and first == {store.function for store in lost} and second == set()


@pytest.mark.usefixtures("needs_cbmc")
def test_only_an_access_of_several_bytes_to_an_object_with_parts_asks_for_the_list(tmp_path):
    own = "static void __VERIFIER_leanc_store(void) { }\n"
    text = program("unsigned char bytes[9]; struct { char first[6], second[6]; } names; bytes[0] = names.first[0] = 0; __VERIFIER_leanc_store();")
    plain, taken = (symbols(tmp_path, text.replace("int main", f"{declared}int main")) for declared in ("void __VERIFIER_leanc_store(void);\n", own))
    judged = {
        access: may_lose_bytes([{"Pointer": "main::1::q!0@1", "Value": f"(x ? main::1::y!0@1 : {MESSAGE_AT.format(*access)})"}], [plain])
        for access in MAY_LOSE_BYTES
    }
    assert judged == MAY_LOSE_BYTES
    of_a_model = [{"Pointer": "cast(__VERIFIER_leanc_store::dst!0@1, x*)", "Value": MESSAGE_AT.format("main::1::m!0@1", 4, "struct tag-pair")}]
    assert [may_lose_bytes(of_a_model, [table]) for table in (plain, taken)] == [False, True]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_the_typed_list_only_narrows_what_the_plain_one_finds(tmp_path):
    text = program("((unsigned *)&m.stamp)[1] = a;\n*(struct pair *)((char *)&m + 4) = p;\nfor (int i = 0; i < a % 3; i++) ((struct pair *)&m)[i] = p;")
    table, plain = symbols(tmp_path, text), symex(tmp_path, "unit.i", text, SHOW_BYTE_OPERATIONS)
    typed = symex(tmp_path, "unit.i", text, SHOW_BYTE_OPERATIONS, JSON_OUTPUT)
    first = text[: text.index("((unsigned *)")].count("\n")
    in_parts, lost = stores_into_parts(plain, [table]), exact_lost_stores(typed, [table])
    assert {store.line - first for store in in_parts} == {0, 1, 2} and {store.line - first for store in lost} == {1}
    assert {(store.file, store.function, store.is_in_the_library) for store in in_parts} == {(SOURCE, "main", False)}
    assert exact_lost_stores(typed, [{}]) == lost and exact_lost_stores(typed, []) >= lost
    for answer in (typed, typed[:-200], "[]", re.sub(r'"numOfUpdates": "?\d+', '"numOfUpdates": 0', typed), ToolProblem(Outcome.ERROR, "out of memory")):
        found = lost_stores([], [table], lambda argv: answer if JSON_OUTPUT in argv else plain)
        assert found == (lost if answer == typed else in_parts)
        assert all(bool(store.doubt) == (answer != typed) for store in found)


IN_A_BLOCK_OF_ANY_SIZE = f"""# 1 "{SOURCE}"
struct entry {{ char name[4]; unsigned used; }};
int main(void)
{{
    unsigned long n, first = 8 / sizeof(ELEMENT);
    __CPROVER_assume(n == first || n == 2 * first);
    char *p = __CPROVER_allocate(n * sizeof(ELEMENT), 1);
    *(unsigned short *)(p + 5) = 0x0102;
    char *text = n == first ? p : p + 8;
    int at = 0;
    while (text[at] != 0) at++;
    __CPROVER_assert(at == 0 && p[4] == 0 && p[5] == 2 && p[6] == 1 && p[7] == 0, "every byte is stored");
    __CPROVER_assert(n == first || p[13] == 0, "no other byte is stored");
    return 0;
}}
"""
IS_A_BYTE = {"char": True, "unsigned char": True, "unsigned short": False, "unsigned": False, "struct entry": False}


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("element, is_a_byte", IS_A_BYTE.items())
def test_a_store_that_a_condition_repeats_is_exact_only_in_a_block_of_bytes(tmp_path, element, is_a_byte):
    text = IN_A_BLOCK_OF_ANY_SIZE.replace("ELEMENT", element)
    table, plain = symbols(tmp_path, text), symex(tmp_path, "unit.i", text, SHOW_BYTE_OPERATIONS)
    assert text[: text.index("while")].count("\n") in {store.line for store in stores_into_parts(plain, [table])}
    assert ({store.line for store in listed(tmp_path, "unit.i", text, table)} == set()) == is_a_byte
    assert failed(verified(tmp_path, "unit.i", text)) == set()


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_a_list_that_cannot_be_read_is_no_list_without_a_lost_store(tmp_path):
    text = program(STORES["a struct"])
    table, listing = symbols(tmp_path, text), symex(tmp_path, "unit.i", text, SHOW_BYTE_OPERATIONS)
    for broken in ("", listing.replace("Byte Updates:", ""), listing[:-200], re.sub(r"updates: \d+", "updates: 0", listing)):
        with pytest.raises(UnreadableListing):
            stores_into_parts(broken, [table])
    no_answer = ToolProblem(Outcome.TIMEOUT, "CBMC timed out")
    assert lost_stores([], [table], lambda _: no_answer) is no_answer
    in_a_model = re.sub(r"file \S+ (line \d+) function main", r"file <builtin-library-x> \1 function __VERIFIER_leanc_x", listing)
    assert stores_into_parts(in_a_model, [table]) == frozenset()
    [in_the_library] = stores_into_parts(in_a_model.replace("__VERIFIER_leanc_x", "strtol"), [table])
    assert in_the_library.is_in_the_library and "strtol()" in in_the_library.describe()


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("update, may_miss", UPDATES.items())
def test_a_plain_update_is_read_by_its_signs(update, may_miss):
    listing = f"\nByte Updates:\n// 7 file a b.c line 5 function f\nx!0@1#2 == {update}\n\nNumber of byte updates: 1\n"
    assert stores_into_parts(listing, []) == (frozenset({LostStore("a b.c", 5, "f")}) if may_miss else frozenset())


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("name, is_left_out", ARE_LEFT_OUT.items())
def test_a_type_name_stands_for_one_byte_only_where_every_type_of_that_name_does(tmp_path, name, is_left_out):
    update = f"byte_update_little_endian(m!0@1#2..stamp, 4l, 7, {name})"
    listing = f"\nByte Updates:\n// 7 file a.c line 5 function f\nx!0@1#2 == {update}\n\nNumber of byte updates: 1\n"
    assert (stores_into_parts(listing, [symbols(tmp_path, NAMES)]) == frozenset()) == is_left_out


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_no_wide_type_of_the_c_library_passes_for_a_type_of_the_project(tmp_path):
    headers = {header for text in model_texts(Path(find_cbmc()).read_bytes()) for header in HEADER_RE.findall(text)} - OF_ANOTHER_SYSTEM
    unit = tmp_path / "headers.c"
    unit.write_text("#define _GNU_SOURCE\n" + "".join(f"#include <{header}>\n" for header in sorted(headers)), encoding="utf-8")
    dump = subprocess.run([find_clang(), "-fsyntax-only", "-Xclang", "-ast-dump=json", str(unit)], capture_output=True, text=True, check=True).stdout
    typedefs = {node["name"]: node["type"] for node in json.loads(dump)["inner"] if node["kind"] == "TypedefDecl"}
    wide = {name for name, named in typedefs.items() if named.get("desugaredQualType", named["qualType"]) not in ONE_BYTE}
    assert len(wide) > 200 and {name for name in wide if not TYPE_OF_A_SYSTEM_HEADER_RE.fullmatch(name)} == set()


@pytest.mark.usefixtures("needs_cbmc")
def test_the_functions_that_check_a_pointer_are_no_stores_of_the_program(tmp_path):
    text = program("").replace("int main", "_Bool __VERIFIER_known_object_place(const void *p) { return p != 0; }\nint main")
    update = "byte_update_little_endian(m!0@1#2..stamp, -1l, 7, letter)"
    place = "file <builtin-library-__VERIFIER_known_object> line 28 function __VERIFIER_known_object"
    probe = [{"Pointer": "__VERIFIER_known_object_place::1::first!0@1", "Value": MESSAGE_AT.format("main::1::m!0@1", 0, "struct tag-pair")}]
    for name, tables, is_a_store in (("_place", [], False), ("", [], False), ("_moved", [], True), ("_place", [symbols(tmp_path, text)], True)):
        listing = f"\nByte Updates:\n// 7 {place}{name}\nx!0@1#2 == {update}\n\nNumber of byte updates: 1\n"
        assert bool(stores_into_parts(listing, tables)) == is_a_store
        assert name != "_place" or may_lose_bytes(probe, tables) == is_a_store


@pytest.mark.usefixtures("needs_clang")
def test_a_unit_that_spells_the_name_of_the_added_function_is_refused(tmp_path):
    read = read_unit(tmp_path, program("").replace("int main", f"static int {HIDDEN_PLACE};\nint main"))
    assert isinstance(read.text, ToolProblem) and HIDDEN_PLACE in read.text.summary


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


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("store, is_cut_off, is_lost", [("a struct", False, True), ("a member", False, False), ("a struct", True, True)])
def test_the_inductive_gate_reads_the_stores_from_the_list_of_byte_operations(tmp_path, monkeypatch, store, is_cut_off, is_lost):
    def listing(_, label, argv):
        if is_cut_off and argv[-1] == JSON_OUTPUT:
            return tool_error("the list was cut off")
        return symex(tmp_path, "unit.i", text, *argv) if label == STORES_LABEL else accesses

    text = program((STORES | EXACT_BEFORE)[store])
    accesses = symex(tmp_path, "unit.i", text, JSON_OUTPUT, SHOW_POINTS_TO_SETS).rstrip().removesuffix("]") + STEPS_HEADING
    monkeypatch.setattr(lost_accesses, "cbmc_argv", lambda *_: [])
    monkeypatch.setattr(lost_accesses, "_listing", listing)
    problem = lost_access_problem(None, tmp_path, 1, [], [symbols(tmp_path, text)])
    assert (problem is not None) == is_lost
    if is_lost:
        [found] = problem.lost_stores
        assert problem.outcome is Outcome.INCONCLUSIVE and problem.describe() == f"{MAY_LOSE_A_STORE if is_cut_off else LOST_STORE}: {SOURCE}:{found.line}"


FIRST_STORE, SECOND_STORE = (frozenset({LostStore("src/a.c", line, "f")}) for line in (3, 5))
AS_WRITTEN, CHECKED, COPIES = PointerChecks.NONE, PointerChecks.EVERY_ACCESS, PointerChecks.COPIED_POINTERS
PLACES, PROGRAM = PointerChecks.WITHOUT_OFFSETS, SimpleNamespace(instrumented=None)
BUILDS = {
    "nothing lost": ([None], [], None),
    "a store": ([FIRST_STORE, None], [(AS_WRITTEN, FIRST_STORE)], None),
    "a store that another one hid": (
        [FIRST_STORE, SECOND_STORE, None], [(AS_WRITTEN, FIRST_STORE), (AS_WRITTEN, FIRST_STORE | SECOND_STORE)], None,
    ),
    "an assigns entry": ([FIRST_STORE | SECOND_STORE, SECOND_STORE], [(AS_WRITTEN, FIRST_STORE | SECOND_STORE)], SECOND_STORE),
    "a lost access": ([(), None], [(CHECKED, frozenset())], None),
    "a lost access that stays": ([(), ()], [(CHECKED, frozenset())], ()),
    "a lost access and a store": ([(), FIRST_STORE, None], [(CHECKED, frozenset()), (CHECKED, FIRST_STORE)], None),
    "a store and a lost access": ([FIRST_STORE, (), None], [(AS_WRITTEN, FIRST_STORE), (CHECKED, FIRST_STORE)], None),
}
BUILDS_OF_COPIES = {
    "a copied pointer": ([None, None], [(COPIES, frozenset())], None),
    "a store beside a copied pointer": ([FIRST_STORE, None, None], [(AS_WRITTEN, FIRST_STORE), (COPIES, FIRST_STORE)], None),
    "a store that only the checks show": (
        [None, FIRST_STORE, None], [(COPIES, frozenset()), (COPIES, FIRST_STORE)], None,
    ),
    "a store and a place that is not proved": (
        [None, FIRST_STORE, (), None], [(COPIES, frozenset()), (COPIES, FIRST_STORE), (PLACES, FIRST_STORE)], None,
    ),
    "a store that the checks still lose": (
        [None, FIRST_STORE, FIRST_STORE, FIRST_STORE], [(COPIES, frozenset()), (COPIES, FIRST_STORE), (PLACES, FIRST_STORE)], FIRST_STORE,
    ),
}


@pytest.mark.parametrize("name", BUILDS | BUILDS_OF_COPIES)
def test_the_inductive_gate_builds_again_until_no_store_is_lost(monkeypatch, name):
    found, builds, left = (BUILDS | BUILDS_OF_COPIES)[name]
    answers = iter(
        None if lost is None else dataclasses.replace(inconclusive(Reason.GATE_INCONCLUSIVE, LOST_STORE if lost else LOST_WRITE), lost_stores=frozenset(lost))
        for lost in found
    )
    made, absorbed = [], []
    monkeypatch.setattr(inductive_gate, "start_vacuity", lambda *_: None)
    monkeypatch.setattr(inductive_gate, "start_replay_build", lambda *_: None)
    monkeypatch.setattr(inductive_gate, "copied_pointers", lambda _: CopiedPointers(("double",) if name in BUILDS_OF_COPIES else ()))
    monkeypatch.setattr(
        inductive_gate, "build_inductive", lambda _, checks, lost, *, blocks_of_bytes: made.append((checks, lost)) or InductiveBuild(verify=PROGRAM, vacuity=PROGRAM),
    )
    monkeypatch.setattr(_Gate, "absorb_build", lambda _, build: absorbed.append(build))
    monkeypatch.setattr(_Gate, "lost_access", lambda *_, **__: next(answers))
    monkeypatch.setattr(_Gate, "verify", lambda *_: None)
    monkeypatch.setattr(_Gate, "vacuity", lambda *_: None)
    gate = _Gate(SimpleNamespace(spec=SimpleNamespace(inductive=SimpleNamespace(harness=""))), 0.0, InductiveBuild(verify=PROGRAM, vacuity=PROGRAM), {"notes": []})
    problem = gate.check_programs(None)
    assert made == builds and next(answers, "no more") == "no more"
    assert (problem is None) == (left is None) and (problem is None or problem.lost_stores == frozenset(left))
    assert bool(absorbed) == (problem is None and bool(builds))
