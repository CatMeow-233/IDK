from __future__ import annotations

import json

import pytest
from check_agreement_support import checked_text
from handed_arrays_support import program_of, wrongly_judged
from inductive_build_support import BOUNDED_HARNESS, INDUCTIVE_HARNESS, TALLY, TALLY_HEADER, TALLY_SOURCE, tally_context, tally_spec_data
from inductive_gate_support import codes
from library_model_support import symbol_table
from record_layout_support import HARNESS, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.program_inputs import prepare_inputs
from leanc.backends.inductive import build as build_module, run_inductive
from leanc.backends.inductive.preprocess import converted_text
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.array_flows import CHECKED_CALL, COPIED, flow, followed_slots, slot
from leanc.rules.inserted_checks import OPEN_ORDER, OUTSIDE_THE_NAMED_ARRAY, OUTSIDE_THE_POINTED_ARRAY
from leanc.rules.library_models import HIDDEN_PLACE
from leanc.rules.named_arrays import ARRAY_GIVEN, ARRAY_TAKEN, ELEMENT_FITS
from leanc.rules.loop_names import LoopNames
from leanc.rules.pointer_stores import LostStore

pytestmark = pytest.mark.usefixtures("needs_clang")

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
    "set@(p->name, \"abc\"); table@[0](p->name, text);": lambda b: b > 3, "(void)place@(p, 0); table@[1](p->full, text); (void)same@(p->name);": lambda b: True,
    "more@(text, p->name);": lambda b: b > 3, "held@ = p->name; set@(kept@(), text);": lambda b: b > 3,
    "__CPROVER_assume(size@(p->name) < 4); set@(p->name, text);": lambda b: b > 3,
}
UNCHANGED = (
    "set@(big, text); fill@(p, sizeof *p); set@(kept@(), text);", "(void)same@(p->name);", "(void)place@(p, 1);", "more@(text, big);", "table@[0](big, text);",
    "strcpy(p->name, text); (void)size@(text);",
)


@pytest.mark.usefixtures("needs_cbmc")
def test_a_function_knows_the_array_that_its_caller_or_its_callee_names(tmp_path):
    assert wrongly_judged(tmp_path, CALLS, OUTSIDE_THE_NAMED_ARRAY) == []


@pytest.mark.parametrize("code", UNCHANGED)
def test_a_program_without_an_array_that_reaches_a_library_call_through_a_function_keeps_its_text(tmp_path, code):
    read = checked_text(tmp_path, program_of([(code, 1)]), ())
    assert not followed_slots(read.tells.array_flows) and "__VERIFIER_array_" not in read.text


def test_a_call_that_names_no_array_keeps_its_text_beside_one_that_does(tmp_path):
    checked = checked_text(tmp_path, program_of([("set@(p->name, text); set@(big, text);", 1)]), ()).text
    assert checked.count(f"{ARRAY_GIVEN}(0x") == 1 and " set_0(big, text);" in checked


def test_a_function_of_the_library_is_not_followed(tmp_path):
    flows = checked_text(tmp_path, program_of([("char *at = b ? p->name : malloc(8); set@(at, text); free(at);", 1)]), ()).tells.array_flows
    assert not any("free" in step for step in flows)
    copied = [flow(slot("set_0", at), place) for at in range(2) for place in (CHECKED_CALL, COPIED)]
    assert sorted(step for step in flows if "set_0" in step) == sorted(["an array -> set_0:0", *copied])


@pytest.mark.usefixtures("needs_cbmc")
def test_the_memory_models_see_no_other_object_and_no_other_size(tmp_path):
    code = "struct shape s = {0}; fill@(s.cells[0], b * sizeof(int)); clear@(rows@(p), 12); zero@(s.cells[1], b); mark@(p->rows, 2); s.at[1].x = total@(s.at, b); *place@(p, 1) = 0;"
    text = program_of([(code, 3)])
    checked = checked_text(tmp_path, text, ()).text
    assert ARRAY_GIVEN in checked and ELEMENT_FITS in checked
    (tmp_path / "raw.i").write_text(text)
    (tmp_path / "checked.i").write_text(checked)
    assert object_sizes([symbol_table(tmp_path, "raw.i")]) == object_sizes([symbol_table(tmp_path, "checked.i")])


HEADER = "#ifndef W_H\n#define W_H\n#include <stddef.h>\n#include <string.h>\nstruct w_line { char mark[2]; char name[4]; char full[12]; };\n"
HEADER += "unsigned w_tally(const unsigned char *table, size_t count);\nvoid w_set(char *to, const char *from);\nchar *w_place(struct w_line *line, int is_full);\n"
HEADER += "static inline void w_clear(char *to, size_t size) { for (size_t i = 0; i < size; i++) to[i] = 0; }\nstatic inline void w_put(void *to, const void *from, size_t size) { memcpy(to, from, size); }\n"
HEADER += "inline void w_label(struct w_line *line, const char *text) { w_put(line->name, text, strlen(text) + 1); line->mark[0] = *text; }\n#endif\n"
OTHER_FILE = "#include \"w.h\"\n#include <string.h>\nstatic int w_first(int k) { return k + 1; }\nstatic void w_second(void) { return (void)w_first(1); }\nvoid w_set(char *to, const char *from)\n{\n    w_second();\n    strcpy(to + w_first(-1), from);\n}\nchar *w_place(struct w_line *line, int is_full)\n{\n    return is_full ? line->full : line->name;\n}\n"
IN_ANOTHER_FILE = {
    "parameter": "w_set(line.name, text);", "result": "strcpy(w_place(&line, 0), text);", "both": "w_set(w_place(&line, 0) + 1, text + 1);",
    "function of the header": "w_put(line.name, text, strlen(text) + 1);", "loop of the header": "w_clear(line.name, strlen(text) + 1);", "shared by both files": "w_label(&line, text);",
    "two functions of one name": "strcpy(w_first(&line), text); strcpy(w_second(&line), text);", "literal": "w_set(w_place(&line, 0), count == 4 ? \"four\" : \"abc\");",
}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("length, outcome", [("3", Outcome.PASS), ("4", Outcome.FAIL)])
@pytest.mark.parametrize("name", IN_ANOTHER_FILE)
def test_an_array_is_handed_over_to_and_from_a_function_of_another_file(tmp_path, name, length, outcome):
    body = "struct w_line line = {\"\", \"\", \"Ada\"}; char text[6] = {0}; for (size_t i = 0; i < count && i < @; i++) { text[i] = 'a'; }"
    same = "static char *w_first(struct w_line *line) { return line->name; }\nstatic char *w_second(struct w_line *line) { return w_first(line); }\n"
    code = f"#include <string.h>\n{same if 'w_first' in IN_ANOTHER_FILE[name] else ''}static unsigned w_named(size_t count)\n{{\n    {body}\n    {IN_ANOTHER_FILE[name]}\n    return line.mark[0];\n}}\n"
    code = code.replace("@", length).replace("count == 4", f"count == {length} && {length} == 4")
    source = tally_source(code, "w_named(count) * 0")
    result = run_cbmc(layout_project(tmp_path, source=source, header=HEADER, more_sources=(("src/other.c", OTHER_FILE),)))
    assert result.outcome is outcome, result.summary
    found = OUTSIDE_THE_POINTED_ARRAY if name == "loop of the header" else OUTSIDE_THE_NAMED_ARRAY
    assert {failure.description for failure in result.failures} == ({found} if outcome is Outcome.FAIL else set())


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


PAIR = "#include \"leanc.h\"\n#include \"tally.h\"\n#include <string.h>\nint nondet_int(void);\nstatic struct pair pair;\nint main(void)\n{\n    int n = nondet_int();\n    LEANC_ASSUME(n >= 0 && n <= 4);\n    @\n    LEANC_REACH(\"end\");\n    return 0;\n}\n"
PAIR_HEADER = "struct pair { int one[4], two[4], end; };\nint tally_below(const int *a, int n, int x);\nint *tally_place(struct pair *pair);\n"
COUNTED = "#include \"tally.h\"\nint tally_below(const int *a, int n, int x)\n{\n    int c = 0;\n    for (int i = 0; i < n; i++) {\n        if (a[i] < x) { c++; }\n    }\n    return c;\n}\n"
PLACED = "#include \"tally.h\"\nint *tally_place(struct pair *pair)\n{\n    return pair->one;\n}\n"
ONLY_ONE_HARNESS = {
    "parameter": ("tally_below", COUNTED, "(void)tally_below(pair.one, n + @, 0);", OUTSIDE_THE_POINTED_ARRAY),
    "result": ("tally_place", PLACED, "int *one = tally_place(&pair); memset(one, 0, (size_t)(n + @) * sizeof *one);", OUTSIDE_THE_NAMED_ARRAY),
}


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("more, outcome", [("0", Outcome.PASS), ("1", Outcome.INCONCLUSIVE)])
@pytest.mark.parametrize("bounded", ["another array", "the same array"])
@pytest.mark.parametrize("name", ONLY_ONE_HARNESS)
def test_the_inductive_harness_hands_arrays_over_whatever_the_bounded_one_does(tmp_path, monkeypatch, name, bounded, more, outcome):
    function, text, call, failure = ONLY_ONE_HARNESS[name]
    source = tmp_path / "tally.c"
    source.write_text(text, encoding="utf-8")
    loops = [CONTRACT | {"line": 5, "assigns": ["i", "c"]}] if text == COUNTED else []
    plain = "int own[4] = {0}; (void)tally_below(own, n, 0);" if text == COUNTED else "(void)tally_place(&pair);"
    harnesses = {INDUCTIVE_HARNESS: PAIR.replace("@", call.replace("@", more)), BOUNDED_HARNESS: PAIR.replace("@", call.replace("@", "0") if bounded == "the same array" else plain)}
    data = tally_spec_data((function,))
    ctx = tally_context(tmp_path, data=data, source=source, contracts=json.dumps({"loops": loops}), extra={**harnesses, TALLY_HEADER: PAIR_HEADER})
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    texts_with_every_array = set()

    def recorded(*given, every_array: bool, **options):
        texts_with_every_array.add(every_array)
        return converted_text(*given, every_array=every_array, **options)

    monkeypatch.setattr(build_module, "converted_text", recorded)
    result = run_inductive(ctx)
    assert result.outcome is outcome, result.summary
    assert texts_with_every_array == {bounded == "another array"}
    if outcome is not Outcome.PASS:
        assert Reason.PROPERTY_UNPROVED in codes(result) and failure in result.summary


def test_the_text_with_every_array_holds_the_checks_of_the_usual_text(tmp_path):
    source = tmp_path / "tally.c"
    log = "struct log { int *data; int used; };\nstatic void put(struct log *log, const int *from) { log->data[log->used++] = *from; }\n"
    body = "    int own[2] = {0};\n    struct log log = {own, 0};\n    put(&log, a);\n    return n + x;\n"
    source.write_text(f"#include \"tally.h\"\n{log}int tally_below(const int *a, int n, int x)\n{{\n{body}}}\n", encoding="utf-8")
    ctx = tally_context(tmp_path, data=tally_spec_data(("tally_below",)), source=source)
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    kinds = (PointerChecks.NONE, PointerChecks.EVERY_ACCESS)
    texts = [converted_text(ctx, TALLY_SOURCE, LoopNames(), checks=checks, every_array=every_array) for checks in kinds for every_array in (False, True)]
    assert [text.count(OPEN_ORDER) for text in texts] == [1] * 4
    assert [f"{ARRAY_TAKEN}(0x" in text for text in texts] == [False, True] * 2


def test_a_store_that_loses_bytes_is_exact_in_the_text_with_every_array_too(tmp_path):
    source = tmp_path / "tally.c"
    records = "struct sums { long first; int last; }; struct ends { int one, two; };\n"
    body = "    struct sums sums = {0}; struct ends ends = {n, x};\n    *(struct ends *)((char *)&sums + 4) = ends;\n    return a[0] + sums.last;\n"
    source.write_text(f"#include \"tally.h\"\n{records}int tally_below(const int *a, int n, int x)\n{{\n{body}}}\n", encoding="utf-8")
    ctx = tally_context(tmp_path, data=tally_spec_data(("tally_below",)), source=source)
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    lost = {LostStore(TALLY_SOURCE, 6, "tally_below")}
    kinds = (PointerChecks.NONE, PointerChecks.EVERY_ACCESS)
    texts = [converted_text(ctx, TALLY_SOURCE, LoopNames(), checks=checks, lost=lost, every_array=every_array) for checks in kinds for every_array in (False, True)]
    assert [(HIDDEN_PLACE in text, f"{ARRAY_TAKEN}(0x" in text) for text in texts] == [(True, False), (True, True)] * 2
