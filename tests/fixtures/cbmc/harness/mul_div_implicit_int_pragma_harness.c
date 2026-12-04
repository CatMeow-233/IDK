#include <assert.h>

#include "leanc.h"
#include "cbmc_fx.h"

#pragma GCC diagnostic ignored "-Wimplicit-int"
extern nondet_wide();

int main(void)
{
    unsigned long long a = nondet_wide();
    uint64_t r = mul_div(a, 1);
    LEANC_REACH("after_call");
    assert(r == a);
    return 0;
}
