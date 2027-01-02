from __future__ import annotations

from pathlib import Path

import pytest
from record_layout_support import HARNESS, SOURCE_FILE, layout_project

from leanc.backends.cbmc import exact_stores, run_cbmc
from leanc.backends.cbmc.argv import JSON_OUTPUT, SHOW_BYTE_OPERATIONS
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.lost_stores import lost_stores
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import OUTSIDE_THE_NAMED_ARRAY, WRITES_TO_A_LITERAL
from leanc.rules.library_models import HIDDEN_PLACE
from leanc.rules.pointer_uses import KNOWN_OBJECT_CHECK

SOURCE = """#include "w.h"
struct totals { unsigned long sum; unsigned count, last; };
struct summary { unsigned count, last; };
static const unsigned limits[2] = {4, 6};
static const unsigned *limit_of(size_t at) { return &limits[at & 1]; }
unsigned w_tally(const unsigned char *table, size_t count)
{
    union { struct totals *p; unsigned long bits; } from, to;
    struct totals totals = {1, 0, 0};
    struct summary summary = {table[0], *limit_of(count)};
    from.p = &totals;
    to.bits = from.bits;
    *(struct summary *)((char *)to.p + 4) = summary;
    if (count STEP) *(unsigned *)limit_of(count) = 1;
    return (unsigned)(totals.sum >> 32) + totals.count;
}
"""
REBUILT = """#include "w.h"
typedef unsigned char octet;
union parts { unsigned long whole; unsigned short part[4]; };
struct job { union parts at; unsigned long bytes; octet state, tries; };
static void copied(void *to, const void *from, size_t n)
{
    octet *t = to; const octet *f = from;
    for (size_t i = 0; i < n / 2; i++) t[i] = f[i];
    for (size_t i = n / 2; i < n; i++) t[i] = f[i];
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct job jobs[2] = {{{0}, 0, 0, 0}, {{0}, 0, 0, 0}}, *job = &jobs[count & 1], *again;
    copied(&again, &job, sizeof job);
    ((octet *)&again->bytes)[1] = table[0];
    PART
    return (unsigned)(job->bytes >> 8) + (unsigned)(jobs[0].at.whole >> 16);
}
"""
NAMED = """#include <string.h>
#include "w.h"
struct entry { char name[4]; int used; };
static void set(char *to, const char *from) { strcpy(to, from); }
static const char *given(const char *from) { return from; }
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct entry entry = {"", 4}, *first = &entry, *same;
    unsigned char *in = (unsigned char *)&same; const unsigned char *out = (const unsigned char *)&first;
    char text[5] = "aaa";
    for (size_t i = 0; i < 4; i++) in[i] = out[i];
    for (size_t i = 0; i < 4; i++) in[i + 4] = out[i + 4];
    text[3] = count > 3 ? LAST : 0;
    set(same->name, text);
    return table[0] + (unsigned)(strlen(same->name) == 3 ? 4 : 5);
}
"""
READ = (
    NAMED.replace("#include <string.h>\n", "#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n")
    .replace("int used; }", "int used; char *end; }").replace('"aaa"', '"421"').replace("set(same->name, text);", "memcpy(same->name, text, 4);\n    CALL")
    .replace("(unsigned)(strlen(same->name) == 3 ? 4 : 5)", "(VALUE)")
)
SECOND_HALF = "    for (size_t i = 0; i < 4; i++) in[i + 4] = out[i + 4];\n"
END_KEPT = "strtol(same->name, &same->end, 10);"
CALLS_THAT_READ_A_TEXT = {
    "puts": ("puts(same->name);", "1", "1", "'1'"),
    "fputs": ("fputs(same->name, stdout);", "1", "1", "'1'"),
    "atoi": ("int number = atoi(same->name);", "number == 421", "number == 421", "'1'"),
    "atoi, another number": ("int number = atoi(same->name);", "number == 421", "number == 42", "0"),
    "strtol": (END_KEPT, "entry.end == entry.name + 3", "entry.end == entry.name + 3", "'1'"),
    "strtol, a lost end": (END_KEPT, "entry.end == entry.name + 3", "entry.end == 0", "0"),
}
LITERAL = "(char[]){'a', 'a', 'a', 0}"
PART = "jobs[0].at.part[1] = (unsigned short)count;"
TEXT = """#include "w.h"
static const char *copied(const char *from, const char *to)
{
    unsigned char *in = (unsigned char *)&to; const unsigned char *out = (const unsigned char *)&from;
    for (size_t i = 0; i < 4; i++) in[i] = out[i];
    for (size_t i = 0; i < 4; i++) in[i + 4] = out[i + 4];
    return to;
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    const char *text = "aab", *to = copied(text, text + 1);
    return (unsigned)to[1] + (count > 4 ? table[0] : 0);
}
"""
CLEARED = """#include <string.h>
#include "w.h"
struct cell { char text[4]; struct cell *next; };
struct cursor { char *at; };
union kept { struct cell *cell; unsigned long number; };
static unsigned cells(const struct cell *cell)
{
    unsigned found = 0;
    for (; cell; cell = cell->next)
        found += cell->text[0] == 0;
    return found;
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    static struct cell last;
    struct cell first = {"a", &last};
    struct cursor cursor = {first.text};
    union kept kept = {&last};
    memset(first.text, 0, count);
    if (table[0] == 7)
        for (size_t i = 4; i < 8; i++)
            cursor.at[i] = 0;
    return kept.number != 0 && cells(&first) == EXPECTED ? 1 : 9999;
}
"""
CUT_OFF = "the list was cut off"
CLAIM, CALLED = "total <= 4u * 255u", 'LEANC_REACH("called");'
RIGHT, LOST = "total == table[0] + (count & 1 ? 6u : 4u)", "total <= 6"
ONLY_WITH_LOST_BYTES = "LEANC_ASSUME(table[0] > 2 && total <= 6);"


def _gate(tmp_path: Path, claim: str, step: str = "> 4", assumed: str = "") -> StageResult:
    harness = HARNESS.replace(CLAIM, claim).replace(CALLED, f"{assumed} {CALLED}")
    return run_cbmc(layout_project(tmp_path, source=SOURCE.replace("STEP", step), harness=harness))


def _typed_lists(result: StageResult) -> int:
    return sum(JSON_OUTPUT in run.argv for run in result.invocations if SHOW_BYTE_OPERATIONS in run.argv)


def _inserted(result: StageResult, mode: str) -> tuple[bool, bool]:
    [unit] = (Path(argument) for argument in result.details["argv"][mode] if argument.endswith(SOURCE_FILE.removesuffix(".c") + ".i"))
    text = unit.read_text(encoding="utf-8")
    return HIDDEN_PLACE in text, KNOWN_OBJECT_CHECK in text


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_verdict_and_the_vacuity_run_read_the_exact_stores_with_the_pointer_checks(tmp_path):
    result = _gate(tmp_path, RIGHT)
    assert result.outcome is Outcome.PASS, result.summary
    texts = {mode: _inserted(result, mode) for mode in ("verify", "stores", "pointers", "vacuity", "coverage")}
    assert texts == {
        "verify": (False, False), "stores": (True, False), "pointers": (True, True), "vacuity": (True, True), "coverage": (True, False),
    }


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize(
    "claim, step, failure", [(LOST, "> 4", f"assertion {LOST}"), (RIGHT, "== 3", WRITES_TO_A_LITERAL)], ids=["lost bytes", "const object"],
)
def test_the_last_run_reports_what_only_the_exact_stores_or_the_const_objects_show(tmp_path, claim, step, failure):
    result = _gate(tmp_path, claim, step)
    assert result.outcome is Outcome.FAIL and "pointers" in result.details["raw"], result.summary
    assert [report.description for report in result.failures] == [failure]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_an_assumption_that_only_lost_bytes_meet_makes_the_harness_vacuous(tmp_path):
    result = _gate(tmp_path, LOST, assumed=ONLY_WITH_LOST_BYTES)
    assert result.outcome is Outcome.INCONCLUSIVE and result.details["vacuity"]["status"] == "vacuous", result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("claim, outcome", [("total == 'a'", Outcome.PASS), ("total == 'b'", Outcome.FAIL)])
def test_the_pointer_run_compares_the_characters_of_a_text(tmp_path, claim, outcome):
    result = run_cbmc(layout_project(tmp_path, source=TEXT, harness=HARNESS.replace(CLAIM, claim)))
    assert result.outcome is outcome and "pointers" in result.details["raw"], result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("part, claim, typed_lists", [("", "total == table[0]", 0), (PART, "total == table[0] + count", 2)])
def test_the_pointer_checks_are_no_stores_that_lose_bytes(tmp_path, part, claim, typed_lists):
    result = run_cbmc(layout_project(tmp_path, source=REBUILT.replace("PART", part), harness=HARNESS.replace(CLAIM, claim)))
    assert result.outcome is Outcome.PASS and "pointers" in result.details["raw"], result.summary
    assert _typed_lists(result) == typed_lists and "stores" not in result.details["raw"]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("last, outcome", [("0", Outcome.PASS), ("'a'", Outcome.FAIL)])
def test_a_text_behind_a_copied_pointer_stays_inside_the_member_that_a_helper_gets(tmp_path, last, outcome):
    result = run_cbmc(layout_project(tmp_path, source=NAMED.replace("LAST", last), harness=HARNESS.replace(CLAIM, "total == table[0] + 4u")))
    assert result.outcome is outcome and "pointers" in result.details["raw"], result.summary
    assert outcome is Outcome.PASS or OUTSIDE_THE_NAMED_ARRAY in [report.description for report in result.failures]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("is_right", [True, False])
@pytest.mark.parametrize("name", CALLS_THAT_READ_A_TEXT)
def test_a_text_behind_a_copied_pointer_without_a_start_value_is_read_by_the_library(tmp_path, name, is_right):
    call, value, wrong_value, last = CALLS_THAT_READ_A_TEXT[name]
    source = READ.replace("CALL", call).replace("VALUE", value if is_right else wrong_value).replace("LAST", "0" if is_right else last)
    result = run_cbmc(layout_project(tmp_path, source=source, harness=HARNESS.replace(CLAIM, "total == table[0] + 1u")))
    assert result.outcome is (Outcome.PASS if is_right else Outcome.FAIL) and "pointers" in result.details["raw"], result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_text_behind_a_pointer_copied_in_half_is_not_accepted(tmp_path):
    source = READ.replace("CALL", "puts(same->name);").replace("VALUE", "4").replace("LAST", "0").replace(SECOND_HALF, "")
    assert run_cbmc(layout_project(tmp_path, source=source)).outcome is Outcome.FAIL


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("start, outcome", [("", Outcome.INCONCLUSIVE), (" = 0", Outcome.PASS)])
def test_a_start_value_helps_where_printf_reads_the_text_of_a_copied_pointer(tmp_path, start, outcome):
    source = READ.replace("CALL", 'printf("%s", same->name);').replace("VALUE", "4").replace("LAST", "0").replace("*same;", f"*same{start};")
    result = run_cbmc(layout_project(tmp_path, source=source))
    assert result.outcome is outcome, result.summary
    assert outcome is Outcome.PASS or "give it a value where it is declared, for example 0" in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("chosen, outcome", [(f"count > 3 ? given(text) : {LITERAL}", Outcome.PASS), (f"given({LITERAL})", Outcome.INCONCLUSIVE)])
def test_a_compound_literal_lives_on_beside_the_checks_of_a_copied_pointer(tmp_path, chosen, outcome):
    source = NAMED.replace("LAST", "0").replace("set(same->name, text)", f"strcpy(same->name, {chosen})")
    result = run_cbmc(layout_project(tmp_path, source=source, harness=HARNESS.replace(CLAIM, "total == table[0] + 4u")))
    assert result.outcome is outcome, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("claim, outcome", [("total == table[0] + count", Outcome.INCONCLUSIVE), ("total == table[0]", Outcome.FAIL)])
def test_a_list_that_is_cut_off_says_so_and_hides_no_counterexample(tmp_path, monkeypatch, claim, outcome):
    cut_off = ToolProblem(Outcome.ERROR, CUT_OFF)
    monkeypatch.setattr(
        exact_stores, "lost_stores",
        lambda argv, tables, listing: lost_stores(argv, tables, lambda shown: cut_off if JSON_OUTPUT in shown else listing(shown)),
    )
    result = run_cbmc(layout_project(tmp_path, source=REBUILT.replace("PART", PART), harness=HARNESS.replace(CLAIM, claim)))
    problem = result.details["store_problem"]
    assert result.outcome is outcome, result.summary
    assert problem.startswith("CBMC may lose bytes") and CUT_OFF in problem and "src/w.c:16" in problem


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("expected, outcome", [("(count > 0) + 1u", Outcome.INCONCLUSIVE), ("(count > 0)", Outcome.FAIL)])
def test_a_run_with_the_lenient_proof_counts_only_if_it_finds_a_violation(tmp_path, expected, outcome):
    result = run_cbmc(layout_project(tmp_path, source=CLEARED.replace("EXPECTED", expected)))
    assert result.outcome is outcome and result.details["raw"]["pointers"], result.summary
    assert bool(result.details["unknown_pointers"]) == (outcome is Outcome.INCONCLUSIVE)


ONE_OF_TWO_KINDS = """#include "w.h"
#include <stdlib.h>
struct value { int kind; union { double number; char *text; } as; };
static struct value *of(int is_a_text, const char *text)
{
    struct value *v = malloc(sizeof *v);
    if (v == NULL)
        return NULL;
    v->kind = is_a_text;
    if (!is_a_text) {
        v->as.number = 1.5;
        return v;
    }
    v->as.text = malloc(3);
    if (v->as.text == NULL) {
        free(v);
        return NULL;
    }
    for (int i = 0; i < 3; i++)
        v->as.text[i] = text[i];
    return v;
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct value *v = of(table[0] > 7, "id");
    unsigned all = 4;
    if (v != NULL && v->kind) {
        all = v->as.text[1] == 'd' && v->as.text[2] == 0 ? RIGHT : WRONG;
        free(v->as.text);
    }
    free(v);
    return all + 0 * (unsigned)count;
}
"""


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("right, wrong, outcome", [("4", "5000", Outcome.INCONCLUSIVE), ("5000", "4", Outcome.FAIL)])
def test_a_violation_that_the_run_with_every_place_proved_does_not_show_is_no_counterexample(tmp_path, right, wrong, outcome):
    source = ONE_OF_TWO_KINDS.replace("RIGHT", right).replace("WRONG", wrong)
    result = run_cbmc(layout_project(tmp_path, source=source, harness=HARNESS))
    assert result.outcome is outcome, result.summary
    is_named = "declare the pointer members of that union in front of it" in result.summary and "so this is not shown to be a counterexample" in result.summary
    assert is_named == (outcome is Outcome.INCONCLUSIVE)
