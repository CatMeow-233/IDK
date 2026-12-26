from __future__ import annotations

import json
import re

import pytest
from check_agreement_support import checked_text, whole_program
from front_end_words_support import run_in
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, tally_context, tally_spec_data
from inductive_gate_support import codes
from library_model_support import symbol_table
from record_layout_support import layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.argv import CHECK_FLAGS
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.program_inputs import prepare_inputs
from leanc.backends.inductive import run_inductive
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.array_flows import (
    ARRAY, CHECKED_CALL, CHECKED_PLACE, FIRST_MEMBER, MEMORY, flow, followed_slots, from_a_first_member, from_memory, slot,
)
from leanc.rules.inserted_checks import OUTSIDE_THE_NAMED_ARRAY
from leanc.rules.stored_arrays import ARRAY_STORED, POINTER_MOVED
from leanc.toolchain.tools import find_cbmc

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """typedef unsigned long size_t; typedef __builtin_va_list va_list;
char *strcpy(char *, const char *); char *strncpy(char *, const char *, size_t); char *strcat(char *, const char *); char *strncat(char *, const char *, size_t); char *strchr(const char *, int); char *strrchr(const char *, int);
int strcmp(const char *, const char *); size_t strlen(const char *); int puts(const char *); long strtol(const char *, char **, int); int snprintf(char *, size_t, const char *, ...);
void *memcpy(void *, const void *, size_t); void *memset(void *, int, size_t); void *malloc(size_t); void free(void *);
struct inner { char code[4]; };
struct item { int id; char name[4], full[8], rows[3][4]; int cells[2], more[4]; char last[12]; };
struct person { char name[4], city[8]; int age; }; struct town { struct person list[3]; char title[8]; int count; };
struct cursor { char *at, *end; }; struct cell { void *data; struct cell *next; }; struct view { struct person *who; struct town *town; char (*rows)[4]; int *cells; };
static const struct item ab = {7, "ab", "abcdefg", {"ab", "ab", "ab"}, {1, 2}, {3, 4, 5, 6}, "abcdefg"};
static const struct town home = {{{"ab", "x", 1}, {"cd", "y", 2}, {"ef", "z", 3}}, "home", 3};
"""
HELPERS = {
    "add": "static void add@(char *d, const char *s) { strcat(d, s); }",
    "put": "static void put@(struct cursor *c, const char *s) { strcat(c->at, s); }",
    "set": "static void set@(struct cursor *c, char *at) { c->at = at; }",
    "all": "static void all@(struct cursor c, const char *s) { strcat(c.at, s); }",
    "pass": "static char *pass@(struct cursor *c) { return c->at; }",
    "place": "static char *place@(struct item *p) { return p->name; }",
    "through": "static void through@(char **d, const char *s) { strcat(*d, s); }",
    "again": "static void again@(char *d, const char *s) { char **to = &d; strcat(*to, s); }",
    "more": "static void more@(const char *s, ...) { va_list list; __builtin_va_start(list, s); strcat(__builtin_va_arg(list, char *), s); __builtin_va_end(list); }",
    "each": "static void each@(struct item *p, void (*f)(char *, const char *), const char *s) { f(p->name, s); }",
    "line": "static char *line@; static void line_to@(char *d) { line@ = d; }",
    "table": "static void (*const table@[2])(char *, const char *) = {0, add@};",
    "kept": "static struct item kept@; static char *kept_name@ = kept@.name, *kept_rows@[] = {kept@.rows[1], kept@.full}; static struct cursor kept_at@ = {kept@.name};",
    "make": "static struct cursor make@(char *at) { struct cursor c = {at, at}; return c; }",
    "cast": "static char *cast@(struct item *p) { return (char *)(struct inner *)p->name; }",
    "skip": "static void skip@(struct cursor *c, int n) { c->at = c->at + n; }",
    "city": "static void city@(struct person *p, const char *s) { strcat(p->city, s); }",
}
WAYS = {
    "struct cursor c = {p->name}; put@(&c, text);", "struct cursor c; c.at = p->name; all@(c, text);", "struct cursor c; set@(&c, p->name); strcat(c.at, text);",
    "struct cursor c; set@(&c, p->name); strcat(pass@(&c), text);", "struct cursor c = {p->name}, d = c, *e = &d; strcat(e->at, text);",
    "struct cursor c; struct cursor *e = &c; char **at = &e->at; *at = p->name; strcat(c.at, text);", "put@(&(struct cursor){p->name}, text);",
    "put@(&(struct cursor){.end = big, .at = p->name}, text);", "char *lines[2] = {p->name, p->full}; strcat(lines[0], text);",
    "char *lines[3]; for (int i = 0; i < 3; i++) lines[i] = p->rows[i]; strcat(lines[b & 1], text);", "static char *at; at = p->name; strcat(at, text);",
    "line_to@(p->name); strcat(line@, text);", "char *at = p->name; through@(&at, text);", "char *at = p->name, **to = &at; (void)to; strcat(at, text);",
    "again@(p->name, text);", "void (*f)(char *, const char *) = add@; f(p->name, text);", "table@[1](p->name, text);", "each@(p, add@, text);", "(*add@)(p->name, text);",
    "char *(*f)(struct item *) = place@; strcat(f(p), text);", "more@(text, p->name);", "struct cell one = {p->name, 0}, two = {0, &one}; strcat(two.next->data, text);",
    "struct cursor *c = malloc(sizeof *c); c->at = p->name; strcat(c->at, text); free(c);", "add@((char *)(struct inner *)p->name, text);", "char *at; (void)strtol(p->name, &at, 10); strcat(at, text);",
    "struct cursor c; c.at = c.end = p->name; strcat(c.at, text);", "struct cursor c = {b < 9 ? p->name : big}; strcat(c.at, text);", "struct cursor c = {({ char *x = p->name; x; })}; strcat(c.at, text);",
    "strcat(make@(p->name).end, text);", "struct cursor c; c.at = (struct inner){\"ab\"}.code; strcat(c.at, text);", "void (*f)(char *, const char *) = add@; struct cursor c = {p->name}; add@(c.at, text); (void)f;",
    "struct inner *in = (struct inner *)p->name; struct { struct inner *in; } c = {in}; strcat((char *)c.in, text);", "struct { struct inner *in; } c = {(struct inner *)p->name}; strcat((char *)c.in, text);", "char *kept, *at = p->name; memcpy(&kept, &at, sizeof at); strcat(kept, text);",
    "char *lines[2] = {p->name, p->full}, *first = lines[0]; lines[0] = lines[1]; lines[1] = first; strcat(lines[1], text);", "strcat(cast@(p), text);", "union { char *at; struct cell *cell; } u; u.at = p->name; strcat((char *)u.cell, text);",
    "char *at = p->name; struct cell **to = (struct cell **)&at; strcat((char *)*to, text);", "union { char *at; const void *any; } u; u.at = p->name; strcat((char *)u.any, text);", "struct { char (*rows)[4]; } v = {p->rows}; strcat(v.rows[b & 1], text);", "struct item *h = malloc(sizeof *h); *h = ab; struct cursor c = {h->name}; strcat(c.at, text); free(h);",
    "kept@ = ab; strcat(kept_name@, text);", "kept@ = ab; strcat(kept_rows@[0], text);", "kept@ = ab; strcat(kept_at@.at, text);", "static struct item own; static char *at = own.name; own = ab; strcat(at, text);",
}
MOVED = {
    "p->full[5] = 0; struct cursor c = {p->full}; strcat(c.at + 5, text);": 2, "p->full[5] = 0; struct cursor c = {p->full}; c.at += 5; strcat(c.at, text);": 2,
    "p->full[5] = 0; struct cursor c = {p->full}; for (int i = 0; i < 5; i++) c.at++; strcat(c.at, text);": 2, "p->full[5] = 0; struct cursor c = {p->full}; for (int i = 0; i < 5; i++) ++c.at; strcat(c.at, text);": 2,
    "p->full[5] = 0; struct cursor c = {p->full + 7}; c.at -= 2; strcat(c.at, text);": 2, "p->full[5] = 0; struct cursor c = {p->full + 7}; c.at--; --c.at; strcat(c.at, text);": 2,
    "p->full[5] = 0; struct cursor c = {p->full}; char *at = c.at; at += 5; strcat(at, text);": 2, "p->full[5] = 0; struct cursor c = {p->full}; skip@(&c, 5); strcat(c.at, text);": 2,
    "p->full[5] = 0; struct cursor c = {p->full}; c.at = &c.at[5]; strcat(c.at, text);": 2, "p->full[5] = 0; struct cursor c = {p->full}, d; char *at = c.at; at += 5; d.at = at; strcat(d.at, text);": 2,
    "struct cursor c = {p->name}, d; char *at = c.at; at += 4; d.at = at; strcat(d.at, text);": 0, "struct cursor c = {p->name}, d; set@(&d, c.at + 4); strcat(d.at, text);": 0, "struct cursor c = {p->name + 4}; strcat(c.at, text);": 0, "struct cursor c = {p->name}; c.at += 4; strcpy(c.at, text);": 0, "struct cursor c = {p->name}; c.at = c.at + 4; memset(c.at, 0, b);": 0,
    "struct cursor c = {p->name + 4}; (void)strlen(c.at);": 0, "struct cursor c = {p->name}, d = {p->full}; c.at += 4; *d.at = 0; strcat(c.at, text);": 0, "struct cursor c = {p->name}, d = {p->full}; c.at += 5; strcpy(c.at, text);": 0,
    "struct cursor c = {p->name}, d = {p->full}; c.at += 5; (void)strcmp(d.at, c.at);": 0, "struct cursor c = {p->name + 4}, d = {c.at + 1}; strcat(d.at, text);": 0,
    "struct cursor c = {p->name + 4}, d = {p->full}; c.at++; *d.at = 0; strcat(c.at, text);": 0, "struct cursor c = {p->full}; c.at -= 4; strncpy(c.at, text, b);": 0, "static char *at; at = p->full; (at += 3)[1] = 0; at++; strcat(at, text);": 3,
}
FUNCTIONS = {
    "strcpy(c.at, text);": 3, "strncpy(c.at, text, b);": 4, "strncat(c.at, text, 9);": 1, "strncat(c.at, text, b);": 1, "memcpy(c.at, text, b);": 4, "memset(c.at, 0, b);": 4,
    "memset(c.at, 'x', b), (void)strlen(c.at);": 3, "memset(c.at, 'x', b), (void)strchr(c.at, 'y');": 3, "memset(c.at, 'x', b), (void)strchr(c.at, 'x');": 4, "memset(c.at, 'x', b), (void)strrchr(c.at, 'x');": 3,
    "memset(c.at, 'x', b), (void)strcmp(c.at, \"xxxxxxxxx\");": 3, "memset(c.at, 'x', b), (void)strcmp(c.at, \"xy\");": 4, "memset(c.at, 'x', b), strcpy(big, c.at);": 3, "memset(c.at, 'x', b), strcat(big, c.at);": 3, "memset(c.at, 'x', b), puts(c.at);": 3,
    "__sync_fetch_and_add(c.at + b - 1, 1);": 4, "strcat(strcpy(c.at, \"\"), text);": 3, "strcpy(c.at, \"a\"), strcpy(strchr(c.at, 'a'), text);": 3,
}
OF_STRUCTS = {
    "struct view v = {t->list}; strcat(v.who[1].name, text);": lambda b: b > 1, "struct view v = {t->list}; strcpy(v.who[b].name, \"ab\");": lambda b: b > 2, "struct view v = {t->list + b}; strcat(v.who->name, \"\");": lambda b: b > 2,
    "struct view v = {t->list}; v.who += b; memset(v.who->city, 0, 8);": lambda b: b > 2, "struct view v = {t->list}; struct person *q = v.who; q++; strcpy(q[b - 1].city, \"ab\");": lambda b: b > 2, "struct view v = {&t->list[b]}; city@(v.who, \"a\");": lambda b: b > 2,
    "struct view v = {.rows = p->rows}; strcpy(v.rows[b], \"ab\");": lambda b: b > 2, "struct cell c = {t->list}; strcat(((struct person *)c.data)[b].name, \"a\");": lambda b: b > 2, "struct view v = {t->list}; memcpy(v.who + 1, &t->list[0], b * sizeof *v.who);": lambda b: b > 2,
    "struct view v = {t->list}; char *at = v.who[b].name; strcat(at, \"a\");": lambda b: b > 2, "struct view v = {t->list}; struct cursor c = {v.who[b].name}; strcat(c.at, \"a\");": lambda b: b > 2, "struct view v = {t->list}; add@(v.who[b].name, \"a\");": lambda b: b > 2,
    "struct view v = {t->list}; memcpy(v.who[b].name, \"ab\", 3);": lambda b: b > 2, "struct view v = {t->list}; char *at = v.who[b].name; if (b < 3) strcat(at, \"a\");": lambda b: False,
    "struct view v = {.cells = p->cells}; memset(v.cells, 0, b * sizeof *v.cells);": lambda b: b > 2, "struct view v = {.cells = p->cells + 1}; strncpy((char *)v.cells, text, 4 * b);": lambda b: b > 1,
}
RIGHT = (
    "struct view v = {t->list, t}; strcpy(v.town->title, \"abcdefg\"); strcat(v.town->title, \"\"); strcpy(v.who->city, \"abcdefg\"); memset(v.town, 0, sizeof *t);",
    "struct cell c = {&t->list[1]}; const char *label = t->list[1].name, *labels[1] = {label}; strcpy(((struct person *)c.data)->city, \"abcdefg\"); strcat(((struct person *)c.data)->city, \"\"); (void)strlen(labels[0]); memcpy(c.data, t, sizeof(struct person));",
    "struct cell c = {t}; struct view v = {&t->list[1]}; strcpy(((struct town *)c.data)->title, \"abcdefg\"); memset(c.data, 0, sizeof *t); strcpy(v.who[-1].city, \"abc\");",
    "const char *labels[2] = {t->list[0].name, t->list[2].name}; struct cursor c = {(char *)t->list}; for (int i = 0; i < 2; i++) { (void)strcmp(c.at, \"ab\"); memcpy(c.at, &t->list[2], sizeof(struct person)); c.at += sizeof(struct person); } (void)strcmp(labels[0], labels[1]);",
    "const char *labels[1] = {t->list[0].name}; struct cursor c = {(char *)t->list}; c.at += sizeof(struct person); strcpy(c.at, \"abc\"); memcpy(c.at, t, sizeof(struct person)); c.at -= sizeof(struct person); (void)strcmp(labels[0], c.at);",
    "struct cursor c = {p->name, p->name + 4}, d = {p->full, p->full + 8}; while (c.at < c.end && *c.at) c.at++; strcpy(d.at, \"abc\"); snprintf(d.at, (size_t)(d.end - d.at), \"%s\", \"xyz\"); memcpy(d.at, \"abc\", 4); (void)strlen(d.at);",
    "struct cursor c = {p->full, p->full + 8}; c.end -= 4; strcpy(c.end, \"abc\"); c.end = c.at + 8; c.end--; *c.end = 0; strcat(c.end, \"\"); for (int i = 0; *c.at; c.at++) i++; c.at -= 2; strcpy(--c.at, \"a\"); strcpy(c.at += 1, \"a\"); strcpy(c.at--, \"a\");",
    "struct cursor c = {0}; char *lines[2] = {0, p->name}; if (c.at) strcpy(c.at, \"a\"); c.at = strchr(p->name, 'z'); if (c.at) strcpy(c.at, \"a\"); for (int i = 0; i < 2; i++) if (lines[i]) strcpy(lines[i], \"abc\");",
    "struct cursor c = {p->rows[0]}; for (int i = 0; i < 3; i++, c.at += 4) strcpy(c.at, \"abc\"); c.at = p->rows[1]; memset(c.at, 0, 8); struct view v = {.rows = p->rows}; memset(v.rows, 0, sizeof p->rows);",
    "struct item *h = malloc(sizeof *h); struct cursor c = {h->name}; strcpy(c.at, \"abc\"); free(h); c.at = malloc(30); strcpy(c.at, \"a longer text\"); strcat(c.at, \"x\"); free(c.at);",
    "void (*f)(char *, const char *) = add@; f(p->name, \"a\"); f(big, \"a longer text than the array\"); f((char *)&p->id, \"\"); add@(big, \"and more of it\");", "struct cursor c = {p->name}; put@(&c, \"a\"); set@(&c, big); put@(&c, \"a longer text than the array\");",
    "struct { char *at, *end; void *id; } c = {p->last, p->last + 12, &p->id}; c.at += 12; memset(c.id, 0, sizeof p->id); struct { char *at, *end; int *n; } d = {t->title, t->title + 8, &t->count}; d.at += 8; memset(d.n, 0, sizeof t->count);",
    "struct { struct person list[2], boss; } team = {{{\"a\", \"b\", 1}, {\"c\", \"d\", 2}}, {\"e\", \"f\", 3}}; struct { struct person *from, *to, *boss; } v = {team.list, team.list + 2, &team.boss}; for (; v.from < v.to; v.from++) strcpy(v.from->name, \"abc\"); strcpy(v.boss->name, \"abc\"); memset(v.boss, 0, sizeof *v.boss);",
    "struct { char tag[4], name[8]; int n; } m = {\"a\", \"b\", 1}; const char *labels[2] = {m.tag, m.name}; struct cursor c = {(char *)&m}; memcpy(c.at, \"abc\", 4); c.at += 4; memcpy(c.at, \"abcdefg\", 8); c.at += 8; memset(c.at, 0, sizeof m.n); (void)strlen(labels[b & 1]);",
    "struct { char tag[4], name[8]; int n; } m = {\"a\", \"b\", 1}; const char *labels[2] = {m.tag, m.name}; struct cursor c = {(char *)&m}; for (int i = 0; i < 12; i++) *c.at++ = 0; memset(c.at, 0, sizeof m.n); (void)strlen(labels[b & 1]);",
    "static struct { char text[8]; int n; } m; static struct { char *at, *end; void *n; } w = {m.text, m.text + 8, &m.n}; while (w.at < w.end) *w.at++ = 0; memset(w.n, 0, sizeof m.n); (void)strlen(m.text);",
    "struct cursor c = {(char *)p}, d = {(char *)p}; c.at = strchr(c.at, 'z'); if (c.at) *c.at = 0; memset(d.at, 0, sizeof *p);",
    "struct cursor c = {p->name}; __CPROVER_assume(strlen(c.at) < 4 && strlen(place@(p)) < 4 && strlen(pass@(&(struct cursor){p->name})) < 4); strcpy(c.at, \"abc\");", "union { char all[8]; struct { char one[4], two[4]; } part; } u = {{0}}; struct cursor c = {u.all, u.part.two}; strcpy(c.end, \"abc\"); memset(c.at, 0, 8);",
)
UNCHANGED = (
    "struct cursor c = {p->name}; strcpy(p->full, text); (void)c;", "struct cursor c = {big}; strcat(c.at, text); (void)strlen(p->name);", "struct view v = {t->list}; struct cursor c = {big}; strcpy(c.at, text); v.who->age = 1;", "more@(\"a\", big); (void)place@(p);",
    "struct view v = {.cells = p->cells}; struct cursor c = {big}; strcpy(c.at, text); v.cells[1] = 0;", "struct cursor c = {p->name}; c.at++; *c.at = 0;",
)
OBJECTS = "struct item r = ab, *p = &r; struct town a_town = home, *t = &a_town; char big[64] = {0}; const char *text = &\"aaaaaaaaaaaa\"[12 - b];"
CASES_OF_A_RUN = 40
Cases = list[tuple[str, int, bool]]


def _program(cases: Cases) -> str:
    functions = []
    for at, (code, size, _) in enumerate(cases):
        used, body = [], f"static void case@(void) {{ int b = {size}; {OBJECTS} {code} }}"
        for name, helper in reversed(HELPERS.items()):
            if re.search(rf"\b{name}(?:_\w+)?@", "".join([body, *used])):
                used.insert(0, helper)
        functions += [part.replace("@", f"_{at}") for part in (*used, body)]
    calls = " ".join(f"case_{at}();" for at in range(len(cases)))
    return "\n".join([DECLARATIONS, *functions, f"int main(void) {{ {calls} return 0; }}\n"])


def _wrongly_judged(directory, cases: Cases) -> list[tuple[str, int]]:
    wrong = []
    for start in range(0, len(cases), CASES_OF_A_RUN):
        some, place = cases[start : start + CASES_OF_A_RUN], directory / str(start)
        place.mkdir()
        (place / "model.i").write_text(whole_program(checked_text(place, _program(some), ())), encoding="utf-8")
        done = run_in(place, [str(find_cbmc()), "model.i", "--unwind", "34", "--unwinding-assertions", "--object-bits", "14"])
        assert "VERIFICATION" in done.stdout and re.search(r"\.unwind\..*FAILURE", done.stdout) is None, done.stdout[-1500:]
        failed = {int(at) for at in re.findall(rf"^\[[a-z_]+_(\d+)\.assertion\.\d+\] .*{OUTSIDE_THE_NAMED_ARRAY}: FAILURE$", done.stdout, re.MULTILINE)}
        wrong += [(code, size) for at, (code, size, is_wrong) in enumerate(some) if (at in failed) != is_wrong]
    return wrong


@pytest.mark.usefixtures("needs_cbmc")
def test_the_inserted_code_breaks_no_check_that_a_spec_can_ask_for(tmp_path):
    cases = [(code, 1, False) for code in (*RIGHT, *sorted(WAYS)) if "snprintf" not in code]
    (tmp_path / "model.i").write_text(whole_program(checked_text(tmp_path, _program(cases))), encoding="utf-8")
    flags = [flag for check, flag in CHECK_FLAGS.items() if check not in ("memory-leak", "enum-range", "pointer-primitive")]
    done = run_in(tmp_path, [str(find_cbmc()), "model.i", *flags, "--unwind", "34", "--unwinding-assertions", "--object-bits", "14"])
    assert "VERIFICATION SUCCESSFUL" in done.stdout, re.findall(r"^\[.*FAILURE$", done.stdout, re.MULTILINE)


def _at_the_edge(most: dict[str, int]) -> Cases:
    return [(code, size, size > room) for code, room in most.items() for size in (room, room + 1) if size > 0]


@pytest.mark.usefixtures("needs_cbmc")
def test_a_text_added_through_a_pointer_that_was_stored_stays_inside_its_array(tmp_path):
    assert _wrongly_judged(tmp_path, _at_the_edge(dict.fromkeys(sorted(WAYS), 1))) == []


@pytest.mark.usefixtures("needs_cbmc")
def test_every_library_function_through_a_stored_pointer_stays_inside_the_array(tmp_path):
    assert _wrongly_judged(tmp_path, _at_the_edge({f"struct cursor c = {{p->name}}; {code}": room for code, room in FUNCTIONS.items()})) == []


@pytest.mark.usefixtures("needs_cbmc")
def test_a_stored_pointer_keeps_its_array_when_it_moves(tmp_path):
    assert _wrongly_judged(tmp_path, _at_the_edge(MOVED)) == []


@pytest.mark.usefixtures("needs_cbmc")
def test_a_stored_pointer_to_a_struct_or_a_row_keeps_its_table(tmp_path):
    assert _wrongly_judged(tmp_path, [(code, size, is_wrong(size)) for code, is_wrong in OF_STRUCTS.items() for size in range(1, 4)]) == []


@pytest.mark.usefixtures("needs_cbmc")
def test_right_programs_with_stored_pointers_have_no_failure(tmp_path):
    assert _wrongly_judged(tmp_path, [(code, 1, False) for code in RIGHT]) == []


@pytest.mark.parametrize("code", UNCHANGED)
def test_a_program_without_a_stored_array_and_a_call_through_a_pointer_from_memory_keeps_its_text(tmp_path, code):
    read = checked_text(tmp_path, _program([(code, 1, False)]), ())
    assert followed_slots(read.tells.array_flows).isdisjoint(MEMORY) and ARRAY_STORED not in read.text and POINTER_MOVED not in read.text


@pytest.mark.parametrize("code, is_refused", [("struct cursor c = {p->name}; char *(*f)(char *, const char *) = strcat; f(c.at, text);", True), ("char *(*f)(char *, const char *) = strcat; f(big, text);", False)])
def test_strcat_behind_a_function_pointer_is_refused_beside_a_stored_array(tmp_path, code, is_refused):
    read = checked_text(tmp_path, _program([(code, 1, False)]), ()).text
    assert isinstance(read, ToolProblem) == is_refused and (not is_refused or "`strcat` is used as a value" in read.summary)


TEXTS, STRUCTS, OTHERS = MEMORY


def test_only_what_lies_on_a_way_from_an_array_through_memory_to_a_call_is_followed():
    stored = {flow(ARRAY, slot("set", 1)), flow(slot("set", 1), TEXTS), flow(ARRAY, STRUCTS), flow(ARRAY, slot("other", 0)), flow(slot("other", 0), OTHERS)}
    called = {flow(TEXTS, slot("add", 0)), flow(slot("add", 0), CHECKED_CALL), flow(slot("add", 0), CHECKED_PLACE), flow(TEXTS, slot("read", 0)), flow(slot("read", 0), CHECKED_PLACE)}
    assert followed_slots(stored) == followed_slots(called) == frozenset()
    assert followed_slots(stored | called) == {slot("set", 1), TEXTS, from_memory(slot("add", 0))}
    assert followed_slots(stored | called | {flow(STRUCTS, CHECKED_CALL)}) == {slot("set", 1), TEXTS, STRUCTS, from_memory(slot("add", 0))}
    given = followed_slots(stored | called | {flow(ARRAY, slot("add", 0)), flow(FIRST_MEMBER, slot("set", 1))})
    assert given == {slot("set", 1), from_a_first_member(slot("set", 1)), TEXTS, slot("add", 0), from_memory(slot("add", 0))}


@pytest.mark.usefixtures("needs_cbmc")
def test_the_memory_models_see_no_other_object_beside_a_stored_array(tmp_path):
    code = "kept@ = ab; strcat(kept_name@, text); struct view v = {t->list, .cells = p->cells}; v.who += 1; v.who->age = 0; v.cells++; memcpy(v.cells, p->cells, 4); struct cursor c = {p->name}; c.at++; memset(c.at, 0, b);"
    text = _program([(code, 3, False)])
    checked = checked_text(tmp_path, text, ()).text
    assert ARRAY_STORED in checked and POINTER_MOVED in checked
    (tmp_path / "raw.i").write_text(text)
    (tmp_path / "checked.i").write_text(checked)
    assert object_sizes([symbol_table(tmp_path, "raw.i")]) == object_sizes([symbol_table(tmp_path, "checked.i")])


HEADER = "#ifndef W_H\n#define W_H\n#include <stddef.h>\nstruct w_line { char mark[2]; char name[4]; char full[12]; };\nstruct w_cursor { char *at; };\nextern struct w_cursor w_open;\n"
HEADER += "unsigned w_tally(const unsigned char *table, size_t count);\nvoid w_add(struct w_cursor *to, const char *from);\nvoid w_start(struct w_cursor *to, char *text);\nvoid w_each(void (*run)(char *, const char *), char *to, const char *from);\n#endif\n"
OTHER_FILE = "#include \"w.h\"\n#include <string.h>\nstatic struct w_line w_kept;\nstruct w_cursor w_open = {w_kept.name};\nvoid w_add(struct w_cursor *to, const char *from)\n{\n    strcat(to->at, from);\n}\nvoid w_start(struct w_cursor *to, char *text)\n{\n    to->at = text;\n}\n"
OTHER_FILE += "void w_each(void (*run)(char *, const char *), char *to, const char *from)\n{\n    run(to, from);\n}\n"
IN_ANOTHER_FILE = {
    "call": "struct w_cursor c = {line.name}; w_add(&c, text);", "store": "struct w_cursor c; w_start(&c, line.name); strcat(c.at, text);", "both": "struct w_cursor c; w_start(&c, line.name); w_add(&c, text);",
    "function pointer": "w_each(w_join, line.name, text);", "initialiser": "strcat(w_open.at, text);",
}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("length, outcome", [("3", Outcome.PASS), ("4", Outcome.FAIL)])
@pytest.mark.parametrize("name", IN_ANOTHER_FILE)
def test_an_array_that_is_stored_in_one_file_is_known_in_another(tmp_path, name, length, outcome):
    body = f"struct w_line line = {{\"\", \"\", \"Ada\"}}; char text[6] = {{0}}; for (size_t i = 0; i < count && i < {length}; i++) {{ text[i] = 'a'; }}"
    join = "static void w_join(char *to, const char *from) { strcat(to, from); }\n" if "w_join" in IN_ANOTHER_FILE[name] else ""
    code = f"#include <string.h>\n{join}static unsigned w_named(size_t count)\n{{\n    {body}\n    {IN_ANOTHER_FILE[name]}\n    return line.mark[0];\n}}\n"
    result = run_cbmc(layout_project(tmp_path, source=tally_source(code, "w_named(count) * 0"), header=HEADER, more_sources=(("src/other.c", OTHER_FILE),)))
    assert result.outcome is outcome, result.summary
    assert {failure.description for failure in result.failures} == ({OUTSIDE_THE_NAMED_ARRAY} if outcome is Outcome.FAIL else set())


SHOWN = """#include "tally.h"
#include <stdio.h>
struct mark { char key[4]; int seen; };
static struct mark mark;
static char *const shown = mark.key;
static struct { const char *at; } cursor;
int tally_below(const int *a, int n, int x)
{
    int c = 0;
    for (int i = 0; i < n; i++) {
        if (a[i] < x) { c++; }
    }
    mark.key[3] = @END@;
    mark.seen = 0;
    cursor.at = mark.key;
    puts(@TEXT@);
    return c;
}
"""


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("end, outcome", [("0", Outcome.PASS), ("n == 7 ? 'x' : 0", Outcome.INCONCLUSIVE)])
@pytest.mark.parametrize("text", ["cursor.at", "shown"])
def test_the_inductive_gate_knows_the_array_of_a_stored_pointer(tmp_path, text, end, outcome):
    source = tmp_path / "tally.c"
    source.write_text(SHOWN.replace("@END@", end).replace("@TEXT@", text), encoding="utf-8")
    line = SHOWN[: SHOWN.index("    for (")].count("\n") + 1
    contract = {"file": "src/tally.c", "line": line, "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"], "assigns": ["i", "c"], "decreases": "n - i"}
    harness = (TALLY / "harness" / "return_only.c").read_text(encoding="utf-8")
    ctx = tally_context(tmp_path, data=tally_spec_data(("tally_below",)), source=source, contracts=json.dumps({"loops": [contract]}), extra={INDUCTIVE_HARNESS: harness})
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    result = run_inductive(ctx)
    assert result.outcome is outcome, result.summary
    if outcome is not Outcome.PASS:
        assert Reason.PROPERTY_UNPROVED in codes(result) and OUTSIDE_THE_NAMED_ARRAY in result.summary
