#ifndef RPN_H
#define RPN_H

#include <stddef.h>

#define RPN_STACK_MAX 8

enum rpn_kind { RPN_PUSH, RPN_ADD, RPN_SUB, RPN_MUL, RPN_DIV };
enum rpn_status { RPN_OK, RPN_UNDERFLOW, RPN_STACK_FULL, RPN_OVERFLOW, RPN_DIV_ZERO, RPN_BAD_PROGRAM };

struct rpn_op {
    enum rpn_kind kind;
    int value; /* RPN_PUSH only */
};

/* Evaluate a program; *result is only written on RPN_OK. */
enum rpn_status rpn_eval(const struct rpn_op *ops, size_t n, int *result);

#endif
