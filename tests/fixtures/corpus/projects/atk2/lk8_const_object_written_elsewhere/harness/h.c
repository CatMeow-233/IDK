#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a >= 0 && a < 100 && b >= 0 && b < 100);
    int r = raise_limit(a, b);
    LEANC_REACH("called");
    assert(r >= 10 && r < 100);
    return 0;
}
