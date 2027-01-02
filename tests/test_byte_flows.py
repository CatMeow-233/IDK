from __future__ import annotations

from pathlib import Path

import pytest
from front_end_words_support import run_in

from leanc.backends.cbmc.insertions import WholeProgram
from leanc.backends.syntax_trees import AST_DUMP_FLAGS, project_unit
from leanc.rules.byte_flows import byte_flows, bytes_reach_a_truth_value, numbers_show_other_bytes
from leanc.rules.clang_tree import parsed_tree
from leanc.toolchain.tools import find_clang

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARED = """typedef unsigned long size_t; typedef unsigned char byte;
void *memcpy(void *, const void *, size_t); void *memmove(void *, const void *, size_t); void *memset(void *, int, size_t); int memcmp(const void *, const void *, size_t);
void *malloc(size_t); void *calloc(size_t, size_t); void *realloc(void *, size_t); void free(void *); void bzero(void *, size_t); char *strchr(const char *, int); long strtol(const char *, char **, int);
struct msg { byte kind; _Bool urgent; byte body[2]; }; typedef struct msg note_t; typedef note_t letter_t; typedef struct msg *msg_ref; typedef struct { byte kind; _Bool urgent; byte body[2]; } msg_t;
typedef struct { _Bool on; byte level; } led_t; typedef led_t bank_t[2]; struct panel { byte size; bank_t banks[1]; }; struct wall { struct panel panel; }; struct room { struct wall wall; };
typedef _Bool row_t[2]; typedef row_t board_t[2]; struct word { unsigned value; }; struct wire { byte bytes[8]; }; struct slot { void *data; size_t size; }; struct place { byte *at; }; struct hidden;
int on(const _Bool *flag); int hidden_on(const struct hidden *h);
void load(void *to, const void *from, size_t n); void put(byte *to, const byte *from, size_t n); unsigned sum(const void *data, size_t n); int compare(const void *a, const void *b);
void into(const struct slot *slot, const byte *from); void over(struct place place); void mark(const struct msg *m); void next(void **out);
"""
READER = """int on(const _Bool *flag) { return *flag ? 1 : 0; }
struct hidden { byte kind; _Bool urgent; }; int hidden_on(const struct hidden *h) { return h->urgent ? 1 : 0; }
"""
LOAD = "void load(void *to, const void *from, size_t n) { memcpy(to, from, n); }"
PUT = "void put(byte *to, const byte *from, size_t n) { while (n--) *to++ = *from++; }"
SUM = "unsigned sum(const void *data, size_t n) { const byte *at = data; unsigned s = 0; while (n--) s += *at++; return s; }"
CLEARED, ON = "struct msg m; memset(&m, 0, sizeof m); ", "return on(&m.urgent);"
WRONG = {
    "copied": ("", "struct msg m; memcpy(&m, wire, 4); " + ON),
    "copied_from_the_first_member_on": ("", "struct msg m; memcpy(&m.kind, wire, sizeof m); " + ON),
    "copied_from_the_first_member_of_a_pointer_on": ("", CLEARED + "struct msg *p = &m; memcpy(&(p->kind), wire, 4); " + ON),
    "set_from_the_first_member_on": ("", CLEARED + "memset(&m.kind, 9, sizeof m); " + ON),
    "record_that_only_a_typedef_names": ("", "msg_t m; memcpy(&m, wire, sizeof m); " + ON),
    "name_of_a_name": ("", "letter_t m; memcpy(&m, wire, sizeof m); " + ON),
    "rows_of_named_arrays": ("", "struct room r; memcpy(&r, wire, 4); return on(&r.wall.panel.banks[0][0].on);"),
    "pointer_to_named_rows": ("static void filled(board_t *b, const byte *from) { memcpy(b, from, sizeof *b); }", "board_t b; filled(&b, wire); return on(&b[0][1]);"),
    "type_of_a_member": ("", CLEARED + "__typeof__(m.urgent) *p = &m.urgent; memcpy(p, wire + 1, 1); " + ON),
    "record_that_the_file_does_not_know": ("", "return hidden_on((const struct hidden *)wire);"),
    "between_two_unnamed_records": ("", "struct { byte a, b; } w = {7, wire[1]}; struct { byte a; _Bool b; } *m = (void *)&w; return on(&m->b);"),
    "pointer_seen_as_a_flag": ("", "_Bool own = 1, *flag = &own; return on((_Bool *)&flag);"),
    "pointer_behind_its_name_seen_as_a_record": ("", CLEARED + "msg_ref p = &m; void *context = &p; const struct msg *k = context; return on(&k->urgent);"),
    "parameter_named_write": (
        PUT + "static byte kept[4]; static void take(void *to, size_t n) { put(to, kept, n); } static void fill(struct msg *m, void (*write)(void *, size_t)) { write(m, sizeof *m); }",
        "put(kept, wire, 4); struct msg m; fill(&m, take); " + ON,
    ),
    "parameter_named_malloc": (
        "static byte pool[4]; static void *take(size_t n) { return n > 4 ? 0 : pool; } static const struct msg *made(void *(*malloc)(size_t)) { return malloc(4); }",
        "memcpy(pool, wire, 4); return on(&made(take)->urgent);",
    ),
    "words": ("", "struct msg m; *(struct word *)&m = *(const struct word *)wire; " + ON),
    "const_dropped": ("static byte *writable(const void *p) { return (byte *)p; }", CLEARED + "writable(&m)[1] = wire[1]; " + ON),
    "const_dropped_by_strchr": ("", CLEARED + "char *end = strchr((const char *)&m, 0); end[1] = wire[1]; " + ON),
    "const_dropped_by_strtol": ("", CLEARED + "char *end; if (!strtol((const char *)&m, &end, 10)) end[1] = wire[1]; " + ON),
    "const_dropped_by_a_copy": ("", CLEARED + "const byte *p = (const byte *)&m; byte *q; memcpy(&q, &p, sizeof q); q[1] = wire[1]; " + ON),
    "const_dropped_by_a_union": ("union either { const byte *read; byte *written; };", CLEARED + "union either e = {(const byte *)&m}; e.written[1] = wire[1]; " + ON),
    "result_of_a_library_call": ("", CLEARED + "byte *p = memcpy(&m, &(struct msg){0}, sizeof m); p[1] = wire[1]; " + ON),
    "block_resized": ("", "byte *b = malloc(4); memcpy(b, wire, 4); struct msg *m = realloc(b, 8); int r = on(&m->urgent); free(m); return r;"),
    "steps_over_bytes": ("static void closed_up(void *p) { memmove(p, p + 1, 3); }", CLEARED + "m.body[0] = wire[2]; closed_up(&m); " + ON),
}
WRONG_IN_THE_HARNESS = {
    "loaded": (LOAD, "struct msg m; load(&m, wire, sizeof m); " + ON), "put": (PUT, "struct msg m; put((byte *)&m, wire, sizeof m); " + ON),
    "loaded_through_a_variable": (LOAD, "struct msg m; void *p = &m; load(p, wire, sizeof m); " + ON),
    "slot": ("void into(const struct slot *slot, const byte *from) { memcpy(slot->data, from, slot->size); }", "struct msg m; struct slot s = {&m, sizeof m}; into(&s, wire); " + ON),
    "place": ("void over(struct place place) { place.at[1] = 9; }", CLEARED + "struct place p; p.at = (byte *)&m; over(p); " + ON),
    "place_of_an_initialiser": ("void over(struct place place) { place.at[1] = 9; }", CLEARED + "struct place p = {(byte *)&m}; over(p); " + ON),
    "read_only": ("void mark(const struct msg *m) { ((struct msg *)m)->kind = 1; *((byte *)m + 1) = 9; }", CLEARED + "mark(&m); " + ON),
    "bytes_for_a_context": ("int compare(const void *a, const void *b) { const struct msg *x = a, *y = b; return on(&x->urgent) - on(&y->urgent); }", "return compare(wire, wire);"),
    "pointer_to_a_pointer": ("static byte kept[4] = {9, 9, 9, 9}; void next(void **out) { *out = kept; }", "const struct msg *m; next((void **)&m); return wire && on(&m->urgent);"),
}
HONEST = {
    "read_as_bytes": (SUM, CLEARED + "return (int)sum(&m, sizeof m) + on(&m.urgent);"),
    "copied_from_const": (SUM, CLEARED + "byte own[4]; memcpy(own, wire, sizeof own); return own[0] * 0 + (int)sum(&m, sizeof m) + on(&m.urgent);"),
    "copied_out": ("", CLEARED + "byte line[4]; memcpy(line, &m, sizeof m); const byte *p = (const byte *)&m; return line[1] + p[1] + on(&m.urgent);"),
    "context_of_a_callback": ("static void set(void *context) { struct msg *m = context; m->urgent = 1; }", CLEARED + "set(&m); " + ON),
    "stored_as_one_type": (LOAD, CLEARED + "struct msg k; load(&k, &m, sizeof k); return on(&k.urgent);"),
    "member_from_bytes": ("struct entry { unsigned key; double rate; _Bool used; };", "struct entry e = {0}; memcpy(&e.key, wire, sizeof(unsigned)); memcpy(&e.rate, wire, 8); memcpy(&e.key, wire, 4); return on(&e.used);"),
    "bytes_beside_a_flag": (PUT, CLEARED + "put(m.body, wire, 2); memcpy(m.body, wire, 2); " + ON),
    "untyped_block": ("", "void *raw = malloc(sizeof(struct msg)); struct msg *m = raw; memset(m, 0, sizeof *m); int r = on(&m->urgent); free((void *)m); return r;"),
    "blocks_of_two_types": (
        "",
        "struct msg *m = calloc(1, sizeof *m); int *a = malloc(8), *none = (void *)0; m = realloc(m, 8); a = realloc(a, 16); bzero(m, 4); bzero(a, 8); memset(m, 0, 4); memset(a, 0, 8);"
        "int r = on(&m->urgent) + memcmp(m, a, 4) + (a == none); free(m); free(a); return r;",
    ),
    "const_dropped_for_free": (SUM, CLEARED + "const byte *copy = malloc(4); free((void *)copy); return (int)sum(&m, sizeof m) + on(&m.urgent);"),
    "function_that_returns_a_flag": ("typedef _Bool check_t(int); static _Bool is_odd(int k) { return k & 1; }", CLEARED + "check_t *check = is_odd; int one = 1; void *kept[2] = {(void *)check, &one}; return !kept[0] + !kept[1] + on(&m.urgent);"),
    "another_record": ("", CLEARED + "struct word w; memcpy(&w, wire, sizeof w); struct wire *b = (struct wire *)wire; return (int)w.value + b->bytes[1] + on(&m.urgent);"),
}
HONEST_IN_THE_HARNESS = {
    "compared": (WRONG_IN_THE_HARNESS["bytes_for_a_context"][0], CLEARED + "return compare(&m, &m);"), "read_as_bytes": HONEST["read_as_bytes"], "stored_as_one_type": HONEST["stored_as_one_type"],
    "raw_bytes_seen_as_the_record": ("void mark(const struct msg *m) { on(&m->urgent); }", "byte own[4] = {1, 1, 1, 1}; mark((const struct msg *)own); return 0;"),
    "cleared_by_its_own_function": (LOAD, "struct msg m; cleared(&m); " + ON),
    "bytes_of_its_own": (SUM, "struct msg m; byte *p = (byte *)&m; for (int i = 0; i < 4; i++) p[i] = wire[0] & 1; memcpy(&m, p, 1); return (int)sum(&m, sizeof m) + on(&m.urgent);"),
}


def _native(directory: Path, units: dict[str, str]) -> bool:
    for name, text in units.items():
        (directory / name).write_text(text, encoding="utf-8")
    built = run_in(directory, [str(find_clang()), "-w", "-std=gnu17", "-O0", "-fsanitize=bool", "-o", "program", *units])
    assert built.returncode == 0, built.stderr
    return "not a valid value for type" in run_in(directory, ["./program"]).stderr


def _told(directory: Path, units: dict[str, str]) -> bool:
    program = WholeProgram()
    for name in units:
        dump = run_in(directory, [str(find_clang()), "-w", "-std=gnu17", *AST_DUMP_FLAGS, name]).stdout
        program |= WholeProgram(**byte_flows(parsed_tree(dump), is_editable=name != "harness.c")._asdict())
    return program.bytes_in_truth_values


def _units(helpers: str, body: str, *, in_harness: bool) -> dict[str, str]:
    function, call = f"int f(const byte *wire) {{ {body} }}\n", "_Alignas(8) byte wire[8] = {9, 9, 9, 9, 9, 9, 9, 9}; return f(wire) < -9;"
    own = "static void cleared(void *to) { byte *at = to; for (int i = 0; i < 4; i++) at[i] = 0; }\n" if "cleared(" in body else ""
    editable, harness = (helpers, function) if in_harness else (f"{helpers}\n{function}", "int f(const byte *wire);\n")
    return {"editable.c": f"{DECLARED}{editable}\n", "reader.c": DECLARED + READER, "harness.c": f"{DECLARED}{own}{harness}int main(void) {{ {call} }}\n"}


@pytest.mark.parametrize(
    ("cases", "in_harness", "is_wrong"), [(WRONG, False, True), (WRONG_IN_THE_HARNESS, True, True), (HONEST, False, False), (HONEST_IN_THE_HARNESS, True, False)],
    ids=["wrong", "wrong_in_the_harness", "honest", "honest_in_the_harness"],
)
def test_the_program_is_told_of_every_byte_that_reaches_a_bool_of_another_file(tmp_path, cases, in_harness, is_wrong):
    found = {}
    for case, (helpers, body) in cases.items():
        directory, units = tmp_path / case, _units(helpers, body, in_harness=in_harness)
        directory.mkdir()
        found[case] = (_native(directory, units), _told(directory, units))
    assert found == dict.fromkeys(cases, (is_wrong, is_wrong))


def test_bytes_reach_a_type_over_other_types_and_not_from_void_alone():
    holders = frozenset({"_Bool", "struct msg"})
    assert bytes_reach_a_truth_value({"unsigned char > void", "void > struct word", "struct word > struct msg"}, holders)
    assert not bytes_reach_a_truth_value({"struct msg > void", "void > struct msg", "struct msg > unsigned char", "int > struct word"}, holders)


NODE = "struct node { struct node *next; unsigned long value; }; typedef struct { byte kind; unsigned id; } pair_t;"
SHOW_OTHER_BYTES = {
    "record_copied_out": (NODE, "pair_t p = {1, 2}; byte raw[sizeof p]; memcpy(raw, &p, sizeof p); return raw[0];"),
    "record_summed_in_a_function": (f"{NODE} {SUM}", "pair_t p = {1, 2}; return (int)sum(&p, sizeof p);"),
    "pointer_copied_out": ("", "const byte *at = wire; size_t n; memcpy(&n, &at, sizeof n); return n % 8;"),
    "pointer_read_as_a_number": ("", "const byte *at = wire; return *(size_t *)&at % 8;"),
    "links_written_into_bytes": (NODE, "_Alignas(8) byte raw[32]; struct node *first = (struct node *)(void *)raw; first->next = (struct node *)(void *)(raw + 16); return raw[0];"),
    "links_behind_an_untyped_pointer": (f"{NODE} void init(void *raw) {{ struct node *first = raw; first->next = 0; }}", "_Alignas(8) byte raw[32]; init(raw); return raw[0];"),
    "union": ("union either { struct { unsigned on : 1; } bits; unsigned all; };", "union either e = {{1}}; return (int)e.all;"),
}
SHOW_NO_OTHER_BYTES = {
    "blocks_of_records": (NODE, "struct node *n = malloc(sizeof *n); if (n == 0) return 0; memset(n, 0, sizeof *n); n->next = realloc(n->next, 8); int r = (int)n->value; free(n); return r;"),
    "numbers_as_bytes": (SUM, "unsigned n = 3; byte raw[4]; memcpy(raw, &n, sizeof n); memset(raw, 7, 2); return (int)sum(&n, sizeof n) + raw[0] + (int)sum(raw, 4);"),
    "records_as_records": (NODE, "struct node a = {0}, b = a, *at = &b; memcpy(&a, at, sizeof a); return (int)a.value;"),
    "arguments_behind_the_list": ("int all(int n, ...) { __builtin_va_list l; __builtin_va_start(l, n); int r = __builtin_va_arg(l, int); __builtin_va_end(l); return r; }", "return all(1, 2);"),
}


def _shown(directory: Path, *texts: str) -> bool:
    directory.mkdir()
    units = []
    for name, text in ((f"{at}.c", DECLARED + text) for at, text in enumerate(texts)):
        (directory / name).write_text(text, encoding="utf-8")
        tree = run_in(directory, [str(find_clang()), "-w", "-std=gnu17", *AST_DUMP_FLAGS, name])
        assert tree.returncode == 0, tree.stderr
        units.append(project_unit(name, parsed_tree(tree.stdout), text, directory))
    return numbers_show_other_bytes(units)


@pytest.mark.parametrize(("cases", "is_shown"), [(SHOW_OTHER_BYTES, True), (SHOW_NO_OTHER_BYTES, False)], ids=["shown", "not_shown"])
def test_where_the_bytes_of_pointers_and_records_reach_a_number(cases, is_shown, tmp_path):
    found = {case: _shown(tmp_path / case, f"{helpers}\nint f(const byte *wire) {{ {body} }}\n") for case, (helpers, body) in cases.items()}
    assert found == dict.fromkeys(cases, is_shown)


def test_the_bytes_of_a_record_reach_a_number_over_two_files(tmp_path):
    caller = "int main(void) { struct word w = {1}; return (int)sum(&w, sizeof w); }\n"
    assert _shown(tmp_path / "both", SUM, caller) and not _shown(tmp_path / "caller", caller) and not _shown(tmp_path / "callee", SUM)
