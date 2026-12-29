from __future__ import annotations

from functools import reduce
from operator import or_
from pathlib import Path

import pytest
from check_agreement_support import checked_text
from enum_operand_support import SOURCE
from record_layout_support import HARNESS, layout_project

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.array_check_functions import ENDS_IF
from leanc.rules.inserted_checks import KNOWN_OBJECT, OTHER_ARGUMENT
from leanc.rules.union_arrays import ADDED_MEMBER

TABLE = "unsigned w_tally(const unsigned char *table, size_t count);\n"
HEADER = f"#ifndef W_H\n#define W_H\n#include <stddef.h>\n{TABLE}{{}}#endif\n"
ENTRY = "struct entry { int value; int times; };\ninline void set_entry(struct entry *e, int value) { e->value = value; e->times += 1; }\n"
ONE_ENTRY = "unsigned one(struct entry *e, int value) { set_entry(e, value); return (unsigned)e->value; }\n"
ROWS = """static void filled(struct entry *rows, const unsigned char *table, size_t count)
{
    for (size_t i = 0; i < count; i++)
        set_entry(&rows[i], table[i]);
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct entry rows[4] = {{0, 0}}, last = {0, 0};
    filled(rows, table, count);
    return count ? one(&last, rows[count - 1].value) : 0;
}
"""
WORD = "union word { char bytes[4]; unsigned number; };\n"
SUM = """#include <stdarg.h>
#include "w.h"
double sum_of(int n, ...)
{
    va_list list;
    double sum = 0;
    va_start(list, n);
    while (n-- > 0)
        sum += va_arg(list, double);
    va_end(list);
    return sum;
}
"""
MEAN = f"""#include "w.h"
{WORD}static unsigned same(unsigned n) {{ return ((union word)n).number; }}
unsigned w_tally(const unsigned char *table, size_t count)
{{
    double first = count > 0 ? table[0] : 0;
    return same(2) == 2 ? (unsigned)sum_of(2, first, 1.0) + CLAIM : 0;
}}
"""
ITEM = """struct item { char name[4]; unsigned level; const struct item *next; };
unsigned levels(const struct item *item);
"""
LEVELS = """#include "w.h"
static const struct item *skip(const struct item *item) { return item->name[0] ? item : item->next; }
unsigned levels(const struct item *item)
{
    unsigned sum = 0;
    while (item && (item = skip(item))) {
        sum += item->level;
        item = item->next;
    }
    return sum;
}
"""
FOUND = """#include "w.h"
#include <string.h>
static const struct item *skip(const struct item *item, const char *name)
{
    while (item && strcmp(item->name, name) != 0)
        item = item->next;
    return item;
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct item last = {"", 5, 0}, first = {"b", 1, &last};
    memcpy(last.name, "xyz", count);
    last.name[3] = 0;
    const struct item *found = skip(&first, "x");
    return found == (count == 1 ? &last : 0) && levels(&first) == (count ? 6 : 1) + CLAIM ? (table ? 1 : 0) : 9999;
}
"""


def _gate(directory: Path, source: str, more: str, header: str) -> StageResult:
    return run_cbmc(layout_project(directory, source=source, header=HEADER.format(header), harness=HARNESS.replace("count <= 4", "count <= 3"), more_sources=(("src/more.c", more),)))


@pytest.mark.usefixtures("needs_clang")
def test_a_shared_function_gets_the_same_checks_in_every_file(tmp_path):
    texts = (f"{ENTRY}{ONE_ENTRY}", f"typedef unsigned long size_t; struct entry; unsigned one(struct entry *, int);\n{ENTRY}{ROWS}")
    units = []
    for number, text in enumerate(texts):
        (tmp_path / str(number)).mkdir()
        units.append(checked_text(tmp_path / str(number), f'# 1 "{SOURCE}"\n{text}', ()))
    program = reduce(or_, (unit.tells for unit in units))
    alone, together = ([_shared_function(text) for text in made] for made in ([unit.text for unit in units], [unit.text_beside(program) for unit in units]))
    assert ENDS_IF not in alone[0] and ENDS_IF in alone[1]
    assert together == [alone[1], alone[1]]


def _shared_function(text: str) -> str:
    return next(line for line in text.split("\n") if "void set_entry(" in line)


@pytest.mark.usefixtures("needs_toolchain")
def test_the_gate_takes_such_a_function_for_one_definition(tmp_path):
    result = _gate(tmp_path, f'#include "w.h"\n{ROWS}', f'#include "w.h"\nextern inline void set_entry(struct entry *e, int value);\n{ONE_ENTRY}', f"{ENTRY}{ONE_ENTRY.partition(' {')[0]};\n")
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_clang")
def test_the_arguments_of_a_unit_beside_a_refused_one_have_no_marks(tmp_path):
    called = 'static float seen(int n, ...) { __builtin_va_list l; __builtin_va_start(l, n); float f = (float)__builtin_va_arg(l, double); __builtin_va_end(l); return f; }\n'
    unit = checked_text(tmp_path, f'# 1 "{SOURCE}"\n{called}float share(float f, char c) {{ return seen(1, f, c, 1.0f); }}\n', ())
    beside = unit.beside_a_refused_unit().text
    assert OTHER_ARGUMENT in unit.text and f"{ADDED_MEMBER}kind" in unit.text
    assert OTHER_ARGUMENT not in beside and ADDED_MEMBER not in beside
    assert "seen(1, ((double)(f)), ((int)(c)), ((double)(1.0f)))" in beside


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("0", Outcome.ERROR), ("5000", Outcome.FAIL)])
def test_a_refused_unit_reads_and_passes_arguments_as_the_others_do(tmp_path, claim, outcome):
    result = _gate(tmp_path, MEAN.replace("CLAIM", claim), SUM, "double sum_of(int n, ...);\n")
    assert result.outcome is outcome and "union word" in result.summary, result.summary
    assert OTHER_ARGUMENT not in {failure.description for failure in result.failures}


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("0", Outcome.PASS), ("1", Outcome.FAIL)])
def test_private_functions_of_one_name_walk_lists_whose_links_only_the_checks_prove(tmp_path, claim, outcome):
    result = _gate(tmp_path, FOUND.replace("CLAIM", claim), LEVELS, ITEM)
    assert result.outcome is outcome and ("pointers" in result.details["raw"]) == (outcome is Outcome.PASS), result.summary
    assert KNOWN_OBJECT not in {failure.description for failure in result.failures}
