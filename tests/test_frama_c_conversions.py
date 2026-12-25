from __future__ import annotations

import pytest
from clang_tree_support import problems_at_lines

from leanc.rules.frama_c_conversions import (
    CONDITIONAL_ASSIGNED,
    FLOAT_TO_NAMED_TYPE,
    LONG_TO_FLOAT,
    MAYBE_NAN_WIDENED,
    MEMSET_VALUE,
    ROUNDED_AFTER_THE_CHECK,
)

DECLARATIONS = """\
#include <stdint.h>
#include <string.h>
typedef int count; typedef double number;
enum state { IDLE, BUSY, DONE = -1 };
struct cell { long long wide; count small; float value; enum state state; unsigned char byte; };
extern long long wide; extern unsigned u; extern long l; extern float g; extern double d; extern struct cell *cell; extern _Bool flag;
extern void *copy(void *to, const void *from, size_t n); void take(count n); int plain(double x);
"""
MISREAD = {
    "a minus one beside an unsigned zero": (CONDITIONAL_ASSIGNED, "wide = c ? -1 : 0u;"),
    "a member": (CONDITIONAL_ASSIGNED, "cell->wide = c ? n : u;"),
    "an inner assignment": (CONDITIONAL_ASSIGNED, "wide = l = c ? n : u;"),
    "behind a comma": (CONDITIONAL_ASSIGNED, "wide = (n++, c ? n : u);"),
    "in a type selection": (CONDITIONAL_ASSIGNED, "wide = _Generic(n, int: (c ? n : u), default: 0);"),
    "before a conditional without a middle operand": (CONDITIONAL_ASSIGNED, "long k = (c ? n : u) ?: 2147483648;"),
    "a conditional in an arm": (CONDITIONAL_ASSIGNED, "wide = c ? (n ? n : 1) : u;"),
    "a long rounded to double and then to float": (CONDITIONAL_ASSIGNED, "g = c ? (int)l : d; g = c ? l : d;"),
    "a value that is out of range only as a double": (CONDITIONAL_ASSIGNED, "n = c ? 3000000000u : 0.5;"),
    "an enum constant below zero": (CONDITIONAL_ASSIGNED, "wide = c ? DONE : u;"),
    "behind a unary plus": (CONDITIONAL_ASSIGNED, "wide = +(c ? n : u);"),
    "behind __extension__": (CONDITIONAL_ASSIGNED, "wide = __extension__(c ? n : u);"),
    "in a statement expression": (CONDITIONAL_ASSIGNED, "wide = ({ c ? n : u; });"),
    "a character below zero": (CONDITIONAL_ASSIGNED, "wide = c ? '\\377' : u;"),
    "a minus before an unsigned number": (CONDITIONAL_ASSIGNED, "d = c ? -1u : 0.5f;"),
    "an enum variable beside a number of another type": (CONDITIONAL_ASSIGNED, "enum state s = IDLE; wide = c ? s : u;"),
    "a sum in an arm": (CONDITIONAL_ASSIGNED, "n = c ? g + 64.0f : 0.0f;"),
    "a sum in an arm beside a double": (CONDITIONAL_ASSIGNED, "n = c ? g * 0.1f : d;"),
    "a cast to a typedef": (FLOAT_TO_NAMED_TYPE, "n = (count)d;"),
    "a cast to an enum": (FLOAT_TO_NAMED_TYPE, "n = (enum state)d;"),
    "an assignment to a typedef": (FLOAT_TO_NAMED_TYPE, "int32_t t; t = d;"),
    "an initializer": (FLOAT_TO_NAMED_TYPE, "const uint8_t t = d;"),
    "an argument": (FLOAT_TO_NAMED_TYPE, "take(d);"),
    "typeof": (FLOAT_TO_NAMED_TYPE, "__typeof__(n) t = d;"),
    "a sum": (ROUNDED_AFTER_THE_CHECK, "n = (int)(g + 64.0f);"),
    "a product behind a comma": (ROUNDED_AFTER_THE_CHECK, "n = (c++, +(d * 0.5));"),
    "a sum converted to its own type": (ROUNDED_AFTER_THE_CHECK, "n = (int)(float)(g + 64.0f);"),
    "a sum behind __extension__": (ROUNDED_AFTER_THE_CHECK, "n = (int)__extension__(g + 64.0f);"),
    "a sum in a choice of a constant": (ROUNDED_AFTER_THE_CHECK, "n = (int)(sizeof n > 2 ? g + 64.0f : g);"),
    "a quotient in a statement expression": (ROUNDED_AFTER_THE_CHECK, "n = (int)({ c++; d / 3.0; });"),
    "an operation in place": (ROUNDED_AFTER_THE_CHECK, "cell->small *= 0.5;"),
    "a long as a float": (LONG_TO_FLOAT, "g = l;"),
    "an enum as a float": (LONG_TO_FLOAT, "enum state s = IDLE; g = s;"),
    "a long beside a float": (LONG_TO_FLOAT, "d = 2.0f * l;"),
    "a long changed by a float": (ROUNDED_AFTER_THE_CHECK, "l += 2.0f;"),
    "a constant": (LONG_TO_FLOAT, "g = 0x4000004000000001;"),
    "a float compared with a double": (MAYBE_NAN_WIDENED, "n = f < 0.5;"),
    "a member that is a float": (MAYBE_NAN_WIDENED, "d = cell->value;"),
    "an explicit conversion": (MAYBE_NAN_WIDENED, "d = (double)(+f);"),
    "one arm": (MAYBE_NAN_WIDENED, "d = c ? 1.0f : f;"),
    "a float changed by a double": (MAYBE_NAN_WIDENED, "f += 0.5;"),
    "an int as the byte of memset": (MEMSET_VALUE, "memset(p, n, 4);"),
    "a constant above a char": (MEMSET_VALUE, "memset(p, 0xFF, 4);"),
    "an unsigned char as the byte of memset": (MEMSET_VALUE, "memset(p, cell->byte, 4);"),
    "a pointer to memset": (MEMSET_VALUE, "void *(*set)(void *, int, size_t) = memset; set(p, 200, 4);"),
}
READ_AS_CLANG_READS_IT = {
    "arms of one type": "wide = c ? n : -1; wide = c ? u : 0u;",
    "a constant that both types hold": "wide = c ? u : 1; l = c ? sizeof n : 0; d = c ? 1 : f * 1.0f;",
    "a common type as wide as the target": "n = c ? n : u; n = c ? -1 : 0u; cell->byte = c ? n : u; flag = c ? n : u;",
    "a common type that holds the arm": "wide = c ? n : l; d = c ? n : d; g = c ? 7 : 0.5f;",
    "a float constant beside a double": "n = c ? 0.5f : d;",
    "the common type itself": "wide = c ? (long long)n : (long long)u; g = c ? n : 0.5f;",
    "a conditional without a middle operand": "wide = n ?: u; n = g ?: g + 64.0f; wide = (c ? n : -1) ?: u;",
    "enum constants": "cell->state = c ? cell->state : BUSY; cell->state = c ? IDLE : BUSY;",
    "enum variables": "enum state s = IDLE; cell->state = c ? s : cell->state;",
    "an initializer, an argument and a result": "long long t = c ? -1 : 0u; copy(p, c ? p : 0, c ? n : u); l += c ? -1 : 0u;",
    "a cast around the conditional": "wide = (long long)(c ? -1 : 0u); wide = (c ? -1 : 0u) + 1;",
    "pointers": "p = c ? p : 0; p = c ? (void *)cell : p;",
    "a structure": "struct cell a = *cell; a = c ? a : *cell;",
    "a plain integer type": "n = (int)d; n = d; const unsigned char t = d; l = d; n = plain(d);",
    "a rounded result": "double sum = d + 0.5; n = (int)sum; n = (int)(sum = d * 2.0); n = (int)(c ? d * 2.0 : d); n = (int)-(d / 3.0);",
    "a truth value": "flag = d; flag = (_Bool)(d + 1.0);",
    "integers that a double holds": "g = n; g = u; g = 7; d = l; g = (float)(double)l; g = (int)l;",
    "floats that the proof shows to be finite": "d = f * 1.0f; d = f + g; d = -f; d = 0.5f; d = (float)n; d = (float)d; d = c ? 1.0f : f / g;",
    "floats that stay floats": "n = f < 0.5f; f += 0.5f; f = g; number t = d; d = t;",
    "bytes a char holds": "memset(p, 0, 4); memset(p, -1, 4); memset(p, (signed char)n, 4); memset(p, 'x', 4); memset(p, *p, 4); memset(p, BUSY, 4);",
}


def _function(statements: str) -> str:
    return f"{DECLARATIONS}void f(int c, int n, float f, char *p) {{ {statements} }}\n"


@pytest.mark.parametrize(("problem", "statements"), MISREAD.values(), ids=MISREAD)
def test_a_conversion_that_frama_c_reads_differently_is_reported(tmp_path, needs_clang, problem, statements):
    assert problems_at_lines(tmp_path, _function(statements)) == [(DECLARATIONS.count("\n") + 1, problem)]


@pytest.mark.parametrize("statements", READ_AS_CLANG_READS_IT.values(), ids=READ_AS_CLANG_READS_IT)
def test_a_conversion_that_frama_c_reads_as_clang_does_is_not_reported(tmp_path, needs_clang, statements):
    assert problems_at_lines(tmp_path, _function(statements)) == []
