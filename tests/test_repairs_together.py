from __future__ import annotations

import re
from pathlib import Path

import pytest
from call_shapes_support import HEAD, compared_for_any_argument, converted, failed_checks, named, one_of, results_of_the_build
from check_agreement_support import checked_text, whole_program, with_order_checks
from enum_operand_support import SOURCE

from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.library_models import hidden_place_model, known_object_model
from leanc.rules.inserted_checks import (
    BEHIND_THE_OBJECT, MISSING_RETURN, NO_TRUTH_VALUE, OTHER_ARGUMENT, OUT_OF_RANGE, OUTSIDE_THE_ARRAY, OUTSIDE_THE_NAMED_ARRAY, REPORTED_FAILURE,
    WRITES_TO_A_LITERAL,
)
from leanc.rules.pointer_stores import LostStore

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

ARGUMENTS, COPIES_OF_A_TEXT, PARTS, WRONG_PARTS = range(4), ("strcpy", "strcat"), 7, 4
NULL_CALL, DEAD_OBJECT = "dereference failure: pointer NULL", "dereference failure: dead object"
EVERY_TEXT = pytest.mark.parametrize("kind", [PointerChecks.NONE.name, PointerChecks.COPIED_POINTERS.name, "exact stores and copied pointers"])
FUNCTION_RE = re.compile(r"\b(f_\w+)\(")
TYPES = """typedef unsigned long size_t;
char *strcpy(char *, const char *); char *strcat(char *, const char *); size_t strlen(const char *);
void *malloc(size_t); void *calloc(size_t, size_t); void free(void *); void exit(int) __attribute__((noreturn));
typedef int (*step)(int);
union cell { unsigned char bytes[4]; unsigned word; };
struct bits { unsigned low : 4, high : 4; signed char small; };
struct message { int kind; union { int parts[2]; char text[8]; long whole; struct bits bits; } as; };
struct names { char first[4], last[4]; };
extern const union cell cells[];
extern const struct message messages[];
extern const step steps[];
extern const float shares[];
static int one(int x) { return x + 1; }
static int two(int x) { return x * 2; }
static union cell cell_of(unsigned word) { union cell made = {.word = word}; return made; }
"""
COMPLETED = """const union cell cells[] = {{{1, 2, 3, 4}}, {.word = 0x01020304u}, {{9}}, {.bytes = {7, 7}}};
const struct message messages[] = {{1, {{5, 6}}}, {2, {.text = "abc"}}, {3, {.bits = {3, 4, -5}}}, {4, {.whole = 1L << 33}}};
const step steps[] = {one, two, one, two};
const float shares[] = {1.0f / 3.0f, 2.0f / 3.0f, 5.0f, 7.0f / 9.0f};
"""
SHAPES = {
    "table_in_a_union": (
        "static const union { step by[2]; long raw[2]; } F_t = {{one, two}};\n"
        "int F(int n) { return F_t.by[n & 1](n) + F_t.by[1](5); }"
    ),
    "table_in_a_struct_in_a_union": (
        "static const struct { int k; union { step call; char text[8]; } as; } F_t[2] = {{1, {two}}, {2, {.text = \"xy\"}}};\n"
        "int F(int n) { return n & 1 ? F_t[1].as.text[n >> 1] : F_t[0].as.call(n); }"
    ),
    "table_completed_later": "int F(int n) { return steps[n](n) * 100 + cells[n].bytes[1] * 10 + messages[n].kind; }",
    "union_completed_later": (
        "int F(int n) { union cell c = cells[n]; c.bytes[n & 1] ^= 5; return (int)c.word + (cells[n].bytes[3] - cells[0].bytes[n]); }"
    ),
    "message_completed_later": (
        "int F(int n) { struct message m = messages[n]; m.as.parts[1] += 1; "
        "return (int)(m.as.whole >> 32) * 10 + m.as.text[1] + messages[2].as.bits.high; }"
    ),
    "difference_of_two_calls": (
        "static const char *F_skip(const char *s, int n) { return n ? F_skip(s + 1, n - 1) : s; }\n"
        "int F(int n) { const char *t = \"abcdef\"; return (int)(F_skip(t, n) - F_skip(t, 3)) * 10 + (int)(F_skip(t, 3) - t); }"
    ),
    "difference_in_an_arm": (
        "static int F_d(const int *p, const int *q, int n) { return n ? (int)(p - q) * 3 + F_d(p + 1, q, n - 1) + F_d(p, q + 1, 0) : "
        "(int)(q - p); }\n"
        "int F(int n) { int t[8] = {0}; return F_d(t + 1, t + 3, n); }"
    ),
    "quotient_in_an_arm": (
        "static float F_q(int n) { return n ? F_q(n - 1) / 3.0f + F_q(0) : shares[0]; }\n"
        "int F(int n) { return (int)(F_q(n) * 1000.0f); }"
    ),
    "quotient_of_two_calls": (
        "static float F_q(int n) { return n < 1 ? 1.0f : F_q(n - 1) + 2.0f; }\n"
        "int F(int n) { float f = 7.0f; f /= F_q(n) / F_q(1); return (int)(f * 1000.0f); }"
    ),
    "steps_beside_a_call": (
        "static int F_s(signed char c, int n) { int r = n ? (c++, F_s(c, n - 1)) : 0; r += n > 1 ? F_s(c--, 0) : c; return r * 3 + c; }\n"
        "int F(int n) { return F_s(126, n); }"
    ),
    "a_copied_message": (
        "static int F_c(struct message m, float by) { int *kept = m.as.parts; m.as.bits.low = (unsigned)(by / 3.0f); m.as.bits.small++; "
        "kept[1] += by; return kept[1] * 100 + m.as.bits.low; }\n"
        "int F(int n) { struct message m = {1, {{0, n}}}; return F_c(m, (float)n * 3.0f) + m.as.parts[1]; }"
    ),
    "a_copied_message_of_a_held_call": (
        "static int F_c(struct message m, int n) { struct message *at = &m; at->as.text[n]++; int r = n ? F_c(m, n - 1) : 0; "
        "return m.as.text[n] + r + at->kind * m.kind; }\n"
        "static int (*const F_t[1])(struct message, int) = {F_c};\n"
        "int F(int n) { return F_t[n >> 2](messages[1], n); }"
    ),
    "a_moved_union": (
        "static int F_m(int n) { int r = 0; if (n == 0) goto end; union cell c = {{(unsigned char)n, 2}}; r = F_m(n - 1); r += F_m(0); "
        "c.bytes[1] += (float)(r & 63) / 4.0f; r += c.word & 255; end: return r + 1; }\n"
        "int F(int n) { return F_m(n); }"
    ),
    "a_moved_message_and_pointer": (
        "static int F_m(int n) { int r = 1; switch (n) { case 0: break; case 1: r = 2; default:; struct message m = {n, {{n, 7}}}, *at = &m; "
        "int *p = at->as.parts + 1, *q = &m.as.parts[0];\n"
        "r += F_m(n - 1); r += F_m(0); at->as.parts[n & 1]--; r += (int)(q - p) * m.as.parts[0] + at->kind; } return r; }\n"
        "int F(int n) { return F_m(n); }"
    ),
    "a_moved_quotient": (
        "static int F_m(int n, float by) { int r = 0; if (n < 1) goto end; float share = 1.0f / 3.0f, less = by / 3.0f; signed char s = 127; "
        "r = F_m(n - 1, by) + F_m(0, share); s++;\n"
        "r += less * 30.0f; r += (int)(share * 9.0f) + s; end: return r; }\n"
        "int F(int n) { return F_m(n, 2.0f); }"
    ),
    "a_moved_table_of_messages": (
        "static int F_m(int n) { int r = 0; if (n < 1) goto end; struct message list[2] = {messages[n], {1, {{2, 3}}}}; "
        "__typeof__(cells[0]) own = cells[n]; r = F_m(n - 1); r += F_m(0);\n"
        "list[1].as.parts[n & 1] += r; r += list[1].as.parts[0] * 10 + list[1].as.parts[1] + list[0].as.text[0] + own.bytes[0]; end: return r; "
        "}\n"
        "int F(int n) { return F_m(n); }"
    ),
    "a_text_moved_in_a_moved_struct": (
        "static int F_m(int n) { int r = 0; if (!n) goto end; struct names p = {\"ab\", \"\"}; p.first[0] += (char)n; r = F_m(n - 1) + F_m(0); "
        "strcpy(p.last, p.first); r += p.last[0] + (int)strlen(p.last);\n"
        "end: return r; }\n"
        "int F(int n) { return F_m(n); }"
    ),
    "a_text_in_a_union": (
        "int F(int n) { union { struct names pair; char both[8]; long id; } u = {{\"a\", \"b\"}}; u.pair.first[0] += (char)n; "
        "strcpy(u.pair.last, u.pair.first); strcat(u.pair.last, \"z\");\n"
        "return u.both[4] * 100 + u.both[5] + (int)(u.id >> 32 & 255); }"
    ),
    "a_loop_whose_condition_calls": (
        "static const char *F_n(const char *s, int n) { const char *at = s; do at++; while (n > 1 && at - s < 1 + (F_n(at, 0) - at)); "
        "return at; }\n"
        "int F(int n) { const char *t = \"abcdefgh\"; return (int)(t - F_n(t, n)); }"
    ),
    "a_loop_whose_step_calls": (
        "static int F_n(int n) { int r = 1; for (signed char i = 0; i < n; r += F_n(0), i++) r += (float)i * 0.5f; return r; }\n"
        "int F(int n) { return F_n(n); }"
    ),
    "an_update_by_a_call": (
        "static int F_n(int n) { struct bits b = {1, 2, 3}; if (n) { float part = (float)F_n(n - 1); b.high = 1; b.low += part / 4.0f; "
        "b.small *= 1.5f; b.small += F_n(0) / 2.0f; } return b.low + b.high * 4 + b.small; }\n"
        "int F(int n) { return F_n(n); }"
    ),
    "a_literal_of_a_union": (
        "static int F_n(union cell c, int n) { c.bytes[0]++; "
        "return n ? F_n((union cell){.word = c.word * 2}, n - 1) + F_n(cell_of(1), 0) : (int)c.word; }\n"
        "int F(int n) { return F_n((union cell){{(unsigned char)n, 1}}, n); }"
    ),
    "a_static_union": (
        "static const int F_two = 2; static union { int parts[2]; float level; } F_u = {{F_two, 1}}; static const float F_less = 5.0f / 9.0f;\n"
        "int F(int n) { F_u.parts[n & 1] = n; F_u.parts[0] += F_less * 9.0f; return F_u.parts[0] * 10 + F_u.parts[1]; }"
    ),
    "cells_of_a_variable_length": (
        "int F(int n) { const int room = n + 1; union cell list[room]; struct message notes[room]; for (int i = 0; i < room; "
        "i++) { list[i] = cells[i]; notes[i] = messages[i]; }\n"
        "list[n].bytes[n & 1] ^= 1; notes[n].as.parts[0]++; const union cell *end = list + n; "
        "return (int)(list - end) * 1000 + list[n].bytes[0] + notes[n].as.text[0]; }"
    ),
    "a_tree_of_messages": (
        "struct F_tree { union { long number; struct F_tree *kids[2]; char name[16]; } as; signed char kind; };\n"
        "static int F_sum(const struct F_tree *t) { switch (t->kind) { case 0: return (int)t->as.number; "
        "case 1: return F_sum(t->as.kids[0]) + F_sum(t->as.kids[1]); } return t->as.name[1]; }\n"
        "int F(int n) { struct F_tree a = {{n}, 0}, b = {{.name = \"xyz\"}, 1}, c = {{.kids = {&a, &b}}, 0}; b.kind++; c.kind++; return F_sum(&c); }"
    ),
    "a_callback_of_a_tree": (
        "struct F_node { struct F_node *next; union { int (*use)(struct F_node *, int); long id; } as; };\n"
        "static int F_all(struct F_node *at, int n) { int r = at ? at->as.use(at, n) : n; return at ? r + F_all(at->next, n) : r; }\n"
        "static int F_add(struct F_node *at, int n) { return n + (at->next ? F_all(0, 1) : 1); }\n"
        "int F(int n) { struct F_node last = {0, {F_add}}, first = {&last, {F_add}}; return F_all(&first, n); }"
    ),
    "typeof_table_missing": (
        "static __typeof__(steps[0]) F_t[2] = {two, two};\n"
        "int F(int n) { return F_t[n & 1](n); }"
    ),
    "typeof_difference": (
        "int F(int n) { int x[4] = {0}; __typeof__(*(x + 0)) list[4] = {n, 1, 2, 3}; __typeof__(&list[0]) a = list + n; "
        "return (int)(&list[0] - a) * 10 + (int)(a - &list[3]); }"
    ),
    "typeof_union_moved": (
        "static int F_m(int n) { int r = 0; if (n < 1) goto end; __typeof__(cell_of(1)) c = {{(unsigned char)n}}; "
        "__typeof__(c.word) w = c.word; r = F_m(n - 1) + F_m(0); w += 1.5f; c.bytes[1]++; r += w + c.word; end: return r; }\n"
        "int F(int n) { return F_m(n); }"
    ),
    "typeof_steps": (
        "int F(int n) { signed char base = 127; __typeof__(base) list[2] = {base, 1}; list[0]++; list[1] += (float)n * 0.5f; "
        "int old = list[n & 1]--; return old * 1000 + list[0] * 10 + list[1]; }"
    ),
    "arm_of_a_union": (
        "static union cell F_c(int n) { return n ? F_c(n - 1) : cell_of(5); }\n"
        "int F(int n) { union cell c = n > 1 ? F_c(n - 1) : cells[n]; union cell d = {.word = (n ? F_c(0) : c).word}; c.bytes[0] ^= 3; "
        "return (int)(c.word & 0xffff) + d.bytes[0]; }"
    ),
    "moved_union_from_an_arm": (
        "static union cell F_c(int n) { union cell r = cells[0]; if (n == 0) goto end; union cell c = n & 1 ? F_c(n - 1) : cell_of(n); "
        "r = F_c(0); r.bytes[n & 3] += c.bytes[0]; end: return r; }\n"
        "int F(int n) { return (int)F_c(n).word; }"
    ),
    "step_divides": (
        "static float F_q(int n) { float f = 9.0f; for (int i = 0; i < n; f /= F_q(0) / 3.0f, i++) f += 0.5f; return f; }\n"
        "int F(int n) { return (int)(F_q(n) * 100.0f); }"
    ),
    "condition_divides": (
        "static float F_q(int n) { float f = 81.0f; do f -= 1.0f; while (n > 0 && (f /= 3.0f) > F_q(0) / 40.0f); return f; }\n"
        "int F(int n) { return (int)(F_q(n) * 100.0f); }"
    ),
    "order_of_places": (
        "static int F_u(int *at) { *at += 1; return 1; }\n"
        "int F(int n) { int row[6] = {1, 2, 3, 4, 5, 6}, *p = row + n, *q = row + 1; row[(q - p) + 2] += n; int r = F_u(&row[(q - p) + 3]); "
        "return r + row[0] + row[1] * 2 + row[2] * 3 + row[3] * 4; }"
    ),
    "order_checked": (
        "static void F_s(int *a, int *b, int n) { a[b - a] = a[n] + b[0]; b[a - b] = 7; }\n"
        "int F(int n) { int row[6] = {1, 2, 3, 4, 5, 6}; F_s(row, row + n, 1); F_s(row + n, row, 0); return row[0] * 100 + row[n]; }"
    ),
    "swap_in_place": (
        "int F(int n) { int row[4] = {1, 2, 3, 4}, *p = row + n, *q = row; int i = 0; row[i++] = p - q > 1 ? row[q - p + 3] : (int)(q - p); "
        "return row[0] * 10 + i; }"
    ),
    "nested_quotients": (
        "int F(int n) { float a = 1.0f, b = 3.0f, c = (float)n + 1.0f; a /= b / c; struct bits x = {.low = a * 3.0f, .small = c / b * 9.0f}; "
        "x.small -= a / c * 3.0f; return x.low * 100 + x.small; }"
    ),
    "named_text_in_a_message": (
        "static int F_m(struct message m, int n) { char *at = m.as.text; at += n; if (n == 2) goto end; char *end = m.as.text + 4; "
        "strcpy(at, end - at > 3 ? \"ab\" : \"c\"); at = end; end: return m.as.text[n] + (int)(m.as.text - at); }\n"
        "int F(int n) { return F_m(messages[1], n); }"
    ),
    "union_of_struct_with_bits": (
        "int F(int n) { union { struct bits b; unsigned char raw[2]; } u = {{(unsigned)n, 2, 3}}; u.b.low += u.raw[0] / 16 + 1.5f; u.b.small--; "
        "u.raw[0] ^= 1; u.b.high++; return u.b.low * 100 + u.b.high * 10 + u.b.small; }"
    ),
    "arguments_of_every_kind": (
        "static float F_v(int n, ...) { __builtin_va_list ap; __builtin_va_start(ap, n); float s = 0; for (int i = 0; i < n; i++) { "
        "union cell c = __builtin_va_arg(ap, union cell); s += (float)__builtin_va_arg(ap, double) / 3.0f + c.bytes[i & 3]; "
        "s += __builtin_va_arg(ap, const int *)[i]; s -= __builtin_va_arg(ap, int); } __builtin_va_end(ap); return s; }\n"
        "int F(int n) { int row[2] = {4, 5}; const int *p = row, *q = row + 1; signed char low = 7; union cell c = {{(unsigned char)n, 1}}; "
        "return n ? (int)(F_v(2, cells[n], shares[n] / 2.0f, p, q - p > 0, c, F_v(0) + 1, q - 1, low++) * 100.0f) + F(n - 1) : low; }"
    ),
    "a_list_handed_to_a_recursion": (
        "static int F_v(int n, __builtin_va_list ap) { __builtin_va_list b; __builtin_va_copy(b, ap); int own = __builtin_va_arg(ap, int), "
        "less = n > 1 ? F_v(n - 1, ap) : 0; own += __builtin_va_arg(b, int) * less; __builtin_va_end(b); return own; }\n"
        "static int F_s(int n, ...) { __builtin_va_list ap; __builtin_va_start(ap, n); int r = n ? F_v(n, ap) : 0; __builtin_va_end(ap); return r; }\n"
        "int F(int n) { union cell c = cells[n]; return F_s(3, c.bytes[0], n, 2) * 100 + F_s(n & 1, 7); }"
    ),
    "infinite_quotients": (
        "static float F_q(int n) { static const float t[2] = {(__builtin_inff ()), 3.0f}; float f = 9.0f; f /= n ? t[n & 1] : -(__builtin_inff ()); "
        "return __builtin_isfinite(f / 3.0f) && __builtin_isless(f, t[0]) ? f + F(0) : __builtin_nanf(\"\"); }\n"
        "int F(int n) { union { float level; unsigned bits; } u = {n ? F_q(n) : 0.5f}; int i = 0; double d[2] = {(__builtin_huge_val ()), u.level}; "
        "int r = __builtin_isinf_sign(d[i++]); r += __builtin_isunordered(d[i], u.level) * 2; return n ? r * 100 + (int)(u.level * 2) : i; }"
    ).replace("static float F_q", "int F(int n); static float F_q", 1),
    "a_text_or_nothing": (
        "static const char *F_t(int n) { struct names p = {\"ab\", \"\"}; return n ? F_t(n - 1) ? \"yes\" : 0 : (n < 0 ? 0 : p.last[0] ? 0 : \"end\"); }\n"
        "int F(int n) { const char *t = F_t(n) ?: 0, *u = n & 1 ? 0 : \"abc\"; return (t ? t[0] : 1) * 10 + (u ? (int)(u + 2 - u) + u[1] : 3); }"
    ),
    "a_table_or_nothing": (
        "int F(int n) { struct message list[2] = {messages[n], {1, {{2, n}}}}, *end = (n >= 0 ? list : 0) + 1; end->as.parts[n & 1] += (float)n / 3.0f; "
        "const int *p = (n < 4 ? list[1].as.parts : (void *)0) + (n & 1); struct names s = {\"ab\", \"\"}; strcpy(n > 4 ? 0 : s.last, n < 9 ? s.first : 0); signed char low = 127; low++; int r = n ? F(0) / n : 0; "
        "return (int)(end - (n < 9 ? list : 0)) * 100 + *p + (low < 0, (n < 9 ? list : 0))[1].kind + s.last[0] + (n < 9 ? cells : 0)[n].bytes[1] + r; }"
    ),
    "numbers_compared_as_they_are_read": (
        "static int F_c(__builtin_va_list ap) { __builtin_va_list b; __builtin_va_copy(b, ap); int n = 0; while (!__builtin_isnan(__builtin_va_arg(b, double))) n++; __builtin_va_end(b); return n; }\n"
        "static int F_v(int m, int n, ...) { __builtin_va_list ap; __builtin_va_start(ap, m); int k = F_c(ap), r = 0; for (int i = 0; i < k; i++) "
        "r += __builtin_isless(__builtin_va_arg(ap, double), shares[i] / 3.0f) * 2 + __builtin_isgreater(shares[i] / 2.0f, 1.0f / (i + 1)); __builtin_va_end(ap); return r * 10 + k; }\n"
        "int F(int n) { float f = shares[n]; f /= 7.0f; return F_v(1, 2, f, n / 4.0, __builtin_nanf(\"\")) + (n ? F(n - 1) : 0); }"
    ),
    "a_table_of_literals": (
        "static const struct message F_t[2] = {(struct message){1, {{5, 6}}}, ((struct message){2, {.bits = {3, 4, 127}}})};\n"
        "int F(int n) { static union cell c = (union cell){.word = 0x01020304u}; static struct message m = (struct message){3, {.text = \"xyz\"}}; "
        "m.as.bits.small++; c.bytes[n]++; return F_t[n & 1].as.parts[0] * 10 + F_t[1].as.bits.small + c.bytes[n] + m.as.bits.small; }"
    ),
    "a_gap_between_bit_fields": (
        "struct F_g { unsigned low : 4; int : 0; unsigned high : 4; signed char small; }; union F_u { struct F_g g; unsigned char raw[8]; };\n"
        "int F(int n) { union F_u u = {{1, 2, 126}}; u.g.high = u.g.high + n; u.g.small++; u.g.low += (float)n / 2.0f; u.raw[4] ^= 1; "
        "return u.g.low * 100 + u.g.high * 10 + u.g.small + (int)sizeof u; }"
    ),
    "heap_of_messages": (
        "static int F_t(struct message *m, int n) { return n < 0 ? 0 : (int)m[n].as.whole + F_t(m, n - 1) + F_t(m, -1); }\n"
        "int F(int n) { struct message *m = calloc(4, sizeof *m); if (!m) return n * n; for (int i = 0; i < 4; i++) m[i].as.parts[0] = i * 2; "
        "int r = F_t(m, n) - n; free(m); return r; }"
    ),
    "stores_through_moved_pointers": (
        "static void F_w(struct message *m, char *t, int *v, int n) { for (; n > 0; n--, m++) { m->kind += n / 2.0f; m->as.bits.small += 1.5f; "
        "*t++ = (char)n; t[0] /= 2.0f; v[n & 1] -= m[1].kind; ++m[n & 1].as.parts[1]; } }\n"
        "int F(int n) { struct message m[5] = {messages[0], messages[1], messages[2]}; struct names p = {\"abc\", \"def\"}; union { int v[2]; long id; } u = {{3, 4}}; "
        "F_w(m, p.first, u.v, n); return (int)(u.id >> 32) * 100 + m[n].kind + p.first[n] * 10 + m[1].as.parts[1] + p.last[0]; }"
    ),
    "stores_into_two_tables": (
        "struct F_p { struct message two[2]; int used; }; static void F_w(struct message *t, int m, __builtin_va_list ap) { for (int i = 0; i < m; i++) { "
        "t[i].kind = __builtin_va_arg(ap, int); t[i].as.parts[i & 1] -= t[i].kind; t[i].as.bits.small++; (*(t + i)).as.text[7] += 1.5f; } }\n"
        "static void F_v(struct message *t, int m, ...) { __builtin_va_list ap; __builtin_va_start(ap, m); F_w(t, m, ap); __builtin_va_end(ap); }\n"
        "int F(int n) { struct F_p p = {{messages[n], messages[1]}, 7}; struct message four[4] = {messages[2]}; signed char low = 127; "
        "F_v(n > 1 ? four : p.two, n > 1 ? 4 : 2, low++, n, (four + n) - four > 1, F_v ? 5 : 6); "
        "return four[2].kind * 100 + four[n].as.parts[1] + p.two[1].as.text[7] * 10 + p.two[0].kind + p.used + low; }"
    ),
    "a_store_through_an_array_or_nothing": (
        "struct F_c { signed char cells[3]; float level; }; static int F_s(signed char *at, int m) { int *none = 0, r = 0; for (int i = 0; i < m; at[i++]++) "
        "*(m ? at : (signed char *)none) += 1.5f; signed char *to = at; do *to++ -= 1; while (to - at < m); return r + at[0] * 10 + at[m - 1]; }\n"
        "int F(int n) { struct F_c c = {{120, 1, 2}, (__builtin_inff ())}; signed char line[5] = {1, 2, 3, 4, 5}; int row[3] = {2, 0, 1}; "
        "(n < 9 ? c.cells : 0)[(n < 9 ? row : 0)[n % 3]]--; *(n < 9 ? line : 0) = 5; line[(n < 9 ? row : 0) + 2 - row] = (signed char)(n / 2.0f); "
        "int r = F_s(n > 1 ? line : c.cells, n > 1 ? 5 : 3) * 100; return r + c.cells[1] * 10 + line[2] + __builtin_isinf_sign(c.level); }"
    ),
    "stores_of_a_moved_pointer": (
        "struct F_r { struct bits bits[2]; float share; }; static int F_m(struct F_r own, struct bits *kept, int n) { int r = 0; if (n < 1) goto end; "
        "struct bits *at = n & 1 ? own.bits : kept; int last = n > 1; r = F_m(own, at, n - 1); r += F_m(own, 0, 0); at[last].low += (float)n / 1.5f; (at + last)->small++; "
        "own.share /= r + 3.0f; at[last - 1 + 1].high = (__builtin_inff ()) > own.share; r += at[last].low * 10 + own.bits[1].small; end: return r + own.bits[0].small; }\n"
        "int F(int n) { struct F_r r = {{{1, 2, 127}, {2, 1, 3}}, 9.0f}; struct bits four[4] = {{3, 1, -128}}; int all = F_m(r, four, n) * 10; return all + r.bits[1].small + four[0].small; }"
    ),
    "infinite_levels_in_unions": (
        "static union { float level; unsigned char raw[4]; } F_u = {(__builtin_inff ())}; struct F_l { int kind; union { double wide; unsigned half[2]; struct bits bits; } as; };\n"
        "static struct F_l F_t[3] = {{1, {-(__builtin_huge_val ())}}, {2, {.half = {1, 2}}}, (struct F_l){3, {(__builtin_nanf (\"\"))}}};\n"
        "int F(int n) { struct F_l *at = (n < 9 ? F_t : 0) + n % 3; at->as.half[1] ^= 0x80000000u; F_u.raw[n]++; at->as.bits.small = 5; return __builtin_isgreater(at->as.wide, 1.0) * 100 + "
        "__builtin_isfinite(at->as.wide) * 10 + (F_u.level != F_u.level) + (int)(at->as.half[1] >> 28); }"
    ),
    "arguments_from_a_recursion": (
        "static int F_v(int n, ...); static int F_m(struct message m, int n) { m.as.parts[n & 1]++; return n ? F_m(m, 0) : m.as.parts[0] + m.as.parts[1]; }\n"
        "static int F_r(int n) { int row[3] = {1, 2, 3}, *q = row + (n & 1); signed char low = 127; return n < 1 ? 1 : F_v(2, F_r(n - 1), q - row, "
        "messages[n & 1], n / 3.0f, F_r(0) + 1, (n < 9 ? row : 0) - q, low++); }\n"
        "static int F_v(int n, ...) { __builtin_va_list ap; __builtin_va_start(ap, n); int own = __builtin_va_arg(ap, int), s = own - (int)__builtin_va_arg(ap, long); "
        "s += F_m(__builtin_va_arg(ap, struct message), 1); s += __builtin_va_arg(ap, double) * 12.0f; s = s * 2 + (own < __builtin_va_arg(ap, int)); "
        "s += (int)__builtin_va_arg(ap, long); s += __builtin_va_arg(ap, int); __builtin_va_end(ap); return s & 1023; }\n"
        "int F(int n) { return F_r(n); }"
    ),
    "a_list_of_named_messages": (
        "struct F_i { struct names names; struct message what; struct F_i *next; }; static int F_all(const struct F_i *at, const char *name) { "
        "return at ? (strlen(at->names.last) > 1 ? at->what.as.parts[1] : (int)(at->names.last - at->names.first)) + F_all(at->next, name) + F_all(0, 0) : name ? name[0] : 0; }\n"
        "int F(int n) { struct F_i last = {{\"ab\", \"\"}, messages[n]}, first = {{\"a\", \"bc\"}, {1, {{2, 3}}}, &last}, *at = n ? &first : &last; "
        "strcpy(at->names.first, n > 2 ? \"\" : at->names.last); first.what.as.bits.small++; return F_all(&first, n & 1 ? last.names.first : 0) + (int)strlen(at->names.first); }"
    ),
    "a_status_of_a_held_call": (
        "int F(int n) { if (n > 9) exit(steps[n & 3](n) * cells[n & 3].bytes[1] + (int)(shares[n & 3] / 0.3f)); if (n > 8) exit(n); return n + 1; }"
    ),
    "a_loop_that_always_returns": (
        "int F(int n) { for (int i = 0;; i++) { struct message m = {i, {{n, 7}}}, *at = &m; if (at->as.parts[0] <= i) return at->kind * 10 + "
        "m.as.parts[1]; } }"
    ),
    "a_moved_end_that_returns": (
        "static int F_m(int n) { if (n < 1) goto end; struct message m = {n, {{n, 7}}}; return F_m(n - 1) + m.as.parts[1]; end:; if (n < 1) return 3; }\n"
        "int F(int n) { return F_m(n); }"
    ),
    "a_table_as_a_whole": (
        "static struct message F_t[3]; static int F_s(struct message (*all)[3], int n) { (*all)[n & 1].as.parts[0] += n; signed char low = 127; low++; return (int)(&(*all)[2] - *all) + low; }\n"
        "int F(int n) { struct message own[3] = {messages[0], messages[n], messages[1]}; F_t[1] = own[n & 1]; int *at = n & 1 ? (int *)&own : &own[1].kind, "
        "*to = n > 1 ? (int *)&F_t : &F_t[1].as.parts[0]; int r = *at + *to; *to = 7; at[2] ^= 5; own[1].as.bits.small++; strcpy(n < 9 ? own[2].as.text : 0, \"ab\"); "
        "r = r * 100 + F_s(&own, n) * 10; return r + own[1].as.parts[0] + F_t[0].kind + (int)(n / 0.3f); }"
    ),
    "atomic_built_ins": (
        "struct F_a { int slots[2]; float level; union cell word; }; int F(int n) { struct F_a a = {{2147483647, 3}, -0.0f, cells[n]}, *p = &a; float none = 0.0f, next = n / 3.0f; "
        "int mine = 5, *to = n > 1 ? &mine : &p->slots[1]; __atomic_exchange(&p->slots[n & 1], &mine, to, 5); int r = __atomic_compare_exchange(&p->level, &none, &next, 0, 5, 5) * 100; "
        "r += (__atomic_add_fetch(&p->slots[0], n + 1, 5) < 0) * 10; __sync_fetch_and_sub(&p->word.bytes[n], 3); r += __atomic_exchange_n(&a.word.bytes[0], 1, 5); "
        "return r + (mine & 255) + (p->slots[1] & 15) + (__builtin_signbit(none) != 0) * 1000; }"
    ),
}
WRONG = {
    "a_status_from_a_union": (
        "int F(int n) { union cell c = cells[n]; if (n == 3) exit(c.bytes[0]); return 0; }",
        REPORTED_FAILURE,
    ),
    "a_moved_end_without_a_return": (
        "static int F_m(int n) { if (n < 1) goto end; struct message m = {n, {{n, 7}}}; return (F_m(n - 1) & 1) + m.as.parts[1]; end:; if (n < 0) return 3; }\n"
        "int F(int n) { return F_m(n) > 5; }",
        MISSING_RETURN,
    ),
    "a_table_too_short": (
        "struct F_p { struct bits two[2]; }; static void F_v(struct bits *t, int m, ...) { __builtin_va_list ap; __builtin_va_start(ap, m); "
        "while (m-- > 0) t[m].low = 1 + (__builtin_va_arg(ap, double) > (__builtin_inff ())); __builtin_va_end(ap); }\n"
        "int F(int n) { struct F_p p = {{{1}}}; struct bits four[4] = {{1}}; F_v(n & 1 ? p.two : four, n, 1.0f, shares[n], 2.0f); return p.two[0].low; }",
        BEHIND_THE_OBJECT,
    ),
    "a_moved_pointer_too_far": (
        "struct F_r { signed char low[3]; int used; }; static int F_m(struct F_r own, int n) { int r = 0; if (n < 1) goto end; signed char *at = own.low + 1; "
        "r = F_m(own, n - 1); r += F_m(own, 0); (n < 9 ? at : 0)[n * 3]++; end: return r + own.used; }\n"
        "int F(int n) { struct F_r r = {{1}, 2}; return F_m(r, n); }",
        BEHIND_THE_OBJECT,
    ),
    "typeof_table_missing": (
        "static __typeof__(steps[0]) F_t[2] = {two, 0};\n"
        "int F(int n) { return F_t[n & 1](n); }",
        NULL_CALL,
    ),
    "typeof_table_name": (
        "static __typeof__(int (*const)(int)) F_t[2] = {two, 0};\n"
        "int F(int n) { return F_t[n & 1](n); }",
        NULL_CALL,
    ),
    "typeof_struct_table": (
        "struct F_r { int k; __typeof__(steps[0]) call; }; static struct F_r F_t[2] = {{1, two}, {2, 0}};\n"
        "int F(int n) { return F_t[n & 1].call(n); }",
        NULL_CALL,
    ),
    "typeof_union_table": (
        "union F_r { char text[8]; __typeof__(steps[0]) call; }; static union F_r F_t[2] = {{.call = two}, {\"\"}};\n"
        "int F(int n) { return F_t[n & 1].call(n); }",
        NULL_CALL,
    ),
    "late_table_missing": (
        "extern const step F_t[]; static int F_c(int n) { return F_t[n](n); }\n"
        "int F(int n) { return F_c(n); } const step F_t[] = {one, two, one, 0};",
        NULL_CALL,
    ),
    "union_table_out": (
        "static const union { step by[2]; long raw[2]; } F_t = {{one, two}};\n"
        "int F(int n) { return F_t.by[n](n); }",
        OUTSIDE_THE_ARRAY,
    ),
    "copied_union_kept": (
        "static int *F_p; static int F_c(struct message m) { F_p = &m.as.parts[1]; m.as.bits.small++; return m.kind; }\n"
        "int F(int n) { int r = F_c(messages[n]); return r + *F_p; }",
        DEAD_OBJECT,
    ),
    "union_kept_by_a_recursion": (
        "static struct bits *F_c(struct message m, int n) { struct bits *b = n ? F_c(m, n - 1) : &m.as.bits; b->small++; return b; }\n"
        "int F(int n) { return F_c(messages[2], n)->low; }",
        DEAD_OBJECT,
    ),
    "difference_of_unions": (
        "int F(int n) { union cell a[4] = {{{0}}}, b[4] = {{{0}}}; const union cell *p = a + n, *q = n > 2 ? b : a; return (int)(q - p); }",
        "same object violation",
    ),
    "moved_union_byte": (
        "static int F_m(int n) { int r = 0; if (n < 1) goto end; union cell c = {{1, 2}}; r = F_m(n - 1) + F_m(0); c.bytes[n + 1]++; "
        "r += c.word & 255; end: return r; }\n"
        "int F(int n) { return F_m(n); }",
        OUTSIDE_THE_ARRAY,
    ),
    "variable_cells": (
        "int F(int n) { const long room = n + 1; union cell list[room]; for (int i = 0; i < room; i++) list[i].word = i; "
        "return list[(n & 2) + 1].bytes[0]; }",
        "array 'list' upper bound",
    ),
    "text_across_members": (
        "static int F_m(int n) { int r = 0; if (!n) goto end; struct names p = {\"ab\", \"xyz\"}; r = F_m(n - 1) + F_m(0); "
        "strcpy(p.first + n, p.last); r += p.last[0]; end: return r; }\n"
        "int F(int n) { return F_m(n); }",
        OUTSIDE_THE_NAMED_ARRAY,
    ),
    "text_across_a_union": (
        "int F(int n) { struct { union { char text[4]; int id; } as; char next[4]; } s = {{\"abc\"}, \"\"}; strcpy(s.as.text + n, \"xy\"); "
        "return s.next[0]; }",
        OUTSIDE_THE_NAMED_ARRAY,
    ),
    "too_large_for_a_bit_field": (
        "int F(int n) { union { struct bits b; short s; } u = {{14, 1, 1}}; u.b.low += (float)n * 1.0f; return u.b.low; }", OUT_OF_RANGE,
    ),
    "false_claim_of_a_quotient": (
        "static const float F_q = 5.0f / 9.0f; static union { float level; int bits; } F_u = {5.0f / 9.0f};\n"
        "int F(int n) { __CPROVER_assert(F_u.level != F_q || n != 2, \"claimed\"); return n; }",
        "claimed",
    ),
    "late_table_through_a_difference": (
        "int F(int n) { const union cell *p = cells + n, *end = &cells[4]; return p[end - p - (n < 3)].bytes[0]; }",
        "dereference failure: pointer outside object bounds",
    ),
    "narrow_step_in_an_index": (
        "int F(int n) { union { signed char at[2]; short both; } u = {{127, 0}}; int row[3] = {1, 2, 3}; u.at[0]++; u.at[1] += n; "
        "return row[u.at[1]++] + (u.at[0] < 0); }",
        "array 'row' upper bound",
    ),
    "freed_tree_of_unions": (
        "struct F_t { union { struct F_t *kid; long id; char name[8]; } as; int kind; }; "
        "static int F_s(struct F_t *t) { int r = t->kind ? F_s(t->as.kid) + F_s(t->as.kid) : (int)t->as.id; return r; }\n"
        "int F(int n) { struct F_t *a = calloc(1, sizeof *a), *b = calloc(1, sizeof *b); if (!a || !b) return 0; b->as.kid = a; b->kind = 1; "
        "a->as.id = n; if (n == 2) free(a); int r = F_s(b); return r; }",
        "dereference failure: deallocated",
    ),
    "step_of_a_loop": (
        "static int F_n(int n) { int t[3] = {1, 2, 3}, r = 0; for (signed char i = 0; i < n; r += F_n(0) + t[i], i++) r += 1; return r; }\n"
        "int F(int n) { return F_n(n + 1); }",
        "array 't' upper bound",
    ),
    "string_written_in_a_union": (
        "static void F_s(char *at) { *at = 'x'; }\n"
        "int F(int n) { union { char *text; const char *name; char own[8]; } u = {.name = \"abc\"}; char spare[2]; if (n < 3) u.text = spare; "
        "F_s(u.text); return 0; }",
        WRITES_TO_A_LITERAL,
    ),
    "a_union_read_as_a_number": (
        "static int F_v(int n, ...) { __builtin_va_list ap; __builtin_va_start(ap, n); int r = __builtin_va_arg(ap, int); r += (int)__builtin_va_arg(ap, long); "
        "__builtin_va_end(ap); return r; }\n"
        "int F(int n) { return F_v(1, n > 1 ? cells[n].bytes[0] : n, cells[n]); }",
        OTHER_ARGUMENT,
    ),
    "a_quotient_read_as_a_float": (
        "static float F_v(int n, ...) { __builtin_va_list ap; __builtin_va_start(ap, n); float f = 9.0f; f /= __builtin_va_arg(ap, float); __builtin_va_end(ap); "
        "return f; }\nint F(int n) { return F_v(1, shares[n] / 3.0f) > 1.0f; }",
        OTHER_ARGUMENT,
    ),
    "a_nan_as_a_number": (
        "int F(int n) { union { struct bits b; float f; } u = {.f = n > 2 ? (__builtin_nanf (\"\")) : 1.0f}; struct bits b = {1, 1, 0}; b.small += u.f; return b.small; }",
        OUT_OF_RANGE,
    ),
    "a_truth_value_in_a_union": (
        "int F(int n) { union { _Bool on; unsigned char raw[2]; } u = {.raw = {1, 0}}; u.raw[0] += (float)n * 0.5f; return u.on ? 1 : 0; }",
        NO_TRUTH_VALUE,
    ),
}


def _text(directory: Path, code: str, kind: str) -> str:
    if kind in PointerChecks.__members__:
        return converted(directory, code, PointerChecks[kind], COPIES_OF_A_TEXT)
    read = with_order_checks(checked_text(directory / "project", HEAD + code, ()))
    functions, lines = set(FUNCTION_RE.findall(code)), range(1, code.count("\n") + 1)
    exact = read.with_exact_stores({LostStore(SOURCE, line, function) for line in lines for function in functions})
    checks = PointerChecks.COPIED_POINTERS
    program = whole_program(exact.with_pointer_checks(checks), COPIES_OF_A_TEXT)
    return program + hidden_place_model() + known_object_model(checks, read.tells.literals)


@EVERY_TEXT
@pytest.mark.parametrize("part", range(PARTS))
def test_every_pair_of_repairs_gives_the_value_of_the_build_for_any_argument(tmp_path, kind, part):
    shapes = {**dict(list(SHAPES.items())[part::PARTS]), "last": f"int F(int n) {{ return n; }}\n{COMPLETED}"}
    values = results_of_the_build(tmp_path, TYPES, shapes, ARGUMENTS)
    text = _text(tmp_path, f"{TYPES}{named(shapes)}{compared_for_any_argument(values, 1)}", kind)
    assert failed_checks(tmp_path, text) == {("main", f"{name} is reached") for name in shapes}


@EVERY_TEXT
@pytest.mark.parametrize("part", range(WRONG_PARTS))
def test_an_error_beside_two_repairs_is_reported(tmp_path, kind, part):
    wrong = dict(list(WRONG.items())[part::WRONG_PARTS])
    shapes = {**{name: code for name, (code, _) in wrong.items()}, "last": f"int F(int n) {{ return n; }}\n{COMPLETED}"}
    calls = one_of([f"int n = nondet_int(); if (n >= 0 && n < {len(ARGUMENTS)}) f_{name}(n);" for name in wrong])
    failed = failed_checks(tmp_path, _text(tmp_path, f"{TYPES}{named(shapes)}{calls}", kind))
    reported = {name: {text for function, text in failed if function.startswith(f"f_{name}")} for name in wrong}
    assert {name: found for name, found in reported.items() if not any(text.startswith(wrong[name][1]) for text in found)} == {}
