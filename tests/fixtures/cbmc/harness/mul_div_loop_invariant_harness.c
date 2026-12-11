#include <assert.h>

#include "leanc.h"
#include "cbmc_fx.h"

int main(void)
{
    unsigned long long sum = 0;
    for (int k = 0; k < 2; k++) __CPROVER_loop_invariant(k <= 2) {
        sum += 0;
    }
    extern nondet_wide();
    unsigned long long a = nondet_wide() + sum;
    uint64_t r = mul_div(a, 1);
    LEANC_REACH("after_call");
    assert(r == a);
    return 0;
}
