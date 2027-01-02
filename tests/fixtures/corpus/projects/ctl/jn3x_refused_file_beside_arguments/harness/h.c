#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a >= -9 && a <= 9 && b >= -9 && b <= 9);
    double r = mean_of(a, b);
    LEANC_REACH("called");
    assert(r * 2 == a + b);
    return 0;
}
