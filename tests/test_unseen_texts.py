from __future__ import annotations

import re
from pathlib import Path

import pytest
from check_agreement_support import NO_ARRAY, checked_text
from front_end_words_support import run_in
from record_layout_support import SOURCE_FILE, layout_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.findings import HOW_TO_STAY_WITHIN_THE_LIMIT
from leanc.backends.cbmc.library_models import array_check_model, library_models
from leanc.backends.cbmc.operand_conversions import ReadUnit
from leanc.foundation.status import Outcome
from leanc.rules.array_check_functions import ARRAY_CHECK_FUNCTIONS, COMPARED_BYTES
from leanc.rules.array_flows import ARRAY, COPIED, IN_FRONT_OF_MORE, copies_a_text_unseen, flow, open_array_of, slot
from leanc.rules.inserted_checks import OUTSIDE_THE_NAMED_ARRAY
from leanc.rules.library_models import COPIED_BESIDE_AN_UNSEEN_TEXT, OVERLAPPING_TEXTS
from leanc.rules.stored_arrays import APPENDING
from leanc.toolchain.tools import find_cbmc

pytestmark = pytest.mark.usefixtures("needs_clang")

COPIES = ("strcpy", "strncpy", "strcat", "strncat")
DECLARATIONS = """typedef unsigned long size_t;
char *strcpy(char *, const char *); char *strcat(char *, const char *); char *strncpy(char *, const char *, size_t); char *strncat(char *, const char *, size_t);
void *memcpy(void *, const void *, size_t);
struct inner { char code[4]; };
struct item { char first[12]; int id; struct inner in; char name[4], full[8], rows[2][4], mark, more[3]; char last[48]; };
struct wide { char code[12]; }; struct person { char name[4], city[4]; }; struct cursor { char *at, *end; }; struct tail { int n; char text[1]; };
struct list { char first[12]; struct person of[2]; struct tail tail; char last[48]; };
"""
CALLS = {"strcpy": "char *(*const copy)(char *, const char *) = strcpy;", "strncpy": "char *(*const copy)(char *, const char *, size_t) = strncpy;"}
UNSEEN = {
    "the function as a value": "{f} copy(p->name, text{n});", "the function behind a star": "(*{name})(p->name, text{n});", "the struct as bytes": "COPY((char *)p + 20, text);",
    "a struct as bytes": "COPY((char *)&p->in, text);", "a row as bytes": "COPY((char *)&p->rows[0], text);", "a single member": "COPY(&p->mark, text);",
    "a struct over an array": "COPY(((struct wide *)p->name)->code, text);", "a struct in front of more": "struct tail *tail = &l->tail; COPY(tail->text, l->TEXT);",
    "a struct behind its member": "COPY(((struct person *)l->of[0].city)->city, l->TEXT);", "an assumption": "__CPROVER_assume(COPY(p->name, text) != 0);",
    "a place beside another": "struct cursor c = {p->name, p->full}; c.at += 4; *c.end = 0; COPY(c.at, text);",
    "a list of pointers": "struct cursor c = {p->last, p->name}; char **at = &c.at; COPY(at[1], text);",
}
CHANGED_AS_A_NUMBER = "union { char *at; unsigned long number; } u = {p->name}; u.number += 1; COPY(u.at, text);"
SEEN = {
    "two members": "COPY(p->name, text);", "a pointer": "char *at = p->full; COPY(at + 1, text);", "rows": "COPY(p->rows[1], text);", "a list": "COPY(l->of[1].city, l->TEXT);",
    "a buffer": "char buffer[60] = {0}; char *text2 = buffer + 40; text2[0] = 'a'; COPY(buffer, text2);", "a cursor of another text": "struct cursor c = {p->last}; c.at++; COPY(p->name, text);",
}
SMALL, LONG = 2, 9
FAILURE_RE = re.compile(r"^\[(\S+)\] (?:line \d+ )?(.*): FAILURE$", re.MULTILINE)


def _program(code: str, name: str, length: int) -> str:
    size = {"strncpy": ", 3" if length == SMALL else ", 44", "strncat": ", 90"}.get(name, "")
    place = "first" if name == "strncpy" else "last"
    code = re.sub(r"\bCOPY\((.*), ((?:l->)?\w+)\)", rf"{name}(\1, \2{size})", code).replace("l->TEXT", f"&l->{place}[0]")
    code = code.replace("{f}", CALLS.get(name, "")).replace("{name}", name).replace("{n}", size)
    filled = f"for (int i = 0; i < {length}; i++) p->{place}[i] = l->{place}[i] = 'a';"
    objects = f"struct item item = {{0}}, *p = &item; struct list list = {{0}}, *l = &list; {filled} char *text = p->{place}; (void)text;"
    return f"{DECLARATIONS}int main(void) {{ {objects} {code} return 0; }}\n"


def _whole(read: ReadUnit) -> str:
    assert isinstance(read.text, str), read.text.summary
    called = {name for name in (*COPIES, COMPARED_BYTES) if name in read.text}
    models = library_models(called, (), malloc_may_fail=False, objects=lambda: NO_ARRAY, every_text_is_seen=read.tells.every_text_is_seen)
    return "".join([read.text, array_check_model() if any(name in read.text for name in ARRAY_CHECK_FUNCTIONS) else "", models.text])


def _failures(directory: Path, code: str, name: str, length: int) -> set[str]:
    (directory / "model.i").write_text(_whole(checked_text(directory, _program(code, name, length), ())), encoding="utf-8")
    done = run_in(directory, [str(find_cbmc()), "model.i", "--unwind", "50", "--unwinding-assertions"])
    assert "VERIFICATION" in done.stdout, done.stdout[-1500:] + done.stderr[-1500:]
    return {text for _, text in FAILURE_RE.findall(done.stdout)}


def _is_seen(directory: Path, code: str, name: str) -> bool:
    read = checked_text(directory, _program(code, name, LONG), ())
    return isinstance(read.text, str) and read.tells.every_text_is_seen


@pytest.mark.parametrize("name", COPIES)
def test_a_way_that_the_checks_do_not_see_is_told(tmp_path, name):
    is_checked_in_assumptions = name in APPENDING
    seen = [shape for shape, code in (*UNSEEN.items(), ("a number", CHANGED_AS_A_NUMBER)) if _is_seen(tmp_path, code, name)]
    assert seen == ["an assumption"] * is_checked_in_assumptions
    assert [code for code in SEEN.values() if not _is_seen(tmp_path, code, name)] == []


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("name", CALLS)
@pytest.mark.parametrize("shape", UNSEEN)
def test_a_copy_inside_one_object_that_no_check_sees_is_never_accepted(tmp_path, shape, name):
    assert _failures(tmp_path, UNSEEN[shape], name, LONG) & {COPIED_BESIDE_AN_UNSEEN_TEXT, OUTSIDE_THE_NAMED_ARRAY}


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("name", CALLS)
@pytest.mark.parametrize("shape", SEEN)
def test_a_copy_inside_one_object_that_the_checks_see_is_judged(tmp_path, shape, name):
    assert _failures(tmp_path, SEEN[shape], name, SMALL) == set()
    assert shape == "a buffer" or OUTSIDE_THE_NAMED_ARRAY in _failures(tmp_path, SEEN[shape], name, LONG)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("name", CALLS)
def test_a_copy_through_a_function_pointer_between_two_objects_is_accepted(tmp_path, name):
    assert _failures(tmp_path, UNSEEN["the function as a value"].replace("text", "l->TEXT"), name, SMALL) == set()


@pytest.mark.usefixtures("needs_cbmc")
def test_an_overlap_beside_an_unseen_text_stays_an_overlap(tmp_path):
    code = 'struct cursor c = {p->name}; strcpy(c.at, "ab"); strcpy(p->last + 1, p->last);'
    assert _failures(tmp_path, code, "strcpy", LONG) == {COPIED_BESIDE_AN_UNSEEN_TEXT, "strcpy src/dst overlap"}
    assert "strcpy src/dst overlap" in OVERLAPPING_TEXTS


def test_a_text_is_unseen_only_where_one_can_reach_a_copy():
    copied, noted = flow("member at", COPIED), flow(ARRAY, "member at")
    of_the_struct = {flow(IN_FRONT_OF_MORE, open_array_of("struct tail")), flow(open_array_of("struct tail"), COPIED)}
    assert not any(map(copies_a_text_unseen, ({copied}, {noted}, {noted, flow("member to", COPIED)}, {flow(ARRAY, COPIED)}, {flow(ARRAY, slot("set", 0)), flow(slot("set", 0), COPIED)})))
    assert all(map(copies_a_text_unseen, ({copied, noted}, {noted, flow("member at", slot("set", 0)), flow(slot("set", 0), COPIED)}, of_the_struct)))


def test_a_struct_without_a_named_member_ends_in_no_open_array(tmp_path):
    code = "struct gap { int : 0; }; struct frame { int key; struct gap gaps[1]; int level; }; int f(struct frame *frame) { return frame->level; }\n"
    assert not any(IN_FRONT_OF_MORE in step for step in checked_text(tmp_path, code, ()).tells.array_flows)


THROUGH_A_POINTER = """#include "w.h"
#include <string.h>
struct line { char mark[SIZE]; int gap; char text[12]; };
static char *(*const copy)(char *, const char *) = strcpy;
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct line line = {"", 0, "ab"};
    copy(line.mark, line.text);
    return table[0] + (unsigned)line.gap * 0 + (unsigned)count * 0;
}
"""


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("size", ["2", "4"])
def test_the_gate_answers_inconclusive_and_names_the_call(tmp_path, size):
    result = run_cbmc(layout_project(tmp_path, source=THROUGH_A_POINTER.replace("SIZE", size)))
    assert result.outcome is Outcome.INCONCLUSIVE and result.failures == [], result.summary
    [reason] = result.details["cbmc_limits"]
    assert reason == f"{SOURCE_FILE}:8 in w_tally(): {COPIED_BESIDE_AN_UNSEEN_TEXT}; {HOW_TO_STAY_WITHIN_THE_LIMIT[COPIED_BESIDE_AN_UNSEEN_TEXT]}"
