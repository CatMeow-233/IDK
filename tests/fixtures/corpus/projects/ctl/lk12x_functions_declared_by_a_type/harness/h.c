#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a > -1000 && a < 1000 && b > -1000 && b < 1000);
    assert(calculate('+', a, b) == a + b);
    assert(calculate('-', a, b) == a - b);
    LEANC_REACH("called");
    return 0;
}
