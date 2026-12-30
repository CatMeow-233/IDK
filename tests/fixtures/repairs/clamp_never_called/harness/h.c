#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a > -1000 && a < 1000 && b > -1000 && b < 1000);
    int r = add_clamped(a, b);
    LEANC_REACH("added");
    assert(a < 0 || b < 0 || a > 100 || b > 100 || r == a + b);
    assert(r <= 2000);
    return 0;
}
