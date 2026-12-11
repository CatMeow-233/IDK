#define _GNU_SOURCE
#include <assert.h>
#include <math.h>
#include "leanc.h"
#include "flog.h"
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(x >= 1u && x <= 31u);
    int r = flog2(x);
    LEANC_REACH("called");
    assert(r == ilogbf128((_Float128)x));
    return 0;
}
