#include <assert.h>

#include "leanc.h"
#include "cbmc_fx.h"

unsigned long long nondet_wide(void);

int main(void)
{
    _Alignas(unsigned long long) wide = nondet_wide();
    unsigned long long a = wide;
    uint64_t r = mul_div(a, 1);
    LEANC_REACH("after_call");
    assert(r == a);
    return 0;
}
