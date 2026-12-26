from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from front_end_words_support import run_in
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, tally_context, tally_spec_data
from inductive_gate_support import codes
from record_layout_support import HARNESS, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.program_inputs import prepare_inputs
from leanc.backends.inductive import run_inductive
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.array_flows import followed_slots
from leanc.rules.inserted_checks import OUTSIDE_THE_NAMED_ARRAY
from leanc.toolchain.tools import find_cbmc

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """typedef unsigned long size_t;
char *strcpy(char *, const char *); char *strcat(char *, const char *); void *memset(void *, int, size_t); void *memcpy(void *, const void *, size_t); size_t strlen(const char *);
struct inner { char code[4]; };
struct item { int id; char name[4], full[8], rows[3][4]; struct inner inner; char word[8]; int last; };
static const struct item ab = {7, "ab", "abcdefg", {"ab", "ab", "ab"}, {"ab"}, "abcdefg", 9};
"""
HELPERS = {
    "set": "static void set@(char *d, const char *s) { strcpy(d, s); }",
    "add": "static void add@(char *d, const char *s) { strcat(d, s); }",
    "fill": "static void fill@(void *d, size_t n) { memset(d, 1, n); }",
    "old": "static void old@(n, d) size_t n; char *d; { memset(d, 1, n); }",
    "size": "static size_t size@(const char *s) { return strlen(s); }",
    "same": "static char *same@(char *s) { return s; }",
    "place": "static char *place@(struct item *p, int is_full) { if (is_full) return p->full; return p->name; }",
    "row": "static char *row@(struct item *p, int k) { return p->rows[k]; }",
    "rows": "static char (*rows@(struct item *p))[4] { return p->rows; }",
    "clear": "static void clear@(char (*rows)[4], size_t n) { memset(rows[0], 0, n); }",
    "behind": "static void behind@(char *d, const char *s) { d++; set@(d, s); }",
    "deep": "static int deep@(char *d, const char *s, int n) { if (n > 0) return deep@(d, s, n - 1); strcpy(d, s); return n; }",
    "chosen": "static char *chosen@(char *s, char *other, int k) { char *at = s; if (k) s = other; return k ? s + 1 : at + 1; }",
    "pair": "static struct inner pair@(char *one, char *two, const char *s) { struct inner in = {\"in\"}; strcpy(two, s); memset(one, 1, 4); return in; }",
    "of": "static struct item *of@(char *full) { return (struct item *)(full - __builtin_offsetof(struct item, full)); }",
    "wipe": "static void wipe@(char *full) { struct item *p = of@(full); memset(p, 0, sizeof *p); }",
    "more": "static void more@(const char *s, ...) { __builtin_va_list list; __builtin_va_start(list, s); strcpy(__builtin_va_arg(list, char *), s); __builtin_va_end(list); }",
    "held": "static char *held@; static char *kept@(void) { return held@; }",
    "table": "static void (*table@[2])(char *, const char *) = {set@, add@};",
}
OBJECTS = "struct item r = ab, *p = &r; char big[64] = {0}; const char *text = &\"aaaaaaaaaaaa\"[12 - b];"
CALLS = {
    "set@(p->name, text);": lambda b: b > 3, "add@(p->name, text);": lambda b: b > 1, "fill@(p->name, b);": lambda b: b > 4, "old@(b, p->name);": lambda b: b > 4,
    "fill@(&p->name[1], b);": lambda b: b > 3, "strcpy(place@(p, b & 1), text);": lambda b: b > (7 if b & 1 else 3), "set@(place@(p, b & 1), text);": lambda b: b > (7 if b & 1 else 3),
    "strcpy(same@(p->name) + 1, text);": lambda b: b > 2, "set@(same@(same@(p->name)), text);": lambda b: b > 3, "set@(b & 1 ? p->name : big, text);": lambda b: b in (5, 7),
    "set@(chosen@(p->name, p->full, b & 1), text);": lambda b: b > (6 if b & 1 else 2), "char *at = place@(p, 1); at += 2; set@(at, text);": lambda b: b > 5,
    "strcpy(row@(p, 1), text);": lambda b: b > 3, "memset(row@(p, 1), 0, 4 * b);": lambda b: b > 2, "strcpy(rows@(p)[b & 1], text);": lambda b: b > 3,
    "fill@(p->rows[1], 4 * b);": lambda b: b > 2, "clear@(p->rows, 4 * b);": lambda b: b > 3, "clear@(rows@(p) + 1, 4 * b);": lambda b: b > 2, "clear@(&p->rows[1], 4 * b);": lambda b: b > 2,
    "behind@(p->name, text);": lambda b: b > 2, "(void)deep@(p->name, text, 2);": lambda b: b > 3, "for (int i = 0; i < 2; i++) set@(p->rows[i], text);": lambda b: b > 3,
    "(void)pair@(p->name, place@(p, 1), text).code[0];": lambda b: b > 7, "(void)pair@(place@(p, 0), same@(p->full), text);": lambda b: b > 7,
    "(void)deep@(p->name, text, deep@(p->full, text, 0));": lambda b: b > 3, "set@(p->full, text), set@(big, p->full);": lambda b: b > 7,
    "set@(p->name, (char[8]){\"no\"});": lambda b: False, "set@(p->name, (char[8]){\"later\"});": lambda b: True, "(void)size@((struct inner){\"in\"}.code);": lambda b: False,
    "strcpy(same@((struct item){0}.name), text);": lambda b: b > 3, "memset(p->name, 1, 4); p->full[b - 1] = 0; (void)size@(p->name);": lambda b: True, "(void)size@(p->name);": lambda b: False,
    "set@(big, text); fill@(big, 64); fill@(p, sizeof *p); fill@(&p->id, 4);": lambda b: False, "wipe@(p->full); fill@(of@(p->full), sizeof *p);": lambda b: False,
    "set@(p->name, \"abc\"); table@[0](p->name, text);": lambda b: False, "(void)place@(p, 0); table@[1](p->full, text); (void)same@(p->name);": lambda b: False,
    "more@(text, p->name);": lambda b: False, "held@ = p->name; set@(kept@(), text);": lambda b: False,
    "__CPROVER_assume(size@(p->name) < 4); set@(p->name, text);": lambda b: b > 3,
}
SIZES = range(1, 9)
FAILED_RE = re.compile(rf"^\[[a-z]+_(\d+)\.assertion\.\d+\] .*{OUTSIDE_THE_NAMED_ARRAY}: FAILURE$", re.MULTILINE)
UNCHANGED = (
    "set@(big, text); fill@(p, sizeof *p); set@(kept@(), text);", "(void)same@(p->name);", "(void)place@(p, 1);", "more@(text, p->name);", "table@[0](p->name, text);",
    "strcpy(p->name, text); (void)size@(text);",
)


def _program(cases: list[tuple[str, int]]) -> str:
    functions = []
    for at, (code, size) in enumerate(cases):
        used, body = [], f"static void case@(void) {{ int b = {size}; {OBJECTS} {code} }}"
        for name, helper in reversed(HELPERS.items()):
            if re.search(rf"\b(?:{name}|{name.replace('held', 'kept')})@", "".join([body, *used])):
                used.insert(0, helper)
        functions += [part.replace("@", f"_{at}") for part in (*used, body)]
    calls = " ".join(f"case_{at}();" for at in range(len(cases)))
    return "\n".join([DECLARATIONS, *functions, f"int main(void) {{ {calls} return 0; }}\n"])


@pytest.mark.usefixtures("needs_cbmc")
def test_a_function_knows_the_array_that_its_caller_or_its_callee_names(tmp_path):
    cases = [(code, size) for code in CALLS for size in SIZES]
    checked = checked_text(tmp_path, _program(cases), ())
    (tmp_path / "model.i").write_text(whole_program(checked), encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "model.i", "--unwind", "14", "--unwinding-assertions", "--object-bits", "14"])
    failed = {int(at) for at in FAILED_RE.findall(done.stdout)}
    assert "VERIFICATION FAILED" in done.stdout and ".unwind." not in "".join(line for line in done.stdout.splitlines() if "FAILURE" in line)
    assert [case for at, case in enumerate(cases) if (at in failed) != CALLS[case[0]](case[1])] == []


@pytest.mark.parametrize("code", UNCHANGED)
def test_a_program_without_an_array_that_reaches_a_library_call_through_a_function_keeps_its_text(tmp_path, code):
    read = checked_text(tmp_path, _program([(code, 1)]), ())
    assert not followed_slots(read.tells.array_flows) and "__VERIFIER_array_" not in read.text


HEADER = "#ifndef W_H\n#define W_H\n#include <stddef.h>\nstruct w_line { char mark[2]; char name[4]; char full[12]; };\n"
HEADER += "unsigned w_tally(const unsigned char *table, size_t count);\nvoid w_set(char *to, const char *from);\nchar *w_place(struct w_line *line, int is_full);\n"
HEADER += "static inline void w_clear(char *to, size_t size) { for (size_t i = 0; i < size; i++) to[i] = 0; }\nstatic inline void w_put(void *to, const void *from, size_t size) { __builtin_memcpy(to, from, size); }\n#endif\n"
OTHER_FILE = "#include \"w.h\"\n#include <string.h>\nvoid w_set(char *to, const char *from)\n{\n    strcpy(to, from);\n}\nchar *w_place(struct w_line *line, int is_full)\n{\n    return is_full ? line->full : line->name;\n}\n"
IN_ANOTHER_FILE = {
    "parameter": "w_set(line.name, text);", "result": "strcpy(w_place(&line, 0), text);", "both": "w_set(w_place(&line, 0) + 1, text + 1);",
    "literal": "w_set(w_place(&line, 0), count == 4 ? \"four\" : \"abc\");",
}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("length, outcome", [("3", Outcome.PASS), ("4", Outcome.FAIL)])
@pytest.mark.parametrize("name", IN_ANOTHER_FILE)
def test_an_array_is_handed_over_to_and_from_a_function_of_another_file(tmp_path, name, length, outcome):
    body = "struct w_line line = {\"\", \"\", \"Ada\"}; char text[6] = {0}; for (size_t i = 0; i < count && i < @; i++) { text[i] = 'a'; }"
    code = f"#include <string.h>\nstatic unsigned w_named(size_t count)\n{{\n    {body}\n    {IN_ANOTHER_FILE[name]}\n    return line.mark[0];\n}}\n"
    code = code.replace("@", length).replace("count == 4", f"count == {length} && {length} == 4")
    source = tally_source(code, "w_named(count) * 0")
    result = run_cbmc(layout_project(tmp_path, source=source, header=HEADER, more_sources=(("src/other.c", OTHER_FILE),)))
    assert result.outcome is outcome, result.summary
    assert {failure.description for failure in result.failures} == ({OUTSIDE_THE_NAMED_ARRAY} if outcome is Outcome.FAIL else set())


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("count, outcome", [("count", Outcome.PASS), ("count + 1", Outcome.FAIL)])
def test_the_harness_hands_an_array_over_to_the_target(tmp_path, count, outcome):
    source = "#include \"w.h\"\n#include <string.h>\nunsigned w_tally(const unsigned char *table, size_t count)\n{\n    unsigned char own[8] = {0};\n    memcpy(own, table, count);\n    return own[0];\n}\n"
    harness = HARNESS.replace("    unsigned char table[4];\n", "    struct { unsigned char table[4], more[4]; } held = {{0}, {0}};\n    unsigned char *table = held.table;\n")
    harness = harness.replace("w_tally(table, count)", f"w_tally(held.table, {count})")
    result = run_cbmc(layout_project(tmp_path, source=source, harness=harness))
    assert result.outcome is outcome, result.summary
    assert all(failure.location.short().startswith(SOURCE_FILE) for failure in result.failures)


RETURN_ONLY_TEXT = (TALLY / "harness" / "return_only.c").read_text(encoding="utf-8")
CONTRACT = {"file": "src/tally.c", "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"], "decreases": "n - i"}
LOOP = "    for (int i = 0; i < n; i++) {\n        @\n        if (a[i] < x) { c++; }\n    }\n    return c;\n}\n"
MARK = "#include \"tally.h\"\n#include <string.h>\nstruct mark { unsigned char key[4]; int seen; unsigned char rows[3][4]; };\n"
TARGET = "int tally_below(const int *a, int n, int x)\n{\n"
IN_A_LOOP = {
    "parameter": ("static void keep(void *to, const void *from, size_t size) { memcpy(to, from, size); }\n" + TARGET + "    struct mark mark = {{0}, 0}; int c = 0;\n" + LOOP, "keep(mark.key, &a[i], @SIZE@);", ["mark"]),
    "result": ("static unsigned char *place(struct mark *mark, int k) { return k ? mark->key : mark->rows[1]; }\n" + TARGET + "    struct mark mark = {{0}, 0}; int c = 0;\n" + LOOP, "memcpy(place(&mark, a[i]), &a[i], @SIZE@);", ["mark"]),
    "loop of the callee": ("static int count(unsigned char *key, const int *a, int n, int x)\n{\n    int c = 0;\n" + LOOP + TARGET + "    struct mark mark = {{0}, 0};\n    return count(mark.key, a, n, x);\n}\n", "memcpy(key, &a[i], @SIZE@);", ["__CPROVER_object_upto(key, 4)"]),
    "no array": ("static void keep(void *to, const void *from, size_t size) { memcpy(to, from, size); }\n" + TARGET + "    struct mark mark = {{0}, 0}; int c = 0;\n    void (*save)(void *, const void *, size_t) = keep;\n    keep(mark.key, a, n ? @SIZE_BEFORE@ : 0);\n" + LOOP, "save(&mark, &a[i], 4); keep(&mark.seen, &a[i], 4);", ["mark"]),
}


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("size, outcome", [("4", Outcome.PASS), ("i & 7", Outcome.INCONCLUSIVE)])
@pytest.mark.parametrize("name", IN_A_LOOP)
def test_a_contract_loop_hands_arrays_over_without_a_new_assigns_target(tmp_path, name, size, outcome):
    text, call, assigned = IN_A_LOOP[name]
    text = MARK + text.replace("@SIZE_BEFORE@", size.replace("i & 7", "(size_t)(n & 7)")).replace("        @\n", f"        {call.replace('@SIZE@', size)}\n")
    source = tmp_path / "tally.c"
    source.write_text(text, encoding="utf-8")
    line = text[: text.index("    for (")].count("\n") + 1
    contract = CONTRACT | {"line": line, "assigns": ["i", "c", *assigned]}
    ctx = tally_context(tmp_path, data=tally_spec_data(("tally_below",)), source=source, contracts=json.dumps({"loops": [contract]}), extra={INDUCTIVE_HARNESS: RETURN_ONLY_TEXT})
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    result = run_inductive(ctx)
    assert result.outcome is outcome, result.summary
    if outcome is not Outcome.PASS:
        assert Reason.PROPERTY_UNPROVED in codes(result) and OUTSIDE_THE_NAMED_ARRAY in result.summary
