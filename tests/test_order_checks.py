from __future__ import annotations

import re
import subprocess

import pytest
from check_agreement_support import checked_text, whole_program, with_order_checks
from enum_operand_support import SOURCE
from front_end_words_support import run_in

from leanc.backends.cbmc.evaluation_order import OpenOrder
from leanc.rules.clang_tree import Wrap
from leanc.rules.evaluation_order import STORED_BY_MEMBER, UNFIXED_ORDER, OrderCheck
from leanc.rules.inserted_checks import OPEN_ORDER, PROPERTY_CLASS_OF_INSERTED_CHECKS, REPLACED_MEMBER, places_are_apart
from leanc.toolchain.tools import find_cbmc, find_clang

FAILED_RE = re.compile(r"^\[(?P<function>\w+)\.[\w-]+\.\d+\] line \d+ (?P<text>.*): FAILURE$", re.MULTILINE)
SIZES = (1, 2, 4, 8, 24)
RANGES = """
unsigned long nondet_ulong(void);
int main(void)
{{
    unsigned char room[64], other[64];
    unsigned long i = nondet_ulong(), j = nondet_ulong();
    __CPROVER_assume(i <= sizeof room - {m} && j <= sizeof room - {n});
    struct one {{ unsigned char byte[{m}]; }} *p = (struct one *)(room + i);
    struct two {{ unsigned char byte[{n}]; }} *q = (struct two *)(room + j), *r = (struct two *)(other + j);
    __CPROVER_assert(({same}) == (i + {m} <= j || j + {n} <= i), "bytes of one object");
    __CPROVER_assert({others}, "bytes of two objects");
    return 0;
}}
"""
DECLARATIONS = f"""# 1 "{SOURCE}"
enum at {{ FIRST, SECOND }};
struct pair {{ unsigned a, b; }};
struct buf {{ unsigned char *data; unsigned used; unsigned char *next; struct pair pair; struct buf *link; unsigned cells[4]; }};
static unsigned step(unsigned *p) {{ *p += 1; return *p; }}
static unsigned next_of(struct buf *b) {{ return b->next[b->cells[0]++ & 1]; }}
static unsigned first_or_none(struct buf *b) {{ return b == 0 ? 0 : b->next[0]; }}
static unsigned peek_at(struct buf *b) {{ return b->next[0]; }}
static unsigned taken_from(struct buf *b) {{ unsigned c = peek_at(b); b->cells[0]++; return c; }}
static unsigned both(unsigned a, unsigned b) {{ return a + b; }}
"""
BYTES_OF_THE_COUNTER, PLACE_OF_THE_COUNTER = "(unsigned char *)&s.used", "&s.used"
SHAPES = {
    "an element beside a counter": ("s->data[s->used++] = data[n];", BYTES_OF_THE_COUNTER),
    "a byte behind a moved pointer beside a counter": ("s->data[s->used++] = *data++;", BYTES_OF_THE_COUNTER),
    "a byte behind a pointer that moves first": ("s->data[s->used++] = *++data;", "(unsigned char *)&s.used - 1"),
    "a byte behind a pointer that moves back first": ("s->data[s->used--] = *--data;", "(unsigned char *)&s.used + 1"),
    "a cast pointer": ("n = *(unsigned *)data + s->used++;", BYTES_OF_THE_COUNTER),
    "an index that is computed": ("n = data[n * 2 + SECOND] + s->used++;", "(unsigned char *)&s.used - 1"),
    "one cursor beside another": ("*s->next++ = *s->link->next++;", "(unsigned char *)&s.next"),
    "a byte in one arm of a condition": ("n = (n ? 7u : *data) + s->used++;", BYTES_OF_THE_COUNTER),
    "a called function that changes what it gets": ("n = step(&s->used) + *data;", BYTES_OF_THE_COUNTER),
    "a called function that reads behind a member": ("s->data[s->used++] = next_of(s->link);", BYTES_OF_THE_COUNTER),
    "a called function that may get no struct": ("s->data[s->used++] = (n ? n : 1) + first_or_none(s->link);", BYTES_OF_THE_COUNTER),
    "a called function that passes its argument on": ("s->data[s->used++] = taken_from(s->link);", BYTES_OF_THE_COUNTER),
    "a called function that gets a pointer": ("n = step((unsigned *)data) + s->used;", BYTES_OF_THE_COUNTER),
    "arguments of a call": ("n = both(*data, s->used = 1);", BYTES_OF_THE_COUNTER),
    "a chain of stores": ("s->link->used = *(unsigned *)data = n;", "(unsigned char *)&s.link"),
    "members of a struct literal": ("s->pair = (struct pair){n, *data};", "(unsigned char *)&s.pair"),
    "the index of an assigned element": ("s->cells[s->used & 3] = (*(unsigned *)data)++;", BYTES_OF_THE_COUNTER),
}


def _cbmc(tmp_path, text: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "unit.i").write_text(text, encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", "--pointer-check", "--bounds-check"])
    assert "VERIFICATION" in done.stdout, done.stdout[-1500:] + done.stderr[-1500:]
    return done


@pytest.mark.parametrize("m", SIZES)
def test_two_places_are_apart_exactly_when_they_share_no_byte(tmp_path, needs_cbmc, m):
    for n in SIZES:
        same, others = places_are_apart("*p", "*q"), places_are_apart("*p", "*r")
        done = _cbmc(tmp_path, RANGES.format(m=m, n=n, same=same, others=others))
        assert "VERIFICATION SUCCESSFUL" in done.stdout, done.stdout


def _program(shape: str, data: str) -> str:
    objects = "unsigned char room[8] = {0}; struct buf s = {room + 2, 1, room + 2, {0, 0}, &s, {0}}; struct buf t = {room, 1, room + 5, {0, 0}, &s, {0}};"
    link = f"s.link = &t; t.next = {data};" if "s->link->next" in shape or "(s->link)" in shape else ""
    return (
        f"{DECLARATIONS}static void changed(struct buf *s, unsigned char *data, unsigned n) {{ {shape} }}\n"
        f"int main(void) {{ {objects} {link} changed(&s, {data}, 0); return 0; }}\n"
    )


def _failures(tmp_path, text: str) -> set[tuple[str, str]]:
    read = with_order_checks(checked_text(tmp_path / "project", text, ()))
    return set(FAILED_RE.findall(_cbmc(tmp_path, whole_program(read)).stdout))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize(("shape", "counter"), SHAPES.values(), ids=SHAPES)
def test_the_check_of_a_statement_fails_exactly_where_its_places_meet(tmp_path, shape, counter):
    failure = REPLACED_MEMBER if "(struct pair)" in shape else OPEN_ORDER
    assert _failures(tmp_path, _program(shape, "room + 4")) == set()
    assert ("changed", failure) in _failures(tmp_path, _program(shape, counter))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_called_function_that_gets_no_struct_reads_nothing(tmp_path):
    shape = SHAPES["a called function that may get no struct"][0]
    text = _program(shape, "room + 4").replace("s.link = &t;", "s.link = 0;")
    assert "s.link = 0;" in text and _failures(tmp_path, text) == set()


def _check(unit: str = SOURCE, line: int = 3, failure: str = OPEN_ORDER, begin: int = 5) -> OrderCheck:
    return OrderCheck(unit, (unit, line), "changes a and uses *p, which may be the same object", failure, Wrap(begin, 9, "(check, (", "))"))


def _failed(line: int, failure: str = OPEN_ORDER) -> dict:
    return {"description": failure, "sourceLocation": {"file": SOURCE, "line": str(line)}}


def test_a_failed_check_names_its_statement():
    order = OpenOrder((), (_check(), _check(line=4), _check(line=4, failure=REPLACED_MEMBER)))
    [place] = order.failed([_failed(3), _failed(3)]).places
    assert (place.location.short(), place.rule, place.clash) == (f"{SOURCE}:3", UNFIXED_ORDER, _check().clash)
    [stored] = order.failed([_failed(4, REPLACED_MEMBER)]).places
    assert (stored.rule, stored.clash) == (STORED_BY_MEMBER, "")
    [unknown] = order.failed([_failed(9)]).places
    assert (unknown.location.short(), unknown.rule) == (f"{SOURCE}:9", UNFIXED_ORDER)


def test_a_check_that_the_text_of_another_gate_does_not_hold_is_an_open_order():
    harness = "harness/h.c"
    order = OpenOrder((), (_check(), _check(begin=6, line=4), _check(unit=harness)))
    reported = order.without_a_check({_check().key}, harness)
    assert [place.location.short() for place in reported.places] == [f"{SOURCE}:4"]
    assert reported.checks_in(harness) == (_check(unit=harness).wrap,)


def test_the_checks_do_not_count_as_assertions_of_the_harness():
    assert {PROPERTY_CLASS_OF_INSERTED_CHECKS[failure] for failure in (OPEN_ORDER, REPLACED_MEMBER)} == {"evaluation-order"}


@pytest.mark.usefixtures("needs_clang")
def test_the_build_and_cbmc_do_not_agree_where_the_places_meet(tmp_path):
    (tmp_path / "native.c").write_text(
        "#include <stdio.h>\nstruct log { unsigned char used, bytes[4]; };\n"
        "static void put(struct log *log, const unsigned char *data) { log->bytes[log->used++] = *data; }\n"
        "int main(void) { struct log log = {1, {0}}; put(&log, &log.used); return log.bytes[1]; }\n"
    )
    assert run_in(tmp_path, [str(find_clang()), "-o", "native", "native.c"]).returncode == 0
    assert run_in(tmp_path, ["./native"]).returncode == 1
