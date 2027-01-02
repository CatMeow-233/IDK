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
from leanc.rules.array_check_functions import ARRAY_STORED, POINTER_MOVED
from leanc.rules.array_flows import ARRAY, CHECKED_CALL, CHECKED_PLACE, concerns, flow, followed_slots, from_memory, longest_array, of_the_length, slot
from leanc.rules.inserted_checks import OUTSIDE_THE_NAMED_ARRAY
from leanc.rules.pointer_places import ANYWHERE, MEMORY, SEEN_AS_BYTES, is_a_place_in_memory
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
    "last": "static void last@(const char *s, va_list list) { va_list more; __builtin_va_copy(more, list); (void)__builtin_va_arg(list, int); strcat(__builtin_va_arg(list, char *), s); (void)__builtin_va_arg(more, int); strcat(__builtin_va_arg(more, char *), \"\"); __builtin_va_end(more); } static void last_of@(const char *s, ...) { va_list list; __builtin_va_start(list, s); last@(s, list); __builtin_va_end(list); }",
    "each": "static void each@(struct item *p, void (*f)(char *, const char *), const char *s) { f(p->name, s); }",
    "line": "static char *line@; static void line_to@(char *d) { line@ = d; }",
    "table": "static void (*const table@[2])(char *, const char *) = {0, add@};",
    "kept": "static struct item kept@; static char *kept_name@ = kept@.name, *kept_rows@[] = {kept@.rows[1], kept@.full}; static struct cursor kept_at@ = {kept@.name};",
    "make": "static struct cursor make@(char *at) { struct cursor c = {at, at}; return c; }",
    "cast": "static char *cast@(struct item *p) { return (char *)(struct inner *)p->name; }",
    "skip": "static void skip@(struct cursor *c, int n) { c->at = c->at + n; }",
    "find": "static void find@(struct item *p, void *out) { *(void **)out = p->name; }",
    "past": "static char *past@(char *at) { return at + 4; }",
    "clear": "static void clear@(void *d, size_t n) { void **to = &d; memset(*to, 0, n); }",
    "behind": "static struct person *behind@(struct person *q) { return q + 1; }",
    "fill": "static void fill@(char *d) { strcpy(d, \"abc\"); }",
    "opened": "static int opened@(struct cursor *c, char *at) { c->at = at; return 1; }",
    "joined": "static int joined@(char *d, const char *s) { strcat(d, s); return 1; }",
    "second": "static void second@(int n, char *d, const char *s) { (void)n; strcat(d, s); }",
    "visited": "static void visited@(void *context, const char *s) { struct cursor *c = context; strcat(c->at, s); }",
    "held": "static struct item held@; static struct cursor *held_cursor@ = &(struct cursor){held@.name}; static char *const *const held_list@ = (char *const[]){held@.full, held@.name}, *held_text@ = {held@.name};",
    "whole": "static struct person *whole@ = &(struct person){\"ab\", \"x\", 1};",
    "literal": "static char *literal@ = (struct item){7, \"ab\"}.name;",
    "city": "static void city@(struct person *p, const char *s) { strcat(p->city, s); }",
    "wide": "struct wide@ { char code[12]; }; static void wide_put@(struct wide@ *in, const char *s) { strcat(in->code, s); } static struct wide@ *wide_of@(char *at) { return (struct wide@ *)at; }",
    "head": "struct head@ { int n; char tag[4], text[8]; }; static void head_put@(struct head@ *in, const char *s) { strcat(in->tag, s); }",
    "mark": "struct mark@ { int n; char text[1]; }; static void mark_put@(struct mark@ *in, const char *s) { strcat(in->text, s); }",
    "owner": "static struct person *owner@(char *name) { return (struct person *)name; }",
    "node": "struct node@ { struct node@ *next; char text[]; };",
    "many": "static void many@(char *a, int b, int c, int d, int e, int f, int g, int h, int i, int j, int k, int l, int m, int n, int o, int q, char *to, const char *s) { *a = 0; strcat(to, s); }",
}
WAYS = {
    "struct cursor c = {p->name}; put@(&c, text);", "struct cursor c; c.at = p->name; all@(c, text);", "struct cursor c; set@(&c, p->name); strcat(c.at, text);",
    "struct cursor c; set@(&c, p->name); strcat(pass@(&c), text);", "struct cursor c = {p->name}, d = c, *e = &d; strcat(e->at, text);",
    "struct cursor c; struct cursor *e = &c; char **at = &e->at; *at = p->name; strcat(c.at, text);", "put@(&(struct cursor){p->name}, text);",
    "put@(&(struct cursor){.end = big, .at = p->name}, text);", "char *lines[2] = {p->name, p->full}; strcat(lines[0], text);",
    "char *lines[3]; for (int i = 0; i < 3; i++) lines[i] = p->rows[i]; strcat(lines[b & 1], text);", "static char *at; at = p->name; strcat(at, text);",
    "line_to@(p->name); strcat(line@, text);", "char *at = p->name; through@(&at, text);", "char *at = p->name, **to = &at; (void)to; strcat(at, text);",
    "again@(p->name, text);", "void (*f)(char *, const char *) = add@; f(p->name, text);", "table@[1](p->name, text);", "each@(p, add@, text);", "(*add@)(p->name, text);",
    "char *(*f)(struct item *) = place@; strcat(f(p), text);", "more@(text, p->name);", "last_of@(text, 7, p->name);", "struct cell one = {p->name, 0}, two = {0, &one}; strcat(two.next->data, text);",
    "struct cursor *c = malloc(sizeof *c); c->at = p->name; strcat(c->at, text); free(c);", "add@((char *)(struct inner *)p->name, text);", "char *at; (void)strtol(p->name, &at, 10); strcat(at, text);",
    "struct cursor c; c.at = c.end = p->name; strcat(c.at, text);", "struct cursor c = {b < 9 ? p->name : big}; strcat(c.at, text);", "struct cursor c = {({ char *x = p->name; x; })}; strcat(c.at, text);",
    "strcat(make@(p->name).end, text);", "struct cursor c; c.at = (struct inner){\"ab\"}.code; strcat(c.at, text);", "void (*f)(char *, const char *) = add@; struct cursor c = {p->name}; add@(c.at, text); (void)f;",
    "char *kept, *at = p->name; memcpy(&kept, &at, sizeof at); strcat(kept, text);",
    "char *lines[2] = {p->name, p->full}, *first = lines[0]; lines[0] = lines[1]; lines[1] = first; strcat(lines[1], text);", "strcat(cast@(p), text);",
    "union { char *at; const void *any; } u; u.at = p->name; strcat((char *)u.any, text);", "struct { char (*rows)[4]; } v = {p->rows}; strcat(v.rows[b & 1], text);", "struct item *h = malloc(sizeof *h); *h = ab; struct cursor c = {h->name}; strcat(c.at, text); free(h);",
    "kept@ = ab; strcat(kept_name@, text);", "kept@ = ab; strcat(kept_rows@[0], text);", "kept@ = ab; strcat(kept_at@.at, text);", "static struct item own; static char *at = own.name; own = ab; strcat(at, text);",
    "held@ = ab; strcat(held_cursor@->at, text);", "held@ = ab; strcat(held_list@[1], text);", "held@ = ab; strcat(held_text@, text);", "struct cursor c = {.at = {p->name}}; strcat(c.at, text);",
    "struct cursor c; __CPROVER_assume(opened@(&c, p->name)); strcat(c.at, text);", "struct cursor c; __CPROVER_assume((c.at = p->name) != 0); strcat(c.at, text);", "__CPROVER_assume(joined@(p->name, text));", "struct cursor c = {p->name}; __CPROVER_assume(strcat(c.at, text) != 0);", "char *at; find@(p, &at); strcat(at, text);",
    "union { struct { char *text; } a; struct { const void *any; } b; } u; u.a.text = p->name; strcat((char *)u.b.any, text);",
}
READ_AS_A_STRUCT = (
    "struct inner *in = (struct inner *)p->name; struct { struct inner *in; } c = {in}; %s((char *)c.in, text);", "struct { struct inner *in; } c = {(struct inner *)p->name}; %s((char *)c.in, text);",
    "union { char *at; struct cell *cell; } u; u.at = p->name; %s((char *)u.cell, text);", "char *at = p->name; struct cell **to = (struct cell **)&at; %s((char *)*to, text);",
    "struct inner *in; find@(p, &in); %s((char *)in, text);", "struct inner *in; char *at = p->name; memcpy(&in, &at, sizeof at); %s((char *)in, text);",
    "union { struct { char *text; } a; struct { struct inner *in; } b; } u; u.a.text = p->name; %s((char *)u.b.in, text);",
)
MOVED = {
    "p->full[5] = 0; struct cursor c = {p->full}; strcat(c.at + 5, text);": 2, "p->full[5] = 0; struct cursor c = {p->full}; c.at += 5; strcat(c.at, text);": 2,
    "p->full[5] = 0; struct cursor c = {p->full}; for (int i = 0; i < 5; i++) c.at++; strcat(c.at, text);": 2, "p->full[5] = 0; struct cursor c = {p->full}; for (int i = 0; i < 5; i++) ++c.at; strcat(c.at, text);": 2,
    "p->full[5] = 0; struct cursor c = {p->full + 7}; c.at -= 2; strcat(c.at, text);": 2, "p->full[5] = 0; struct cursor c = {p->full + 7}; c.at--; --c.at; strcat(c.at, text);": 2,
    "p->full[5] = 0; struct cursor c = {p->full}; char *at = c.at; at += 5; strcat(at, text);": 2, "p->full[5] = 0; struct cursor c = {p->full}; skip@(&c, 5); strcat(c.at, text);": 2,
    "p->full[5] = 0; struct cursor c = {p->full}; c.at = &c.at[5]; strcat(c.at, text);": 2, "p->full[5] = 0; struct cursor c = {p->full}, d; char *at = c.at; at += 5; d.at = at; strcat(d.at, text);": 2,
    "struct cursor c = {p->name}, d; char *at = c.at; at += 4; d.at = at; strcat(d.at, text);": 0, "struct cursor c = {p->name}, d; set@(&d, c.at + 4); strcat(d.at, text);": 0, "struct cursor c = {p->name + 4}; strcat(c.at, text);": 0, "struct cursor c = {p->name}; c.at += 4; strcpy(c.at, text);": 0, "struct cursor c = {p->name}; c.at = c.at + 4; memset(c.at, 0, b);": 0,
    "struct cursor c = {t->list[1].name}; c.at += 4; strcpy(c.at, text);": 0, "struct cursor c = {t->list[1].name}; for (int i = 0; i < 4; i++) c.at++; snprintf(c.at, b, \"%s\", \"\");": 0, "struct cursor c = {t->list[1].name}; memset(c.at, 0, b);": 4, "char (*rows)[4] = p->rows; struct cursor c = {*rows}; memset(c.at, 0, b);": 4,
    "struct cursor c = {p->name + 4}; (void)strlen(c.at);": 0, "struct cursor c = {p->name}, d = {p->full}; c.at += 4; *d.at = 0; strcat(c.at, text);": 0, "struct cursor c = {p->name}, d = {p->full}; c.at += 5; strcpy(c.at, text);": 0,
    "struct cursor c = {p->name}, d = {p->full}; c.at += 5; (void)strcmp(d.at, c.at);": 0, "struct cursor c = {p->name + 4}, d = {c.at + 1}; strcat(d.at, text);": 0,
    "struct cursor c = {p->name + 4}, d = {p->full}; c.at++; *d.at = 0; strcat(c.at, text);": 0, "struct cursor c = {p->full}; c.at -= 4; strncpy(c.at, text, b);": 0, "static char *at; at = p->full; (at += 3)[1] = 0; at++; strcat(at, text);": 3,
    "struct cursor c = {p->name + 4, p->name}; strcat(c.at, text); strcat(c.end, \"\");": 0, "struct cursor c = {p->name, p->name + 4}; strcat(c.end, text); strcat(c.at, \"\");": 0, "struct cursor c = {p->rows[0]}; c.at += 4; strcat(c.at, text);": 1,
    "struct cursor c = {p->name}; c.at = (char *)((struct inner *)c.at + 1); strcpy(c.at, text);": 0, "struct cursor c = {p->name, p->name}; c.end += 5; c.at += 4; strcat(c.end, text);": 0,
    "struct cursor c = {p->name}; char *(*f)(char *) = past@; c.at = f(c.at); strcat(c.at, text);": 0, "p->full[1] = 0; struct cursor c = {p->full}; char *(*f)(char *) = past@; c.at = f(c.at); p->full[3] = 0; strcat(c.at - 1, text);": 4,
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
    "struct view v = {t->list}; const char *labels[1] = {t->list[1].name}; (void)strlen(labels[0]); memset(v.who, 0, (b + 1) * sizeof *v.who);": lambda b: b > 2,
    "struct cell c = {&t->list[1]}; char *labels[1] = {t->list[1].name}; memset(c.data, 0, sizeof(struct person)); strncpy(labels[0], text, 3 + b);": lambda b: b > 1,
    "struct cell c = {&t->list[1]}; const char *labels[1] = {t->list[1].name}; memset(c.data, 0, sizeof(struct person)); strcpy((char *)labels[0], &\"aaaaa\"[4 - b]);": lambda b: b > 2,
    "struct view v = {t->list}; memcpy(v.who[b].name, \"ab\", 3);": lambda b: b > 2, "struct view v = {t->list}; char *at = v.who[b].name; if (b < 3) strcat(at, \"a\");": lambda b: False,
    "struct view v = {.cells = p->cells}; memset(v.cells, 0, b * sizeof *v.cells);": lambda b: b > 2, "struct view v = {.cells = p->cells + 1}; strncpy((char *)v.cells, text, 4 * b);": lambda b: b > 1,
}
FROM_A_STORED_TABLE = (
    "struct view v = {t->list}; const char *l[1]; l[0] = v.who[b].name; strcpy((char *)l[0], \"ab\");", "struct view v = {t->list}; char *l[1]; l[0] = v.who[b].city + 1; *l[0] = 0; strcat(l[0], \"\");",
    "struct view v = {t->list}; char *at = v.who[b].name; struct cursor c = {at}; strcpy(c.at, \"ab\");", "struct view v = {t->list}, w; w.who = v.who + b; struct cursor c = {w.who->city}; strcat(c.at, \"\");",
    "struct view v = {t->list}; struct cursor c = {(*behind@(v.who + b - 1)).city}; strcat(c.at, \"\");", "struct view v = {.rows = p->rows}; struct cursor c = {v.rows[b]}; strcat(c.at, \"\");",
    "struct view v = {.rows = p->rows}; strcpy(v.rows[0] + 4 * b, \"abc\");", "struct view v = {.rows = p->rows}; char *at = v.rows[0]; at += 4 * b; *at = 0; strcat(at, \"\");", "struct view v = {.rows = p->rows}; char *at = v.rows[0]; at += 4 * b; *at = 0; struct cursor c = {at}; strcat(c.at, \"\");",
    "struct view v = {.rows = p->rows}; struct cursor c = {v.rows[1]}; c.at += 4 * (b - 1); strcpy(c.at, \"abc\");", "struct view v = {.rows = p->rows}; memset(v.rows[1], 0, 4 * b);", "struct view v = {.rows = p->rows}; struct cursor c = {v.rows[1]}; memset(c.at, 0, 4 * b);",
    "struct view v = {.rows = p->rows}; char (*q)[4] = v.rows; q += b; struct cursor c = {*q}; strcat(c.at, \"\");", "struct view v = {.rows = p->rows}; v.rows += b; struct cursor c = {*v.rows}; strcat(c.at, \"\");", "struct view v = {.rows = p->rows}; fill@(v.rows[0] + 4 * b);",
)
RIGHT = (
    "struct view v = {.rows = p->rows}; struct cursor c = {v.rows[1]}; for (int i = 0; i < 2; i++, c.at += 4) strcat(strcpy(c.at, \"ab\"), \"c\"); memset(v.rows[1], 0, 8); char (*heap)[4] = malloc(12); struct view w = {.rows = heap}; c.at = w.rows[1]; memset(c.at, 0, 8); c.at += 4; strcpy(c.at, \"abc\"); free(heap);",
    "struct cursor c = {p->name, p->name + 4}, d = {p->full}; d.at += 2; strcpy(d.at, \"abc\"); memset(d.at, 0, 4); puts(c.end - 4);",
    "struct view v = {t->list, t}; strcpy(v.town->title, \"abcdefg\"); strcat(v.town->title, \"\"); strcpy(v.who->city, \"abcdefg\"); memset(v.town, 0, sizeof *t);",
    "struct cell c = {&t->list[1]}; const char *label = t->list[1].name, *labels[1] = {label}; strcpy(((struct person *)c.data)->city, \"abcdefg\"); strcat(((struct person *)c.data)->city, \"\"); (void)strlen(labels[0]); memcpy(c.data, t, sizeof(struct person));",
    "struct cell c = {t}; struct view v = {&t->list[1]}; strcpy(((struct town *)c.data)->title, \"abcdefg\"); memset(c.data, 0, sizeof *t); strcpy(v.who[-1].city, \"abc\");",
    "struct cursor c = {p->name, p->name + 4}, d = {p->full, p->full + 8}; while (c.at < c.end && *c.at) c.at++; strcpy(d.at, \"abc\"); snprintf(d.at, (size_t)(d.end - d.at), \"%s\", \"xyz\"); memcpy(d.at, \"abc\", 4); (void)strlen(d.at);",
    "struct cursor c = {p->full, p->full + 8}; c.end -= 4; strcpy(c.end, \"abc\"); c.end = c.at + 8; c.end--; *c.end = 0; strcat(c.end, \"\"); for (int i = 0; *c.at; c.at++) i++; c.at -= 2; strcpy(--c.at, \"a\"); strcpy(c.at += 1, \"a\"); strcpy(c.at--, \"a\");",
    "struct cursor c = {0}; char *lines[2] = {0, p->name}; if (c.at) strcpy(c.at, \"a\"); c.at = strchr(p->name, 'z'); if (c.at) strcpy(c.at, \"a\"); for (int i = 0; i < 2; i++) if (lines[i]) strcpy(lines[i], \"abc\");",
    "struct cursor c = {p->rows[0]}; for (int i = 0; i < 3; i++, c.at += 4) strcpy(c.at, \"abc\"); c.at = p->rows[1]; memset(c.at, 0, 8); struct view v = {.rows = p->rows}; memset(v.rows, 0, sizeof p->rows);",
    "struct item *h = malloc(sizeof *h); struct cursor c = {h->name}; strcpy(c.at, \"abc\"); free(h); c.at = malloc(30); strcpy(c.at, \"a longer text\"); strcat(c.at, \"x\"); free(c.at);",
    "void (*f)(char *, const char *) = add@; f(p->name, \"a\"); f(big, \"a longer text than the array\"); add@(big, \"and more of it\");", "struct cursor c = {p->name}; put@(&c, \"a\"); set@(&c, big); put@(&c, \"a longer text than the array\");",
    "struct { struct person list[2], boss; } team = {{{\"a\", \"b\", 1}, {\"c\", \"d\", 2}}, {\"e\", \"f\", 3}}; struct { struct person *from, *to, *boss; } v = {team.list, team.list + 2, &team.boss}; for (; v.from < v.to; v.from++) strcpy(v.from->name, \"abc\"); strcpy(v.boss->name, \"abc\"); memset(v.boss, 0, sizeof *v.boss);",
    "struct cursor c = {p->name}; __CPROVER_assume(strlen(c.at) < 4 && strlen(place@(p)) < 4 && strlen(pass@(&(struct cursor){p->name})) < 4); strcpy(c.at, \"abc\");", "union { char all[8]; struct { char one[4], two[4]; } part; } u = {{0}}; struct cursor c = {u.all, u.part.two}; strcpy(c.end, \"abc\"); memset(c.at, 0, 8);",
    "union { char all[12]; char key[4]; } u = {{0}}; struct cell c = {u.all}; const char *keys[1] = {u.key}; strcpy(c.data, \"a long text\"); puts(keys[0]);",
    "union { char all[12]; struct { char key[4], value[8]; } pair; } u = {{0}}; struct { char *text, *key, *value; } s = {u.all, u.pair.key, u.pair.value}; strcpy(s.text, \"a long text\"); strcpy(s.key, \"abc\"); strcpy(s.value, \"abcdefg\"); memset(s.text, 0, 12);",
)
RIGHT_WITH_THE_BYTES_OF_A_STRUCT = (
    "struct { char data[8], more[60]; } f = {{0}, {0}}; struct cursor c = {f.data + 2}; struct wide@ *in = (struct wide@ *)c.at; strcpy(in->code, \"abcde\"); (void)strlen(in->code);",
    "strcpy(owner@(t->list[1].name)->city, \"abcdefg\"); memset(owner@(t->list[1].name), 0, sizeof(struct person));", "char *l[1] = {t->list[1].name}; struct person *q = (struct person *)l[0]; (void)strcmp(q->city, \"y\"); memcpy(q, t->list, sizeof *q);",
    "struct outer { struct inner in; char more[8]; int n; } o = {{\"ab\"}, \"cd\", 1}; struct cursor c = {o.in.code}; struct cell d = {c.at}; strcpy(((struct outer *)d.data)->more, \"abcdefg\"); struct outer *whole = d.data; memset(whole, 0, sizeof o);",
    "const char *labels[1] = {t->list[0].name}; clear@(t, sizeof *t); (void)strlen(labels[0]);",
    "struct { char tag[4], name[8]; int n; } m = {\"a\", \"b\", 1}; const char *labels[2] = {m.tag, m.name}; struct cell c = {&m}; memcpy(c.data, big, 2); c.data = (char *)c.data + 2; memcpy(c.data, big, 4); c.data = (char *)c.data + 4; memcpy(c.data, big, 10); (void)strlen(labels[b & 1]);",
    "struct cell c = {t->list}; const char *labels[1] = {t->list[0].name}; char *at = c.data; at += sizeof(struct person); struct cursor d = {at}; strcpy(d.at, \"abc\"); (void)strlen(labels[0]);",
    "struct { char *at, *end; void *id; } c = {p->last, p->last + 12, &p->id}; c.at += 12; memset(c.id, 0, sizeof p->id); struct { char *at, *end; int *n; } d = {t->title, t->title + 8, &t->count}; d.at += 8; memset(d.n, 0, sizeof t->count);",
    "static struct { char text[8]; int n; } m; static struct { char *at, *end; void *n; } w = {m.text, m.text + 8, &m.n}; while (w.at < w.end) *w.at++ = 0; memset(w.n, 0, sizeof m.n); (void)strlen(m.text);",
    "const char *labels[2] = {t->list[0].name, t->list[2].name}; struct cursor c = {(char *)t->list}; for (int i = 0; i < 2; i++) { (void)strcmp(c.at, \"ab\"); memcpy(c.at, &t->list[2], sizeof(struct person)); c.at += sizeof(struct person); } (void)strcmp(labels[0], labels[1]);",
    "const char *labels[1] = {t->list[0].name}; struct cursor c = {(char *)t->list}; c.at += sizeof(struct person); strcpy(c.at, \"abc\"); memcpy(c.at, t, sizeof(struct person)); c.at -= sizeof(struct person); (void)strcmp(labels[0], c.at);",
    "struct { char tag[4], name[8]; int n; } m = {\"a\", \"b\", 1}; const char *labels[2] = {m.tag, m.name}; struct cursor c = {(char *)&m}; memcpy(c.at, \"abc\", 4); c.at += 4; memcpy(c.at, \"abcdefg\", 8); c.at += 8; memset(c.at, 0, sizeof m.n); (void)strlen(labels[b & 1]);",
    "struct { char tag[4], name[8]; int n; } m = {\"a\", \"b\", 1}; const char *labels[2] = {m.tag, m.name}; struct cursor c = {(char *)&m}; for (int i = 0; i < 12; i++) *c.at++ = 0; memset(c.at, 0, sizeof m.n); (void)strlen(labels[b & 1]);",
    "struct cursor c = {(char *)p}, d = {(char *)p}; c.at = strchr(c.at, 'z'); if (c.at) *c.at = 0; memset(d.at, 0, sizeof *p);",
)
RIGHT_BEHIND_A_LITERAL = ("const char *labels[1] = {whole@->name}; memset(whole@, 0, sizeof *whole@); (void)strlen(labels[0]);",)
A_STRUCT_AS_A_TEXT = (
    "strcat((char *)p + __builtin_offsetof(struct item, name), text);", "struct cursor c = {(char *)p + __builtin_offsetof(struct item, name)}; strcat(c.at, text);", "strcat((char *)&p->rows[1], text);", "strcat(p->rows + 1, text);",
    "void *row = &p->rows[1]; add@(row, text);", "struct { struct inner in; char more[4]; } m = {{\"ab\"}, \"\"}; strcat((char *)&m.in, text);", "struct { struct inner in; char more[4]; } m = {{\"ab\"}, \"\"}; struct cell c = {&m.in}; strcat(c.data, text);",
    "struct { char mark, more[4]; } m = {0, \"\"}; strcat(&m.mark, text);", "int *id = &p->id; strcat((char *)id, text);", "strncat(strcpy((char *)&p->rows[1], \"a\"), text, 2);", "char *(*f)(char *, const char *) = strcat; f((char *)&p->rows[1], text);", "strcat(big, (char *)&p->rows[1]);",
)
LAID_OVER = {
    "struct { char *at; struct wide@ *in; } c = {t->list[1].name, (struct wide@ *)t->list[1].name}; strcat(c.in->code, text);": 1, "struct cursor c = {t->list[1].name}; strcat(wide_of@(c.at)->code, text);": 1,
    "struct wide@ *in = (struct wide@ *)p->name; strcat(in->code, text);": 1, "wide_put@((struct wide@ *)p->name, text);": 1, "strcat(wide_of@(p->name)->code, text);": 1, "struct { struct wide@ *in; } c = {(struct wide@ *)p->name}; strcat(c.in->code, text);": 1,
    "struct cell c = {p->name}; struct wide@ *in = c.data; strcat(in->code, text);": 1, "struct wide@ *in = (struct wide@ *)p->name; struct cursor c = {in->code}; strcat(c.at, text);": 1, "p->last[0] = 0; struct wide@ *in = (struct wide@ *)p->last; strcat(in->code, text);": 11,
    "p->last[4] = 0; struct head@ *in = (struct head@ *)p->last; head_put@(in, text);": 3, "p->last[4] = 0; struct { struct head@ *in; } c = {(struct head@ *)p->last}; strcat(c.in->tag, text);": 3,
    "char heap[24] = {0}; struct head@ *in = (struct head@ *)heap; strcat(in->tag, \"abc\"); strcat(in->text, text);": 7,
    "struct { int id; char data[24]; int more; } f = {1, {0}, 2}; struct cursor c = {f.data}; struct head@ *in = (struct head@ *)(c.at + 4); strcat(in->tag, text); strcat(in->text, \"abc\");": 3,
    "struct { char data[12], more[8]; } f = {{0}, {0}}; struct cell c = {f.data}; struct head@ *in = c.data; strcat(in->tag, \"abc\"); strcat(in->text, text);": 3, "struct { char data[8], more[8]; } f = {{0}, {0}}; struct cell c = {f.data}; struct head@ *in = c.data; strcat(in->text, \"\");": 0,
}
BACK_TO_THE_STRUCT = {
    "struct view v = {t->list}; struct person one = {\"ab\", \"y\", 1}, *who = b < 9 ? &one : v.who; strcat(who->city, text);": 6,
    "struct person *q = (struct person *)t->list[1].name; strcat(q->city, text);": 6, "char *l[1] = {t->list[1].name}; struct person *q = (struct person *)l[0]; strcat(q->city, text);": 6,
    "struct { struct person *who; } c = {(struct person *)&t->list[1].name}; strcat(c.who->city, text);": 6, "union { int number; char key[4]; struct { char key[4], value[8]; } pair; } u = {.pair = {\"ab\", \"\"}}, *w = (void *)u.key; strcat(w->pair.value, text);": 7,
    "struct person *q = (struct person *)t->list[2].name; strcat(q[b - 1].city, \"a\");": 1, "char *l[1] = {t->list[2].name}; struct person *q = (struct person *)l[0]; strcat(q[b - 1].city, \"a\");": 1,
    "struct person *q = (struct person *)t->list[1].city; strcat(q->city, text);": 3, "char *l[1] = {t->list[1].city}; struct person *q = (struct person *)l[0]; strcat(q->city, text);": 3,
    "struct person *q = (struct person *)(t->list[1].name + 2); strcat(q->city, \"\");": 0, "char *l[1] = {t->list[1].name + 2}; struct person *q = (struct person *)l[0]; strcat(q->city, \"\");": 0,
}
IN_FRONT_OF_MORE = (
    "struct { struct mark@ first; char full[8]; } o = {{1, \"\"}, \"\"}; mark_put@(&o.first, text);", "struct mark@ v[2] = {{1, \"\"}, {2, \"\"}}, *q = v; q++; mark_put@(q, text);",
    "struct mark@ *v = malloc(2 * sizeof *v), *q = v; q->text[0] = 0; q = q + 1; q->text[0] = 0; struct cursor c = {q->text}; strcat(c.at, text); free(v);",
)
SKIPPED = (
    "switch (b) { static struct item own; static char *at = own.name; default: strcat(at, text); }", "static struct item own; if (b) goto add; static char *at = own.name; add: strcat(at, text);",
)
UNCHANGED = (
    "struct cursor c = {p->name}; strcpy(p->full, text); (void)c;", "struct cursor c = {big}; strcat(c.at, text); (void)strlen(p->name);", "struct view v = {t->list}; struct cursor c = {big}; strcpy(c.at, text); v.who->age = 1;", "more@(\"a\", big); (void)place@(p);",
    "struct view v = {.cells = p->cells}; struct cursor c = {big}; strcpy(c.at, text); v.cells[1] = 0;", "struct cursor c = {p->name}; c.at++; *c.at = 0;",
)
OBJECTS = "struct item r = ab, *p = &r; struct town a_town = home, *t = &a_town; char big[64] = {0}; const char *text = &\"aaaaaaaaaaaa\"[12 - b];"
CASES_OF_A_RUN = 40
Cases = list[tuple[str, int, bool]]
OF_ELEMENTS = "extern char letter; extern int number; extern struct person *nobody; typedef char letter_t; typedef int number_t; typedef struct person person_t;\n"
ELEMENTS = {
    "typedef": {"char": "letter_t", "int": "number_t", "struct person": "person_t"},
    "typeof": {"char": "__typeof__(letter)", "int": "__typeof__(number)", "struct person": "__typeof__(*nobody)"},
    "unknown": {"char": "__typeof__(*(&letter))", "int": "__typeof__(number + 0)", "struct person": "__typeof__(*(nobody + 0))"},
}
ONLY_IN_KNOWN_ELEMENTS = (
    "(struct inner *)p->name, text", "find@(p, &at)", "strcat(cast@(p), text)", "two.next->data", "strcat(q->city, text)", "strcat(q[b - 1].city, ",
)


def _declared_by(elements: str) -> str:
    before, structs = DECLARATIONS.split("struct inner {")
    declared = re.sub(r"\b(char|int|struct person) (?=\w+\[)", lambda element: f"{ELEMENTS[elements][element[1]]} ", f"struct inner {{{structs}")
    return f"{before}{OF_ELEMENTS}{declared}"


def _program(cases: Cases, declarations: str = DECLARATIONS) -> str:
    functions = []
    for at, (code, size, _) in enumerate(cases):
        used, body = [], f"static void case@(void) {{ int b = {size}; {OBJECTS} {code} }}"
        for name, helper in reversed(HELPERS.items()):
            if re.search(rf"\b{name}(?:_\w+)?@", "".join([body, *used])):
                used.insert(0, helper)
        functions += [part.replace("@", f"_{at}") for part in (*used, body)]
    calls = " ".join(f"if (chosen == {at}) case_{at}();" for at in range(len(cases)))
    return "\n".join([declarations, *functions, f"int main(void) {{ int chosen; {calls} return 0; }}\n"])


def _wrongly_judged(directory, cases: Cases, declarations: str = DECLARATIONS) -> list[tuple[str, int]]:
    wrong = []
    for start in range(0, len(cases), CASES_OF_A_RUN):
        some, place = cases[start : start + CASES_OF_A_RUN], directory / str(start)
        place.mkdir()
        (place / "model.i").write_text(whole_program(checked_text(place, _program(some, declarations), ())), encoding="utf-8")
        done = run_in(place, [str(find_cbmc()), "model.i", "--unwind", "34", "--unwinding-assertions", "--object-bits", "14"])
        assert "VERIFICATION" in done.stdout and re.search(r"\.unwind\..*FAILURE", done.stdout) is None, done.stdout[-1500:]
        failed = {int(at) for at in re.findall(rf"^\[[a-z_]+_(\d+)\.assertion\.\d+\] .*{OUTSIDE_THE_NAMED_ARRAY}: FAILURE$", done.stdout, re.MULTILINE)}
        wrong += [(code, size) for at, (code, size, is_wrong) in enumerate(some) if (at in failed) != is_wrong]
    return wrong


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("programs", [RIGHT, sorted(WAYS), RIGHT_WITH_THE_BYTES_OF_A_STRUCT, RIGHT_BEHIND_A_LITERAL], ids=["right", "ways", "structs", "literal"])
def test_the_inserted_code_breaks_no_check_that_a_spec_can_ask_for(tmp_path, programs):
    cases = [(code, 1, False) for code in programs if "snprintf" not in code]
    (tmp_path / "model.i").write_text(whole_program(checked_text(tmp_path, _program(cases))), encoding="utf-8")
    flags = [flag for check, flag in CHECK_FLAGS.items() if check not in ("memory-leak", "enum-range")]
    done = run_in(tmp_path, [str(find_cbmc()), "model.i", *flags, "--unwind", "34", "--unwinding-assertions", "--object-bits", "14"])
    assert "VERIFICATION SUCCESSFUL" in done.stdout, re.findall(r"^\[.*FAILURE$", done.stdout, re.MULTILINE)


def _at_the_edge(most: dict[str, int]) -> Cases:
    return [(code, size, size > room) for code, room in most.items() for size in (room, room + 1) if size > 0]


@pytest.mark.usefixtures("needs_cbmc")
def test_a_text_added_through_a_pointer_that_was_stored_stays_inside_its_array(tmp_path):
    assert _wrongly_judged(tmp_path, _at_the_edge(dict.fromkeys(sorted(WAYS), 1))) == []


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("elements", ELEMENTS)
def test_a_stored_pointer_keeps_its_array_however_the_elements_are_written(tmp_path, elements):
    of_a_table = [(code, size, size > 2) for code in FROM_A_STORED_TABLE for size in (2, 3)]
    for at, cases in enumerate((*map(_at_the_edge, (dict.fromkeys(sorted(WAYS), 1), MOVED, LAID_OVER, BACK_TO_THE_STRUCT)), of_a_table)):
        known = [case for case in cases if elements != "unknown" or not any(code in case[0] for code in ONLY_IN_KNOWN_ELEMENTS)]
        (tmp_path / f"{at}").mkdir()
        assert _wrongly_judged(tmp_path / f"{at}", known[list(ELEMENTS).index(elements) :: len(ELEMENTS)], _declared_by(elements)) == []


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
def test_an_array_of_a_table_that_was_stored_lies_in_that_table(tmp_path):
    assert _wrongly_judged(tmp_path, [(code, size, size > 2) for code in FROM_A_STORED_TABLE for size in range(1, 4)]) == []


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("programs", [LAID_OVER, BACK_TO_THE_STRUCT], ids=["another struct", "its own struct"])
def test_an_array_of_a_struct_that_lies_over_another_array_lies_in_that_array(tmp_path, programs):
    assert _wrongly_judged(tmp_path, _at_the_edge(programs)) == []


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("programs", [RIGHT, RIGHT_WITH_THE_BYTES_OF_A_STRUCT, RIGHT_BEHIND_A_LITERAL], ids=["arrays", "structs", "literal"])
def test_right_programs_with_stored_pointers_have_no_failure(tmp_path, programs):
    assert _wrongly_judged(tmp_path, [(code, 1, False) for code in programs]) == []


@pytest.mark.usefixtures("needs_cbmc")
def test_a_stored_pointer_that_is_read_as_a_pointer_to_a_struct_keeps_its_array(tmp_path):
    assert _wrongly_judged(tmp_path, _at_the_edge({code % "strcpy": 3 for code in READ_AS_A_STRUCT})) == []


@pytest.mark.parametrize("code", UNCHANGED)
def test_a_program_without_a_stored_array_and_a_call_through_a_pointer_from_memory_keeps_its_text(tmp_path, code):
    read = checked_text(tmp_path, _program([(code, 1, False)]), ())
    assert not any(map(is_a_place_in_memory, followed_slots(read.tells.array_flows))) and ARRAY_STORED not in read.text and POINTER_MOVED not in read.text


REFUSED = [(code, "name the array of characters itself") for code in (*A_STRUCT_AS_A_TEXT, *(code % "strcat" for code in READ_AS_A_STRUCT))]
REFUSED += [(code, "a jump can skip the declaration") for code in SKIPPED] + [("strcat(literal@, text);", "a compound literal at file scope")]
REFUSED += [("struct cursor c = {p->name}; char *(*f)(char *, const char *) = strcat; f(c.at, text);", "`strcat` is used as a value")]
REFUSED += [(code, "in front of other data") for code in IN_FRONT_OF_MORE]
REFUSED += [("many@(p->full, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, p->name, text);", "numbers differ by 16")]


@pytest.mark.parametrize("code, why", REFUSED)
def test_a_text_added_at_a_place_that_cannot_be_named_is_refused(tmp_path, code, why):
    read = checked_text(tmp_path, _program([(code, 1, False)]), ()).text
    assert isinstance(read, ToolProblem) and why in read.summary


NOT_REFUSED = (
    "struct { const char *name; void *value; } options[] = {{\"id\", &p->id}, {p->full, &p->name}}; *(int *)options[0].value = 0; strcat(big, options[1].name); strcat(p->name, text);",
    "struct { char *at; int *id; } v = {p->name, &p->id}; *v.id = 0; strcat(v.at, text);", "struct person *who = &t->list[1], *back = (struct person *)((char *)&who->age - __builtin_offsetof(struct person, age)); strcat(back->name, text); add@(back->city, text);",
    "strcat((char *)p->cells, text);", "struct { char mark, more[4]; } m = {'x', \"\"}; strncat(p->name, &m.mark, 1);", "struct { int n; char data; } *old = malloc(20); old->data = 0; strcat(&old->data, text); strcat(p->name, text); free(old);",
    "char *(*f)(char *, const char *) = strcat; f(big, text);", "struct inner in = {\"ab\"}, *at = &in; strcpy((char *)at, text); strcat(p->name, text);", "strcat((char *)&p->name, text);", "strcat(&p->name[1], text);",
    "struct cell c = {&t->list[1]}; struct person *who = c.data; strcat(who->name, text); add@(who->city, text);", "static char *at; static struct item own; if (b) goto add; at = own.name; add: strcat(big, text); puts(at);",
    "struct node@ *m = malloc(sizeof *m + 8), *k = malloc(sizeof *k + 8); m->next = k; k->next = 0; k->text[0] = m->text[0] = 0; for (struct node@ *q = m; q; q = q->next) strcat(q->text, text); free(m); free(k);",
    "struct last { int n; char text[1]; } v[2] = {{1, \"\"}, {2, \"\"}}; v[1].text[0] = 0; strcat(p->name, text);", "many@(big, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, p->name, text);",
    "static struct item own; static char *at = own.name; switch (b) { case 1: strcat(at, text); default: puts(at); }", "memset((char *)p + __builtin_offsetof(struct item, name), 0, b); struct cursor c = {p->name}; strcat(c.at, text);",
)


@pytest.mark.parametrize("code", NOT_REFUSED)
def test_a_pointer_to_a_struct_beside_an_added_text_is_not_refused(tmp_path, code):
    assert isinstance(checked_text(tmp_path, _program([(code, 1, False)]), ()).text, str)


ONLY_WAY_IN_A_PROGRAM = (
    "struct cursor c = {p->name}; void (*f)(void *, const char *) = visited@; f(&c, text);", "void (*f)(int, char *, const char *) = second@; f(1, p->name, text);",
    "struct cursor c = {p->name}; char **to = &c.at; strcat(*to, text);", "struct cursor c; char **to = &c.at; *to = p->name; strcat(c.at, text);", "struct { char *l[2]; } c = {{p->full, p->name}}; char **to = c.l; strcat(to[1], text);",
    "struct { int n; struct { char *at; }; } c = {1, {p->name}}; strcat(c.at, text);", "struct cursor c; __atomic_store_n(&c.at, p->name, 0); strcat(c.at, text);",
    "void (*f)(const char *, ...) = more@; f(text, p->name);", "char *(*f)(const char *, int) = strchr; char *end = f(p->name, 0); strcat(end, text);", "char *(*f)(char *, const char *) = strcpy; strcat(f(p->name, \"ab\"), text);",
    "long (*f)(const char *, char **, int) = strtol; char *at; (void)f(p->name, &at, 10); strcat(at, text);", "union { char *at; long number; } u = {p->name}; strcat((char *)u.number, text);",
    "char *at = p->name; long number; memcpy(&number, &at, sizeof at); strcat((char *)number, text);", "struct cursor c = {big, p->name}; char **l = &c.at; strcat(l[1], text);", "struct { char *l[2], *other; } o = {{big, big}, p->name}; struct { char **l; } v = {o.l}; strcat(v.l[2], text);",
    "struct { struct cursor in; char *other; } o = {{big, big}, p->name}; struct cursor *q = &o.in; strcat(q[1].at, text);", "void *(*copy)(void *, const void *, size_t) = memcpy; char *kept, *at = p->name; copy(&kept, &at, sizeof at); strcat(kept, text);",
    "p->full[1] = 0; struct cursor a = {p->name, p->name + 4}, c = {p->full, p->full + 8}; strcat(c.at, \"x\"); while (a.at < a.end) a.at++; a.at = p->name; strcat(a.at, text);",
)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("code", ONLY_WAY_IN_A_PROGRAM)
def test_one_way_through_memory_is_enough(tmp_path, code):
    assert _wrongly_judged(tmp_path, _at_the_edge({code: 1})) == []


@pytest.mark.parametrize("code", ["c->at++;", "c->at += 2;", "static char own[9]; c->at = own;", "*c = (struct cursor){0, big};"])
def test_a_file_that_only_stores_or_moves_a_pointer_is_read_again_beside_an_array(tmp_path, code):
    flows = checked_text(tmp_path, f"struct cursor {{ char *end, *at; }}; char big[64]; void step(struct cursor *c) {{ {code} }}\n", ()).tells.array_flows
    assert concerns(flows, {TEXT}) and not concerns(flows, {DATA})


def test_only_an_array_inside_an_object_bounds_the_loop_over_a_text(tmp_path):
    code = "struct line { char text[8]; int used; }; struct cursor { char *at; }; char big[64], *puts_of(char *); void step(struct line *l, struct cursor *c) { c->at = l->text; puts_of(big); }\n"
    flows = checked_text(tmp_path, code, ()).tells.array_flows
    assert of_the_length(8) in flows and of_the_length(64) not in flows


TEXT, DATA = "member at", "member data"


def test_only_what_lies_on_a_way_from_an_array_through_memory_to_a_call_is_followed():
    stored = {flow(ARRAY, slot("set", 1)), flow(slot("set", 1), TEXT), flow(ARRAY, DATA), flow(ARRAY, slot("other", 0)), flow(slot("other", 0), MEMORY)}
    called = {flow(TEXT, slot("add", 0)), flow(slot("add", 0), CHECKED_CALL), flow(slot("add", 0), CHECKED_PLACE), flow(TEXT, slot("read", 0)), flow(slot("read", 0), CHECKED_PLACE)}
    assert followed_slots(stored) == followed_slots(called) == frozenset()
    assert followed_slots(stored | called) == {slot("set", 1), TEXT, from_memory(slot("add", 0))}
    assert followed_slots(stored | called | {flow(DATA, CHECKED_CALL)}) == {slot("set", 1), TEXT, DATA, from_memory(slot("add", 0))}
    lengths = {of_the_length(8), of_the_length(24)}
    assert followed_slots(stored | lengths) == frozenset() and longest_array(followed_slots(stored | called | lengths)) == 24
    [unknown_member] = ANYWHERE - {MEMORY}
    assert followed_slots({flow(ARRAY, unknown_member), flow(TEXT, CHECKED_CALL)}) == {unknown_member, TEXT}
    assert MEMORY in followed_slots(stored | called | {flow("struct a", SEEN_AS_BYTES), flow("struct b", SEEN_AS_BYTES)})
    assert concerns({of_the_length(8)}, {of_the_length(24)}) and not concerns({flow(TEXT, CHECKED_CALL)}, {of_the_length(24)})
    given = followed_slots(stored | called | {flow(ARRAY, slot("add", 0))})
    assert given == {slot("set", 1), TEXT, slot("add", 0), from_memory(slot("add", 0))}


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


NAMED_BY_TYPEOF = """#include "w.h"
#include <string.h>
static char *letters;
struct person { __typeof__(*letters) name[4], rows[2][4]; int age; };
struct cursor { __typeof__(letters) at; };
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct person person = {"", {"", ""}, 5};
    struct cursor cursor = {person.PLACE}, copies[2] = {cursor, cursor};
    __typeof__(*copies) moved[2] = {copies[1], copies[0]};
    letters = moved[0].at;
    strcat(moved[0].at, count > 3 && table != NULL ? "LONGEST" : "a");
    return (unsigned)person.age;
}
"""


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("place", ["name", "rows[0]"])
@pytest.mark.parametrize("longest, outcome", [("abc", Outcome.PASS), ("abcd", Outcome.FAIL)])
def test_an_array_whose_elements_a_typeof_names_is_known_as_an_array(tmp_path, place, longest, outcome):
    result = run_cbmc(layout_project(tmp_path, source=NAMED_BY_TYPEOF.replace("PLACE", place).replace("LONGEST", longest)))
    assert result.outcome is outcome, result.summary
    assert (OUTSIDE_THE_NAMED_ARRAY in {failure.description for failure in result.failures}) == (outcome is Outcome.FAIL)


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
