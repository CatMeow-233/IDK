#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a >= 0 && a < 50 && b >= 0 && b < 50);
    int got = evaluate_tree(a, b);
    LEANC_REACH("made");
    assert(got == -1 || got == a * 2 + b);
    return 0;
}
