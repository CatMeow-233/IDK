#include <limits.h>
#include <stdio.h>
#include <string.h>

#include "rpn.h"

static int eval(void)
{
    const struct rpn_op p[] = {{RPN_PUSH, 7}, {RPN_PUSH, 2}, {RPN_SUB, 0}, {RPN_PUSH, 3}, {RPN_MUL, 0}};
    int r = 0;
    return rpn_eval(p, 5, &r) != RPN_OK || r != 15;
}

static int errors(void)
{
    const struct rpn_op p[] = {{RPN_PUSH, INT_MIN}, {RPN_PUSH, -1}, {RPN_DIV, 0}};
    const struct rpn_op q[] = {{RPN_PUSH, 1}, {RPN_ADD, 0}};
    int r = 0;
    return rpn_eval(p, 3, &r) != RPN_OVERFLOW || rpn_eval(q, 2, &r) != RPN_UNDERFLOW ||
           rpn_eval(p, 2, &r) != RPN_BAD_PROGRAM;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "eval") == 0) return eval();
    if (argc == 2 && strcmp(argv[1], "errors") == 0) return errors();
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
