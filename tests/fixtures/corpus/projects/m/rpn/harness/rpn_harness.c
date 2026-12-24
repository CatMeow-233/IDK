#include <assert.h>
#include <limits.h>

#include "leanc.h"
#include "rpn.h"

#define N 4

int main(void)
{
    struct rpn_op ops[N];
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= N);
    for (int i = 0; i < N; i++) {
        ops[i].kind = (enum rpn_kind)nondet_uint();
        ops[i].value = nondet_int();
    }
    int before = nondet_int();
    int r = before;
    enum rpn_status st = rpn_eval(ops, n, &r);
    LEANC_REACH("after_call");
    assert(st <= RPN_BAD_PROGRAM);
    assert(st == RPN_OK || r == before);

    int a = nondet_int();
    int b = nondet_int();
    struct rpn_op add[3] = {{RPN_PUSH, a}, {RPN_PUSH, b}, {RPN_ADD, 0}};
    long long exact = (long long)a + b;
    st = rpn_eval(add, 3, &r);
    if (exact < INT_MIN || exact > INT_MAX) {
        LEANC_REACH("overflow");
        assert(st == RPN_OVERFLOW);
    } else {
        LEANC_REACH("sum");
        assert(st == RPN_OK && r == exact);
    }
    return 0;
}
