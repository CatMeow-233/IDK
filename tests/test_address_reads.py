from __future__ import annotations

import pytest
from call_shapes_support import HEAD, failed_checks
from check_agreement_support import checked_text
from native_replay_support import HEADER, replay_project

from leanc.backends.cbmc import address_reads, run_cbmc
from leanc.backends.cbmc.assumptions import ADDRESS_READ_AS_A_NUMBER
from leanc.backends.cbmc.native_replay import RULE_ID
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.address_reads import READS_AN_ADDRESS

TYPES = (
    "struct pair { int a, b; };\n"
    "struct value { int kind; union { int number; const char *text; float share; char bytes[8]; struct pair pair; int low : 3; } as; union { short count; struct value *next; }; };\n"
    "union numbers { int a; long b; }; union pointers { char *a; int *b; };\n"
)
READS = {
    "a member": ("return v->as.number;", {"`number` beside `text`"}),
    "a member of an object": ("struct value own = *v; return own.as.number;", {"`number` beside `text`"}),
    "a member of an unnamed union": ("return v->count;", {"`count` beside `next`"}),
    "an element and a member of a member": ("return v->as.bytes[n & 7] + v->as.pair.b;", {"`bytes` beside `text`", "`pair` beside `text`"}),
    "a member that changes": ("v->as.number += 2; v->count++; return 0;", {"`number` beside `text`", "`count` beside `next`"}),
    "a place that changes": ("struct value *at = v; return (at++)->as.number;", {"`number` beside `text`"}),
    "a floating member": ("return v->as.share > 1;", {"`share` beside `text`"}),
}
RESULTS_THAT_ARE_ZERO = {"a member that changes", "a floating member"}
NO_READ = {
    "a pointer": "return v->as.text != 0;",
    "a stored number": "v->as.number = n; return n;",
    "a copy of the union": "struct value own = *v; return own.kind;",
    "unions of one kind": "union numbers own = {n}; char c = 0; union pointers p = {&c}; return own.a + (int)own.b + *p.a;",
    "the size of a member": "return (int)sizeof(v->as.number);",
}
SETTINGS = HEADER + """struct setting { char name[6]; int is_text; union { int number; const char *text; } value; };
int number_of(const struct setting *s, int n, const char *name);
"""
NUMBER_OF = """#include <string.h>
#include "p.h"
int twice(int value) { return value * 2; }
int number_of(const struct setting *s, int n, const char *name)
{
    for (int i = 0; i < n; i++)
        if (strcmp(s[i].name, name) == 0)
            return READ;
    return 0;
}
"""
ASKED_FOR_A_NAME = """int main(void)
{
    struct setting s[3] = {{"width", 0, {.number = 80}}, {"title", 1, {.text = "untitled"}}, {"depth", 0, {.number = 24}}};
    char name[6] = "";
    for (int i = 0; i < 5; i++)
        name[i] = nondet_char();
    int found = number_of(s, 3, name);
    LEANC_REACH("called");
    assert(found >= 0 && found <= 80 && twice(1) == 2);
    return 0;
}
"""
UNCHECKED, CHECKED = "s[i].value.number", "s[i].is_text ? 0 : s[i].value.number"


def _function(code: str) -> str:
    return f"{HEAD}{TYPES}int f(struct value *v, int n) {{ {code} }}\n"


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", [*READS, *NO_READ])
def test_every_number_that_is_read_beside_a_pointer_is_listed(tmp_path, name):
    code, expected = READS[name] if name in READS else (NO_READ[name], set())
    read = checked_text(tmp_path, _function(code), ())
    assert isinstance(read.text, str), read.text.summary
    assert {listed.partition(" at ")[0] for listed in read.tells.address_reads} == expected
    assert all(listed.endswith(f"src/impl.c:{_function(code)[: _function(code).index('int f(')].count(chr(10))}") for listed in read.tells.address_reads)
    assert READS_AN_ADDRESS not in read.text and (READS_AN_ADDRESS in read.with_address_reads(read.tells)) == bool(expected)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", READS)
def test_the_question_is_answered_with_yes_only_where_an_address_was_stored(tmp_path, name):
    main = """int main(void) { static struct value texts[2], numbers[2]; texts[0].as.text = "ab"; texts[0].next = texts; numbers[0].as.number = 1; numbers[0].count = 1;
        int found = f(OF, 0); __CPROVER_assert(found == VALUE, "its value"); return 0; }\n"""
    main = main.replace("VALUE", "0" if name in RESULTS_THAT_ARE_ZERO else "1")
    for of, holds_an_address in (("texts", True), ("numbers", False)):
        read = checked_text(tmp_path / of, _function(READS[name][0]) + main.replace("OF", of), ())
        failed = failed_checks(tmp_path, read.with_address_reads(read.tells))
        assert (("f", READS_AN_ADDRESS) in failed) is holds_an_address
        assert holds_an_address or ("main", "its value") not in failed


def _verdict(tmp_path, read: str, **more) -> StageResult:
    return run_cbmc(replay_project(tmp_path, ASKED_FOR_A_NAME, NUMBER_OF.replace("READ", read), SETTINGS, **{"unwind": 7, **more}))


def _tells_of_the_read(result: StageResult) -> bool:
    [told] = [text for text in result.details["assumptions"] if text.startswith(ADDRESS_READ_AS_A_NUMBER)]
    return told.endswith("`number` beside `text` at src/p.c:8")


@pytest.mark.usefixtures("needs_toolchain")
def test_an_address_that_reaches_a_claim_is_found_by_the_native_replay(tmp_path):
    result = _verdict(tmp_path, UNCHECKED)
    assert result.outcome is Outcome.INCONCLUSIVE and RULE_ID in {item.rule_id for item in result.diagnostics}, result.summary
    assert "fails the check `found >= 0 && found <= 80" in result.summary and _tells_of_the_read(result)


@pytest.mark.usefixtures("needs_toolchain")
def test_a_program_that_checks_its_tag_passes_and_the_verdict_names_the_read(tmp_path):
    result = _verdict(tmp_path, CHECKED)
    assert result.outcome is Outcome.PASS and _tells_of_the_read(result), result.summary


@pytest.mark.usefixtures("needs_toolchain")
def test_without_a_native_replay_the_verdict_still_names_the_read(tmp_path, monkeypatch):
    monkeypatch.setattr(address_reads, "with_address_reads", None)
    result = _verdict(tmp_path, UNCHECKED, gates=("compile", "cbmc"))
    assert result.outcome is Outcome.PASS and _tells_of_the_read(result), result.summary
