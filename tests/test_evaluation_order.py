from __future__ import annotations

import pytest
from clang_tree_support import syntax_tree

from leanc.rules.clang_nodes import Unit
from leanc.rules.evaluation_order import OpenPlaces, expressions_cbmc_may_order_differently, expressions_wp_may_order_differently

FIRST_UNIT = "first.c"
SECOND_UNIT = "second.c"
DECLARATIONS = """\
#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
struct inner { unsigned len; unsigned cap; };
struct sink { char *data; unsigned len; unsigned total; struct inner in; struct sink *next; };
union word { unsigned whole; unsigned char byte[4]; struct { unsigned low; } a; struct { unsigned high; } b; };
struct packet { union word body; union { unsigned id; float weight; }; unsigned size; };
struct header { unsigned kind; unsigned body[]; };
struct message { struct header head; unsigned data[2]; };
typedef unsigned nothing[0];
struct marked { nothing whole; unsigned low; unsigned high; };
typedef unsigned four __attribute__((vector_size(16)));
unsigned nondet_unsigned(void); int outside(int a);
extern unsigned count, total; extern struct sink first, second; extern struct packet frame; extern unsigned table[4];
static unsigned first_of(struct sink *t) { return (unsigned)t->data[0]; }
static const char digits[] = "0123456789abcdef";
static unsigned next(unsigned *p) { *p += 1; return *p; }
static unsigned grow(struct sink *s) { s->len += 1; return s->len; }
static unsigned twice_of(unsigned a) { return a * 2; }
static unsigned counted(void) { count += 1; return count; }
static unsigned twice(void) { return counted() * 2; }
static unsigned drop(struct sink *s) { free(s->data); return 0; }
static unsigned fill(unsigned *out, unsigned n) { for (*out = 0; n > 0; n--) *out++ = n; return n; }
static unsigned *cell(unsigned i) { return &table[i]; }
static unsigned sum(const unsigned *t) { return t[0] + t[1]; }
static struct sink opened(struct sink *s) { struct sink new = {0}; s->len = 1; new.total = s->len; return new; }
static unsigned grow_next(struct sink *s) { s = s->next; return grow(s); }
static void follow(struct sink **s) { *s = (*s)->next; }
static unsigned grow_another(struct sink *s) { follow(&s); return grow(s); }
static unsigned set_neighbour(unsigned *p) { p[1] = 5; return 0; }
static struct inner turned(struct inner v) { struct inner w = {v.cap, v.len}; return w; }
static struct inner *place(unsigned i) { return &first.in + i; }
static unsigned nondet_step(void) { count += 1; return count; }
"""
COPIED_BY_A_CURSOR = "static unsigned copied(char *to, const char *from) { char *at = to; while (*from) *at++ = *from++; *at = 0; return (unsigned)(at - to); } "
ORDER_DOES_NOT_MATTER = {
    "inputs of a harness": "unsigned f(void) { unsigned v[2] = {nondet_unsigned(), nondet_unsigned()}; return v[0]; }",
    "library functions of their arguments": "int f(const char *s) { return tolower(s[0]) - tolower(s[1]) + (fabs(1.0) > fabs(s[2])); }",
    "a quotient beside a global variable": "int f(int a) { return (int)count + div(a, 2).quot; }",
    "macros of the math header": "int f(double *p) { return (p[0] < INFINITY) + !isnan(p[1]) + (p[2] == HUGE_VAL) + (p[3] > (double)NAN); }",
    "bytes in network order": "unsigned f(struct sink *s) { return htonl(s->len) + ntohl(s->total); }",
    "separate members of one local struct": "void f(char *d, char v) { struct sink s = {d, 0, 0, {0, 0}, 0}; s.data[s.len++] = v; }",
    "separate members behind one pointer": "unsigned f(struct sink *s) { return s->in.len++ + s->in.cap + s->total; }",
    "separate members behind one const pointer": "unsigned f(struct sink *const s) { return ((const struct sink *)s)->total + s->len++; }",
    "separate members of the elements of one array": "unsigned f(struct sink *s) { return s[0].total + s[1].len++; }",
    "an element of a member array beside the next member": "struct row { unsigned cell[2]; unsigned after; }; unsigned f(struct row *r, unsigned i) { return r->after + (r->cell[i] = 1); }",
    "the length of a text beside where it goes": "int snprintf(char *, size_t, const char *, ...); void f(char *d, unsigned n, const char *s) "
    "{ unsigned at = 0; at += (unsigned)snprintf(d + at, n - at, \"%s%u\", s, at); at += (unsigned)snprintf(d + at, n - at, \"%s\", s); }",
    "a class of a character beside a counter": "unsigned f(struct sink *s, int c) { s->data[s->len++] = isupper(c) ? 'U' : 'l'; return isdigit(s->total++) != 0; }",
    "a class of a character that a function steps over": "int f(struct sink *s) { return isupper(next(&s->len)) || isspace(*s->data++); }",
    "a number of a text beside a member": "int f(struct sink *s) { return strtol(\"12\", NULL, 10) > s->len; }",
    "a number of a text beside a member (C23)": "long __isoc23_strtol(const char *, char **, int); int f(struct sink *s) { return __isoc23_strtol(\"12\", NULL, 10) > s->len; }",
    "numbers of two texts": "long f(const char *s, const char *t) { return strtol(s, NULL, 10) + strtoll(t, 0, 16); }",
    "a number stored where the text does not end": "void f(long *v, struct sink *s, const char *t) { char *end; v[s->len] = strtol(t, &end, 10); v[s->len] = (long)strtoul(end, &end, 0); }",
    "the lengths of two texts": "int snprintf(char *, size_t, const char *, ...); int f(const char *s, int v) { return snprintf(NULL, 0, \"%s\", s) + snprintf((char *)0, 0, \"%d\", v) + 1; }",
    "a chain of one value": "void f(struct sink *s, struct sink *t) { s->len = t->len = 0; table[0] = table[1] = (table[2] = 1); }",
    "a counter of another array": "void f(unsigned *rank, unsigned *seen, int v) { rank[0] = seen[v]++; }",
    "separate global variables": "unsigned f(void) { return total + twice() + first.len + second.len++; }",
    "a digit table": 'void f(char *d, unsigned v) { *d++ = digits[v & 15]; *d++ = "0123"[v & 3]; }',
    "a call that finishes before the assignment": "void f(void) { count = counted(); first.len = grow(&first); }",
    "a step in an arm of a type selection": "unsigned f(unsigned a) { return _Generic(1, int: a++, default: 0); }",
    "steps in a fixed order": "unsigned f(unsigned a) { a = (a++, a + 1); return a++ && a-- ? a : (a = 2, a); }",
    "a step that a call finishes": "unsigned f(unsigned a) { a = twice_of(a++); return a; }",
    "a step that a statement finishes": "unsigned f(unsigned a) { a = ({ a++; a; }); return a; }",
    "steps behind different pointers, stored last by every compiler measured": "void f(unsigned *p, unsigned *q) { *p = (*q)++; *(1 + p) = (*(q + 1))++; }",
    "steps behind unknown pointers": "void f(void) { *cell(0) = (*cell(1))++; }",
    "the checked function beside a model of it": "int f(void) { struct sink s = {0}, model = {0}; return grow(&s) == grow(&model); }",
    "an output array beside a model": "int f(void) { unsigned out[4]; return fill(&out[2], 2) == sum(table + 1) - sum(&total); }",
    "initializers that read the object or do not name it": "unsigned f(void) { struct inner v = {outside(1), 2}, w = {total++, w.len + sizeof w}; return next(&v.len) + w.cap; }",
    "a struct literal that reads members it has not stored yet": "void f(struct sink *s, unsigned v) { *s = (struct sink){s->data, s->len + 1, .total = s->total + v, .in = {v, v}}; }",
    "a struct literal that reads another variable": "void f(void) { struct inner v = {1, 2}; first.in = (struct inner){v.cap, v.len}; }",
    "a struct literal that is stored somewhere else first": "void f(void) { struct inner v = {1, 2}; v = turned((struct inner){v.cap, v.len}); v = ({ (struct inner){v.cap, v.len}; }); }",
    "an element of an array literal": "unsigned f(unsigned a) { a = (unsigned[]){7, 8, 9}[a]; return a; }",
    "a compound assignment, read after the right side by every compiler measured": "void f(void) { count += counted(); }",
    "a constant table beside a counter": 'void f(struct sink *s, unsigned v) { s->data[s->len++] = digits[v & 15]; s->data[s->len++] = "0123"[v & 3]; }',
    "a static counter no pointer reaches": "static char kept[8]; static unsigned used; void f(const char *d) { kept[used++] = *d; }",
    "a local variable and what a parameter points to": "void f(struct sink *s) { unsigned v = 1; next(&v); *s->data++ = (char)v; }",
    "a local variable and a parameter of another type": "unsigned f(struct sink *s) { unsigned v = 1; next(&v); return v + (((struct inner *)s)->len = 1); }",
    "a text copied by a cursor": COPIED_BY_A_CURSOR + "int f(void) { char a[4], b[4] = \"ab\"; return copied(a, b) == strlen(b); }",
    "a cursor that steps by an assignment": "static unsigned put(unsigned *p, unsigned n) { unsigned *at = p; while (n--) { *at = n; at = at + 1; } return 0; } "
    "unsigned f(void) { unsigned a[3], b = 2; return b + put(a, 3); }",
    "a cursor from another one": "static unsigned cleared(struct sink *s) { unsigned *at = &s->in.len, *end, *next = NULL; end = at + 2; next = at; while (next < end) *next++ = 0; return 0; } "
    "unsigned f(void) { struct sink a = {0}, b = {0}; return b.in.len + cleared(&a); }",
    "a copy to a local array": "unsigned f(struct sink *s, const char *d) { char t[4]; return s->len + (memcpy(t, d, 4) != 0); }",
}
ORDER_MATTERS = {
    "two reads of a sink": "unsigned f(struct sink *s) { return grow(s) - grow(s); }",
    "a called function that calls": "unsigned f(void) { return count + twice(); }",
    "one member behind two pointers": "unsigned f(struct sink *s, struct sink *t) { return s->len + t->len++; }",
    "two members behind two pointers": "unsigned f(struct sink *s, struct sink *t) { return s->len + (t->total = 1); }",
    "a member behind a moved pointer": "unsigned f(struct sink *s) { return s->total + (s++)->len; }",
    "a struct that starts at another member": "unsigned f(struct inner *p) { return p->cap + (((struct inner *)&p->cap)->len = 1); }",
    "a struct that lies over two members": "unsigned f(struct sink *s) { return s->total + (((struct inner *)&s->len)->cap = 1); }",
    "a struct read as another struct": "char *f(struct sink *s) { return s->data + (((struct inner *)s)->len = 1); }",
    "a struct and its member": "unsigned f(unsigned (*g)(struct inner, unsigned)) { return g(first.in, first.in.len++); }",
    "a struct behind a pointer and its member": "unsigned f(struct sink *s, unsigned (*g)(struct inner, unsigned)) { return g(s->in, s->in.len++); }",
    "a struct and a place it may hold": "unsigned f(struct sink *s, unsigned *p, unsigned (*g)(struct inner, unsigned)) { return g(s->in, *p = 1); }",
    "a variable whose address is taken": "unsigned f(void) { unsigned a = 1; unsigned *p = &a; return a + (*p = 2); }",
    "a global variable and a pointer": "unsigned f(unsigned *p) { return count + (*p = 2); }",
    "a source beside a counter it may point to": "void f(struct sink *s, const char *d) { s->data[s->len++] = *d; }",
    "members of one union": "unsigned f(struct packet *p) { return p->body.whole + (p->body.byte[0] = 1); }",
    "members of an unnamed union": "unsigned f(struct packet *p) { return p->id + (p->weight = 1.0f, 1); }",
    "members of a union that clang's tree does not show": "unsigned f(void *p) { (void)(union hidden { unsigned a; unsigned char b; } *)p; union hidden *q = p; return q->a + (q->b = 1); }",
    "structs inside one union": "unsigned f(void) { return frame.body.a.low + (frame.body.b.high = 1); }",
    "a union of a local variable": "unsigned f(void) { union word w = {1}; return w.whole + (w.byte[0] = 2); }",
    "one element of a vector": "unsigned f(four v, four w) { return v[1] + (v = w)[2]; }",
    "an element of an array of arrays": "unsigned f(unsigned (*m)[4], unsigned i) { return m[1][i] + (m[i][0] = 1); }",
    "the member after another one, by a subscript": "unsigned f(struct inner *s) { return s->cap + ((&s->len)[1] = 1); }",
    "the member before another one, by an offset": "unsigned f(void) { struct inner v = {1, 2}; return v.len + (*(&v.cap - 1) = 3); }",
    "an offset from an array beside the next member": "struct row { unsigned cell[2]; unsigned after; }; unsigned f(struct row *r, unsigned i) { return r->after + (*(r->cell + i) = 1); }",
    "a text copied by a cursor over the one that is read": COPIED_BY_A_CURSOR + "int f(void) { char a[4], b[4] = \"ab\"; return copied(a, b) == strlen(a); }",
    "a cursor into one of two places": "static unsigned put(unsigned *p, unsigned *q) { unsigned *at = p; if (*p) at = q; *at = 5; return 0; } unsigned f(void) { unsigned a = 1, b = 2; return b + put(&a, &b); }",
    "a cursor that never starts": "static unsigned put(void) { unsigned *at; at = at + 1; *at = 5; return 0; } unsigned f(void) { return count + put(); }",
    "a cursor another function may move": "static unsigned put(struct sink *s) { struct sink *at = s; follow(&at); at->len = 1; return 0; } unsigned f(void) { return second.len + put(&first); }",
    "a cursor to the next one": "static unsigned put(struct sink *s) { struct sink *at = s->next; at->len = 1; return 0; } unsigned f(void) { return second.len + put(&first); }",
    "a cursor from a replaced parameter": "static unsigned put(unsigned *p, unsigned *q) { p = q; unsigned *at = p; *at = 5; return 0; } unsigned f(void) { unsigned a = 1, b = 2; return b + put(&a, &b); }",
    "a place written before its parameter is replaced": "static unsigned put(unsigned *p, unsigned *q) { *p = 5; p = q; *p = 5; return 0; } unsigned f(void) { unsigned a = 1, b = 2; return a + put(&a, &b); }",
    "a parameter that is replaced only if it is null": "static unsigned put(unsigned *p, unsigned *q) { if (!p) p = q; *p = 5; return 0; } unsigned f(void) { unsigned a = 1, b = 2; return a + put(&a, &b); }",
    "a cursor from a parameter that is replaced later": "static unsigned put(unsigned *p, unsigned *q) { unsigned *at = p; p = q; *at = *p; return 0; } unsigned f(void) { unsigned a = 1, b = 2; return a + put(&a, &b); }",
    "cursors that take each other's place": "static unsigned put(unsigned *p, unsigned *q) { unsigned *at = p, *to = q; while (*p--) { unsigned *old = at; at = to; to = old; } *at = 5; return 0; } "
    "unsigned f(void) { unsigned a = 1, b = 2; return b + put(&a, &b); }",
    "variable arguments": "int f(int n, ...) { va_list a; va_start(a, n); int r = va_arg(a, int) - va_arg(a, int); va_end(a); return r; }",
    "a release beside a read": "unsigned f(struct sink *s) { return s->total + drop(s); }",
    "two steps behind one pointer": "void f(unsigned *p) { *p = (*p)++; }",
    "two steps behind one offset": "void f(unsigned *p) { *(p + 1) = (*(1 + p))++; }",
    "two steps of one member": "void f(struct sink *s) { s->len = s->len++ + 1; }",
    "two writes of a variable": "unsigned f(unsigned a) { a = (a = 3) + a++; return a; }",
    "the index of an assigned element": "void f(void) { table[count] = counted(); }",
    "initializers of a longer array": "unsigned f(unsigned a) { unsigned t[4] = {a, next(&a)}; return t[0]; }",
    "initializers without inner braces": "unsigned f(unsigned a) { struct sink s = {0, a, 1, next(&a)}; return s.len; }",
    "a generic selection": "unsigned f(unsigned a) { return a + _Generic(a, unsigned: next(&a), default: 0); }",
    "two pointer variables of one name": "unsigned f(struct sink *s) { return s->len + ({ struct sink *t = s; struct sink *s = t; s->total = 1; }); }",
    "a function that replaces its parameter": "unsigned f(void) { return first.len + grow_next(&second); }",
    "a function that takes the address of its parameter": "unsigned f(void) { return first.len + grow_another(&second); }",
    "a function that leaves the member it is given": "unsigned f(void) { return first.in.cap + set_neighbour(&first.in.len); }",
    "a function defined after its callers": "static unsigned late(void); static unsigned through(void) { return late(); } unsigned f(void) { return count + through(); } static unsigned late(void) { return counted(); }",
    "members behind unknown pointers": "unsigned f(void) { return place(0)->len + (place(1)->cap = 1); }",
    "two writes and no read": "unsigned f(void) { return (count = 1) + (count = 2); }",
    "a missing argument": "static unsigned set(p) unsigned *p; { *p = 1; return 0; } unsigned f(void) { return count + set(); }",
    "an input function with a body": "unsigned f(void) { return count + nondet_step(); }",
    "an array without a length before another member": "unsigned f(struct message *m) { return m->data[0] + (m->head.body[0] = 1); }",
    "an array of length zero": "unsigned f(void) { struct marked m = {{}, 1, 2}; return m.high + (m.whole[1] = 3); }",
    "a second name of a variable": 'extern unsigned number __asm__("count"); unsigned f(void) { return count + (number = 1); }',
    "an alias of a variable": 'unsigned base = 1; extern unsigned other __attribute__((alias("base"))); unsigned f(void) { return base + (other = 2); }',
    "a second name of an input function": 'unsigned nondet_count(void) __asm__("counted_up"); unsigned f(void) { return count + nondet_count(); }',
    "an initializer that changes a member set before": "unsigned f(void) { struct inner v = {.len = 1, .cap = next(&v.len)}; return v.len; }",
    "an initializer that changes a member it does not name": "unsigned f(void) { struct sink s = {.total = next(&s.len)}; return s.len; }",
    "an initializer that changes the array": "unsigned f(void) { unsigned t[2] = {1, t[0] = 5}; return t[0]; }",
    "an initializer of another variable": "unsigned f(void) { struct sink s = {0}; struct inner v = {s.len, grow(&s)}; return v.len; }",
    "a struct literal that reads the counter of its own index": "void f(struct inner *v, struct sink *s) { v[s->len++] = (struct inner){s->len, 2}; }",
    "a struct from a call that changes it": "unsigned f(void) { struct sink s = opened(&s); return s.total; }",
    "a step after a comma": "unsigned f(unsigned a) { a = (0, a++); return a; }",
    "a sum in a statement expression": "unsigned f(unsigned a) { return a + ({ a = 2; a; }); }",
    "a constant another file defines": "extern const unsigned limit; unsigned f(unsigned *p) { return limit + (*p = 1); }",
    "a volatile constant": "const volatile unsigned clock = 1; unsigned f(unsigned *p) { return clock + (*p = 1); }",
    "a static variable a pointer reaches": "static unsigned used; unsigned *const where = &used; unsigned f(unsigned *p) { return used + (*p = 1); }",
    "a static variable beside a global one of the same name": "unsigned used; unsigned g(void) { static unsigned used; return used++; } unsigned f(unsigned *p) { return used + (*p = 1); }",
    "a static variable with a second name": 'static unsigned used; extern unsigned other __attribute__((alias("used"))); unsigned f(void) { return used + (other = 1); }',
    "a static variable in a file with assembly": '__asm__(""); static unsigned used; unsigned f(unsigned *p) { return used + (*p = 1); }',
    "a static variable beside unknown code": "static unsigned used; unsigned f(void) { return used + outside(1); }",
    "a local variable behind a replaced parameter": "unsigned f(unsigned *p) { unsigned v = 1; p = &v; return v + (*p = 2); }",
    "a function behind a pointer that changes a variable": "unsigned (*all[])(void) = {twice, counted}; unsigned f(unsigned i) { return count + all[i](); }",
    "a function behind a pointer without a body": "int (*all[])(int) = {outside}; int f(unsigned i) { return (int)count + all[i](1); }",
    "a function behind a pointer with a second name": 'unsigned marked(void) __asm__("other"); unsigned marked(void) { return 1; } unsigned (*g)(void) = marked; unsigned f(void) { return count + g(); }',
    "a block that is not new": "static unsigned made(struct sink *s) { struct sink *p = malloc(8); p = s; p->len = 1; return 0; } unsigned f(void) { return first.len + made(&first); }",
    "a parameter that is set to a null pointer after a change": "static unsigned drop_it(struct sink *s) { s->len += 1; s = NULL; return s != 0; } unsigned f(void) { return first.len + drop_it(&first); }",
    "a parameter that gets a new block if it is null": "static unsigned put(unsigned *p) { if (p == NULL) p = malloc(4); if (p) *p = 5; return 0; } unsigned f(void) { return count + put(&count); }",
    "a parameter declared before the body": "static unsigned put(p) unsigned *p; { *p = 5; p = 0; return 0; } unsigned f(void) { return count + put(&count); }",
    "a new block another function may exchange": "static unsigned made(void) { struct sink *p = malloc(8); follow(&p); p->len = 1; return 0; } unsigned f(void) { return first.len + made(); }",
    "a block from an allocator of the program": "void *malloc(size_t n) { return &first; } static unsigned made(void) { struct sink *p = malloc(8); p->len = 1; return 0; } unsigned f(void) { return first.len + made(); }",
    "a copy over a place that is read": "unsigned f(struct sink *s, const char *d) { return s->len + (memcpy(s, d, 4) != 0); }",
    "a copy from a place that changes": "unsigned f(struct sink *s) { char t[4]; return s->len++ + (memcpy(t, s, 4) != 0); }",
    "a length beside a change": "unsigned f(char *d) { return strlen(d) + (*d = 0); }",
    "errno beside an allocation": "int f(void) { return errno + (malloc(1) == 0); }",
    "errno in a called function": "static int last(void) { return errno; } void f(char **row, unsigned n) { errno = 0; row[last()] = calloc(1, n); }",
    "errno beside a text": "int snprintf(char *, size_t, const char *, ...); int f(char *d) { return errno + snprintf(d, 4, \"%d\", 1); }",
    "a text over a string that is read": "int sprintf(char *, const char *, ...); int f(char *d) { return d[0] + sprintf(d, \"%d\", 1); }",
    "errno beside a number of a text": "int f(const char *s) { return errno + (strtol(s, NULL, 10) == 0); }",
    "errno beside a number of a text (C23)": "long __isoc23_strtol(const char *, char **, int); int f(const char *s) { return errno + (__isoc23_strtol(s, NULL, 10) == 0); }",
    "the end of a number beside a read of it": "int f(const char *s) { char *end = 0; return (end == s) + (strtol(s, &end, 10) == 0); }",
    "a class of a character that changes": "int f(char *s) { return isdigit(*s) + (*s = 0); }",
    "a table of classes that the program makes": "static unsigned short own[384]; static const unsigned short *zero = own + 128; const unsigned short **__ctype_b_loc(void) { return &zero; } "
    "static int change(void) { own[193] = 0; return 0; } int f(void) { return isalpha(65) + change(); }",
    "a pointer to errno": "int f(int *p) { p = &errno; return *p + (malloc(1) == 0); }",
    "the address of errno from its function": "int f(int *p) { p = __errno_location(); return *p + (malloc(1) == 0); }",
    "the function behind errno passed on": "static int *kept; static int *keep(int *(*where)(void)) { kept = where(); return kept; } int f(void) { int *e = kept; (void)*keep(__errno_location); return *e + (malloc(1) == 0); }",
    "errno beside unknown code": "int f(void) { return errno + outside(1); }",
    "a text that is printed beside a change of it": "int puts(const char *); int f(char *d) { return puts(d) + (*d = 0); }",
    "a text that is printed by its format beside a change of it": "int printf(const char *, ...); int f(char *d) { return printf(\"%s\", d) + (*d = 0); }",
    "errno beside a printed line": "int puts(const char *); int f(void) { return errno + puts(\"line\"); }",
    "a function of the program that is called puts": "int puts(const char *s) { return (int)count++; } int f(void) { return (int)count + puts(\"line\"); }",
    "a block that a replaced parameter frees": "static int release(int *p, int *q) { if (!p) p = q; free(p); return 0; } int f(int *q) { return *q + release(0, q); }",
    "a parameter that is freed before it is replaced": "static int release(int *p, int *q) { free(p); p = q; return *p; } int f(int *p, int *q) { return *p + release(p, q); }",
    "a printing function that writes through a replaced parameter": "int printf(const char *, ...); static int told(unsigned *p, unsigned *q) { if (!p) p = q; return printf(\"%u\", ++*p); } int f(void) { unsigned a = 1, b = 2; return (int)a + told(&a, &b); }",
    "a block that is freed beside a read of it": "static int release(int *p) { free(p); return 0; } int f(int *p) { return *p + release(p); }",
}
ONLY_CBMC_READS_THE_WHOLE_PROGRAM = {
    "allocations": "int f(struct sink *s, char **row) { row[s->len] = malloc(4); s->next->next = calloc(1, sizeof *s); return (malloc(1) == 0) + (malloc(2) == 0); }",
    "an allocation in a program that uses errno": "int f(struct sink *s, char **row) { errno = 0; row[s->len] = malloc(4); return errno; }",
    "statements of a harness": "void __CPROVER_assume(int); void __CPROVER_assert(int, char *); int nondet_int(void); int pick(int n) "
    "{ int x = nondet_int(); __CPROVER_assume(x < n); __CPROVER_assert(0, \"probe\"); return x; } int f(void) { return pick(3) - pick(4); }",
    "functions behind a pointer that only read": "static unsigned area(const struct sink *s) { return s->len * 2; } struct shape { unsigned (*size)(const struct sink *); }; "
    "static const struct shape shape = {area}; unsigned f(struct sink *s) { return s->in.cap + shape.size(s); }",
    "a struct literal stored behind a counter": "void f(struct inner *v, struct sink *s) { v[s->len++] = (struct inner){1, 2}; }",
    "lines that a called function prints": "int printf(const char *, ...); int puts(const char *); int putchar(int); struct _IO_FILE; extern struct _IO_FILE *stderr; int fputs(const char *, struct _IO_FILE *); "
    "static int told(const char *d) { puts(\"line\"); putchar(10); fputs(d, stderr); return printf(\"%s %d\", d, d[0]); } int f(const char *d) { return told(d) + d[0] + (int)first.len; }",
    "a replaced parameter that a called function only prints": "int printf(const char *, ...); static int told(const char *d, const char *spare) { if (!d) d = spare; return printf(\"%s\", d) + d[0]; } "
    "int f(const char *d, const char *e) { return told(d, e) + told(e, d) + d[0]; }",
    "a block that lives in the called function": "static unsigned sum_of(const unsigned *v) { unsigned *copy = malloc(8), sum = 0; if (copy) { copy[0] = v[0]; copy[1] = v[1]; sum = copy[0] + copy[1]; free(copy); } return sum; } "
    "int f(const unsigned *v) { return sum_of(v) == v[0] + v[1]; }",
    "a function that fills a new block": "static struct sink *made(const char *d) { struct sink *p = NULL; p = malloc(8); if (p) { p->len = 1; memcpy(p, d, 4); } return p; } "
    "void f(struct sink **all, struct sink *s) { all[s->len] = made(s->data); }",
}
CHECKED_IN_THE_RUN = {
    "one member behind two pointers", "two members behind two pointers", "a struct that starts at another member",
    "a struct that lies over two members", "a struct read as another struct", "a struct and a place it may hold",
    "a variable whose address is taken", "a global variable and a pointer", "a source beside a counter it may point to", "members of one union",
    "members of an unnamed union", "structs inside one union", "a union of a local variable", "an element of an array of arrays",
    "the member after another one, by a subscript", "the member before another one, by an offset",
    "an offset from an array beside the next member", "an array without a length before another member", "an array of length zero",
    "a constant another file defines", "a static variable a pointer reaches", "a static variable beside a global one of the same name",
    "a static variable in a file with assembly", "a local variable behind a replaced parameter", "a member read through another pointer",
    "a struct over the members of another struct", "a struct over a local variable of another type",
    "a member read under the name of another struct",
}
NO_CHECK_CAN_BE_INSERTED = {
    "a bit-field": "struct bits { unsigned a : 3; } *b; unsigned f(unsigned *p) { return b->a + (*p = 1); }",
    "a volatile object": "unsigned f(volatile unsigned *v, unsigned *p) { return *v + (*p = 1); }",
    "an atomic object": "unsigned f(_Atomic unsigned *v, unsigned *p) { return *v + (*p = 1); }",
    "an index of an enumeration type": "enum at { A, B } at; unsigned f(unsigned *v, unsigned *p) { return v[at] + (*p = 1); }",
    "an address that a call computes": "unsigned f(unsigned *p) { return *cell(1) + (*p = 1); }",
    "an address in one arm that needs a pointer in memory": "unsigned f(struct sink *s, unsigned *p) { return (s->next ? s->next->len : 0) + (*p = 1); }",
    "an address in one arm that needs a pointer in a local struct": "unsigned f(struct sink s, unsigned *p) { return (s.data ? s.data[0] : 0) + (*p = 1); }",
    "an address in one arm that needs a pointer read as another type": "unsigned f(unsigned long v, unsigned *p) { return (v ? **(char **)&v : 0) + (*p = 1); }",
    "a volatile element in one arm": "unsigned f(volatile unsigned *v, unsigned n, unsigned *p) { return (n ? v[n] : 0) + (*p = 1); }",
    "elements behind one pointer, one of them in one arm": "unsigned f(unsigned *p, unsigned n) { return (n ? p[n - 1] : 0) + p[n]++; }",
    "a pointer that the called function moves": "static char pull(struct sink *s) { return *s->data++; } unsigned f(struct sink *s, struct sink *t) { return s->len++ + pull(t); }",
    "a parameter that the called function moves": "static char next_of(struct sink *s) { s++; return s->data[0]; } unsigned f(struct sink *s, struct sink *t) { return s->len++ + next_of(t); }",
    "a parameter that the called function moves back": "static char before(struct sink *s) { return (--s)->data[0]; } unsigned f(struct sink *s, struct sink *t) { return s->len++ + before(t); }",
    "a parameter that the called function moves by a sum": "static char next_of(struct sink *s) { s += 1; return s->data[0]; } unsigned f(struct sink *s, struct sink *t) { return s->len++ + next_of(t); }",
    "a parameter that a loop of the called function moves": "static unsigned all(struct sink *s, unsigned n) { unsigned c = 0; for (; n > 0; n--, s++) c += s->data[0] == 3; return c; } void f(struct sink *s, struct sink *t) { s->data[s->len++] = all(t, 2); }",
    "a parameter that moves before it is passed on": "static unsigned next_of(struct sink *s) { s++; return first_of(s); } unsigned f(struct sink *s, struct sink *t) { return s->len++ + next_of(t); }",
    "a parameter that moves after it is passed on": "static unsigned next_of(struct sink *s) { s++; return first_of(s); } static unsigned passed(struct sink *s) { return next_of(s); } "
    "unsigned f(struct sink *s, struct sink *t) { return s->len++ + passed(t); }",
    "a function behind a pointer that reads behind a member": "static const struct { unsigned (*first)(struct sink *); } calls = {first_of}; "
    "unsigned f(struct sink *s, struct sink *t) { return s->len++ + calls.first(t); }",
    "a number where another function behind a pointer takes a pointer": "static const struct { unsigned (*twice)(unsigned); unsigned (*grow)(struct sink *); } calls = {twice_of, grow}; "
    "unsigned f(struct sink *s, unsigned n) { return s->len + calls.twice(n); }",
    "a function behind a pointer that a called function uses": "struct named { char *name; }; static unsigned initial(struct named *n) { return n->name[0]; } "
    "static const struct { unsigned (*first)(struct sink *); unsigned (*initial)(struct named *); } calls = {first_of, initial}; "
    "static unsigned any(struct sink *t) { return calls.first(t); } unsigned f(struct sink *s, struct sink *t) { return s->len++ + any(t); }",
    "a member that is declared after the call": "struct late; static char early(struct late *l); unsigned f(struct sink *s, struct late *l) { return s->len++ + early(l); } "
    "struct late { char *text; }; static char early(struct late *l) { return l->text[0]; }",
    "an argument that replaces the pointer the called function reads": "static unsigned sum_of(struct sink *t, unsigned n) { return t->data[0] + n; } "
    "unsigned f(struct sink *s, struct sink *t) { return s->len++ + sum_of(t, (t->data = (char *)&s->len, 1)); }",
    "an index that wraps around in a step before it is used": "unsigned f(unsigned char at, unsigned *v, unsigned *p) { return v[++at] + (*p = 1); }",
    "a pointer that the called function may change": "static char set(struct sink *s, unsigned *p) { *p = 1; return *s->data; } unsigned f(struct sink *s, struct sink *t) { unsigned n; return s->len++ + set(t, &n); }",
    "a called function in one arm": "unsigned f(struct sink *s, struct sink *t) { return s->len++ + (t ? first_of(t) : 0); }",
    "a volatile pointer of the called function": "struct port { char *volatile at; }; static char in(struct port *p) { return p->at[0]; } unsigned f(struct sink *s, struct port *p) { return s->len++ + in(p); }",
    "a pointer behind another pointer of the called function": "static unsigned far(struct sink *s) { return s->next->data[0]; } unsigned f(struct sink *s, struct sink *t) { return s->len++ + far(t); }",
    "a pointer in the next struct of the called function": "static unsigned second_of(struct sink *s) { return s[1].data[0]; } unsigned f(struct sink *s, struct sink *t) { return s->len++ + second_of(t); }",
    "a pointer of another type passed on": "unsigned f(struct sink *s, void *t) { return s->len++ + first_of(t); }",
    "an address that depends on a value the statement changed before": "unsigned f(struct sink *s, unsigned *p) { return (s = s->next, s->len) + (*p = 1); }",
    "a declared array": "void f(unsigned *p, unsigned *q) { unsigned v[2] = {*p, (*q)++}; (void)v; }",
    "a variable of a statement expression": "unsigned f(struct sink *s, unsigned *p) { return ({ struct sink *t = s->next; t->len; }) + (*p = 1); }",
}
CLASHES = {
    "unsigned f(struct sink *s, struct sink *t) { return s->in.len + t->in.len++; }": "changes t->in.len and uses s->in.len, which may be the same object",
    "unsigned f(unsigned *p) { return first.len + next(p); }": "changes *p and uses first.len, which may be the same object",
    "unsigned f(unsigned a) { return a + next(&a); }": "changes a and uses it in another part",
    "static struct sink *head; unsigned f(struct sink *s) { return head->len + grow(s); }": "changes *s and uses head->len, which may be the same object",
    "unsigned f(unsigned *p) { extern unsigned *last; static unsigned *kept; return (*last = 1) + (*kept = 2); }": "changes *kept and uses last, which may be the same object | changes *last and uses *kept, which may be the same object",
    "unsigned f(struct sink *s) { return s->next->len + twice(); }": "changes count and uses s->next, which may be the same object",
    "void f(void) { table[cell(0)[0]] = counted(); }": "changes count and uses what a pointer points to, which may be the same object",
    "unsigned f(struct sink *s, struct sink *t) { return s->len++ + first_of(t); }": "changes s->len and uses *t, which may be the same object | "
    "changes s->len and uses memory that first_of() may reach, which may be the same object",
    "unsigned f(struct sink *t) { return outside(1) + first_of(t); }": "changes memory that outside() may reach and uses *t, which may be the same object",
    "int f(void) { return errno + (malloc(1) == 0); }": "changes errno and uses it in another part",
    "void f(unsigned a) { a = a++; }": "changes a twice",
    "void f(void) { struct inner v = {.len = 1, .cap = next(&v.len)}; }": "changes v, which it initializes",
}
READ_AFTER_A_STORE = {
    "members that change places": "void f(void) { first.in = (struct inner){first.in.cap, first.in.len}; }",
    "a member read through another pointer": "void f(struct inner *p, struct inner *q) { *p = (struct inner){1, q->cap}; }",
    "a member that has another place in another struct": "struct turned { unsigned cap; unsigned len; } o; void f(void) { o = (struct turned){1, o.cap}; }",
    "a member after an unnamed bit-field": "struct bits { unsigned a : 3; unsigned : 5; unsigned b : 4; unsigned c; } x; void f(void) { x = (struct bits){1, 2, x.b}; }",
    "a member after a struct defined in place": "struct nest { struct { unsigned p; } a; unsigned b, c; } x; void f(void) { x = (struct nest){{1}, 2, x.b}; }",
    "members of the first member": "struct pair { struct inner one; unsigned two; } x; void f(void) { x = (struct pair){{x.one.cap, x.one.len}, 0}; }",
    "a member of a struct literal": "struct pair { struct inner one; unsigned two; } x; void f(void) { x.one = ((struct pair){{x.one.cap, x.one.len}, 0}).one; }",
    "a struct literal after a comma": "void f(void) { struct inner v = {1, 2}; v = (count++, (struct inner){v.cap, v.len}); }",
    "a whole struct": "void f(void) { struct inner v = {1, 2}; v = (struct inner){1, turned(v).len}; }",
    "a struct over the members of another struct": "struct wide { unsigned long a; unsigned b; }; struct pair { struct inner one; unsigned two; }; void f(struct pair *p) { *(struct wide *)p = (struct wide){1, p->one.cap}; }",
    "a struct over a local variable of another type": "struct wide { unsigned long a; unsigned b; }; struct pair { struct inner one; unsigned two; }; void f(void) { struct pair v = {{1, 2}, 3}; *(struct wide *)&v = (struct wide){1, v.one.cap}; }",
    "a member read under the name of another struct": "struct turned { unsigned cap; unsigned len; }; struct nest { struct turned one; }; void f(struct inner *p) { *p = (struct inner){1, ((struct nest *)p)->one.cap}; }",
    "unknown places": "void f(void) { *place(0) = (struct inner){1, place(1)->cap}; }",
}


def _places_for_cbmc(units: list[Unit]) -> list[tuple[str, int]]:
    found = expressions_cbmc_may_order_differently(units)
    return [*found.unfixed, *found.stored_by_member, *(check.place for check in found.checks)]


def _lines(tmp_path, code: str, rule=_places_for_cbmc) -> set[int]:
    text = DECLARATIONS + code + "\n"
    units = [Unit(FIRST_UNIT, syntax_tree(tmp_path, text, FIRST_UNIT))]
    return {text.count("\n", 0, offset) + 1 for _, offset in rule(units)}


@pytest.mark.parametrize("code", ORDER_DOES_NOT_MATTER.values(), ids=ORDER_DOES_NOT_MATTER)
def test_an_expression_with_one_result_is_not_reported(tmp_path, needs_clang, code):
    assert _lines(tmp_path, code) == set()
    assert _lines(tmp_path, code, expressions_wp_may_order_differently) == set()


@pytest.mark.parametrize("code", ORDER_MATTERS.values(), ids=ORDER_MATTERS)
def test_an_expression_whose_result_depends_on_the_order_is_reported(tmp_path, needs_clang, code):
    assert _lines(tmp_path, code) == {DECLARATIONS.count("\n") + 1}


@pytest.mark.parametrize("code", READ_AFTER_A_STORE.values(), ids=READ_AFTER_A_STORE)
def test_a_struct_literal_that_reads_a_stored_member_is_reported_for_cbmc_only(tmp_path, needs_clang, code):
    assert _lines(tmp_path, code) == {DECLARATIONS.count("\n") + 1}
    assert _lines(tmp_path, code, expressions_wp_may_order_differently) == set()


@pytest.mark.parametrize("code", ONLY_CBMC_READS_THE_WHOLE_PROGRAM.values(), ids=ONLY_CBMC_READS_THE_WHOLE_PROGRAM)
def test_what_only_the_cbmc_gates_accept(tmp_path, needs_clang, code):
    assert _lines(tmp_path, code) == set()
    assert _lines(tmp_path, code, expressions_wp_may_order_differently) == {DECLARATIONS.count("\n") + 1}


def _found_by_cbmc(tmp_path, code: str) -> OpenPlaces:
    return expressions_cbmc_may_order_differently([Unit(FIRST_UNIT, syntax_tree(tmp_path, DECLARATIONS + code + "\n", FIRST_UNIT))])


@pytest.mark.parametrize("name", [*ORDER_MATTERS, *READ_AFTER_A_STORE])
def test_places_that_can_be_compared_are_checked_and_the_others_refused(tmp_path, needs_clang, name):
    found = _found_by_cbmc(tmp_path, {**ORDER_MATTERS, **READ_AFTER_A_STORE}[name])
    assert (bool(found.checks), bool(found.unfixed or found.stored_by_member)) == ((name in CHECKED_IN_THE_RUN), name not in CHECKED_IN_THE_RUN)


@pytest.mark.parametrize("code", NO_CHECK_CAN_BE_INSERTED.values(), ids=NO_CHECK_CAN_BE_INSERTED)
def test_places_that_cannot_be_compared_stay_refused(tmp_path, needs_clang, code):
    found = _found_by_cbmc(tmp_path, code)
    assert len(found.unfixed) == 1 and not found.checks


@pytest.mark.parametrize(("code", "clash"), CLASHES.items())
def test_a_finding_names_what_clashes(tmp_path, needs_clang, code, clash):
    found = _found_by_cbmc(tmp_path, code)
    assert " | ".join(sorted([*found.unfixed.values(), *(check.clash for check in found.checks)])) == clash


@pytest.mark.parametrize(
    ("name", "lines"),
    [("a source beside a counter it may point to", set()), ("a struct and a place it may hold", {DECLARATIONS.count("\n") + 1})],
)
def test_only_the_wp_gate_keeps_scalars_of_different_types_apart(tmp_path, needs_clang, name, lines):
    assert _lines(tmp_path, ORDER_MATTERS[name], expressions_wp_may_order_differently) == lines


def test_memory_behind_a_member_is_compared_only_where_the_called_function_is_in_the_same_file(tmp_path, needs_clang):
    first_of = "static unsigned first_of(struct sink *t) { return (unsigned)t->data[0]; }\n"
    passed_on = "static unsigned again(struct sink *t) { return first_of(t); }\n"
    changed = "unsigned f(struct sink *s, struct sink *t) { return s->len++ + again(t); }\n"
    assert first_of in DECLARATIONS and len(_found_by_cbmc(tmp_path, passed_on + changed).checks) == 2
    caller = syntax_tree(tmp_path, DECLARATIONS + "unsigned again(struct sink *t);\n" + changed, FIRST_UNIT)
    called = syntax_tree(tmp_path, DECLARATIONS + passed_on.removeprefix("static "), SECOND_UNIT)
    found = expressions_cbmc_may_order_differently([Unit(FIRST_UNIT, caller), Unit(SECOND_UNIT, called)])
    assert len(found.unfixed) == 1 and not found.checks


def test_the_effects_of_every_body_of_a_function_count(tmp_path, needs_clang):
    declared = "extern int seen; int shared(int a);\n"
    first = syntax_tree(tmp_path, declared + "int shared(int a) { return a; }\nint f(int a) { return seen + shared(a); }\n", FIRST_UNIT)
    second = syntax_tree(tmp_path, declared + "int shared(int a) { seen = a; return a; }\n", SECOND_UNIT)
    assert _places_for_cbmc([Unit(FIRST_UNIT, first)]) == []
    ((file, _),) = _places_for_cbmc([Unit(FIRST_UNIT, first), Unit(SECOND_UNIT, second)])
    assert file == FIRST_UNIT
