#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a > -100 && a < 100 && b == 0);
    int r = w_fits(a, b);
    LEANC_REACH("called");
    assert(r == 0);
    return 0;
}
