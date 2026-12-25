#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a >= 0 && a < 1000 && b >= 0 && b < 1000);
    int sum = w_lane(a, b);
    LEANC_REACH("called");
    assert(sum == a + b);
    return 0;
}
