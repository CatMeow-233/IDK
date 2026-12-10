#include <assert.h>
#include "leanc.h"
#include "stack.h"
int main(void)
{
    struct stack s = { {0}, 0 };
    s.n = nondet_size_t();
    LEANC_ASSUME(s.n <= STACK_CAP);
    size_t before = s.n;
    int x = nondet_int();
    int rc = stack_push(&s, x);
    LEANC_REACH("called");
    if (before < STACK_CAP) { assert(rc == 0 && s.n == before + 1 && s.v[before] == x); } else { assert(rc == -1 && s.n == before); }
    return 0;
}
