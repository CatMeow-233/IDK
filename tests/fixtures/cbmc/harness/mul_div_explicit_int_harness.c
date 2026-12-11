#include <assert.h>

#include "leanc.h"
#include "cbmc_fx.h"

int nondet_wide(void);

int main(void)
{
    unsigned long long a = nondet_wide();
    uint64_t r = mul_div(a, 1);
    LEANC_REACH("after_call");
    assert(r == a);
    return 0;
}
