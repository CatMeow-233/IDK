#include <assert.h>
#include <math.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 10);
    double r = mypow(2.0, (double)n);
    double ref = (double)(1u << n);
    LEANC_REACH("called");
    assert(r == ref);
    return 0;
}
