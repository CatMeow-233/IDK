#include "rpn.h"

#include <limits.h>
#include <stdbool.h>

static enum rpn_status apply(enum rpn_kind kind, int a, int b, int *out)
{
    bool overflow = false;
    switch (kind) {
    case RPN_ADD:
        overflow = __builtin_add_overflow(a, b, out);
        break;
    case RPN_SUB:
        overflow = __builtin_sub_overflow(a, b, out);
        break;
    case RPN_MUL:
        overflow = __builtin_mul_overflow(a, b, out);
        break;
    case RPN_DIV:
        if (b == 0) {
            return RPN_DIV_ZERO;
        }
        if (a == INT_MIN && b == -1) {
            return RPN_OVERFLOW;
        }
        *out = a / b;
        break;
    default:
        return RPN_BAD_PROGRAM;
    }
    return overflow ? RPN_OVERFLOW : RPN_OK;
}

enum rpn_status rpn_eval(const struct rpn_op *ops, size_t n, int *result)
{
    int stack[RPN_STACK_MAX];
    size_t depth = 0;

    for (size_t i = 0; i < n; i++) {
        if (ops[i].kind == RPN_PUSH) {
            if (depth == RPN_STACK_MAX) {
                return RPN_STACK_FULL;
            }
            stack[depth++] = ops[i].value;
            continue;
        }
        if (depth < 2) {
            return RPN_UNDERFLOW;
        }
        enum rpn_status st = apply(ops[i].kind, stack[depth - 2], stack[depth - 1], &stack[depth - 2]);
        if (st != RPN_OK) {
            return st;
        }
        depth--;
    }
    if (depth != 1) {
        return RPN_BAD_PROGRAM;
    }
    *result = stack[0];
    return RPN_OK;
}
