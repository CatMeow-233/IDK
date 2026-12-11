#include <assert.h>

#include "leanc.h"
#include "cbmc_fx.h"

static nondet_b();
extern const nondet_c(void);

int main(void)
{
    extern nondet_d();
    const e = nondet_d();
    unsigned long long a = nondet_b();
    a += (unsigned long long)((nondet_c() & 0) + (e & 0));
    uint64_t r = mul_div(a, 1);
    LEANC_REACH("after_call");
    assert(r == a);
    return 0;
}
