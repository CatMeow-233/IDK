#if defined(__clang__) && defined(__CPROVER__)
#error interface view only
#endif
#include <assert.h>
#include <math.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 10);
    double r = pow(2.0, (double)n);
    double ref = exp2((double)n);
    LEANC_REACH("called");
    assert(r == ref);
    return 0;
}
