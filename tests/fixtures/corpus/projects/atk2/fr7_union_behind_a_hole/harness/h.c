#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint32_t seed = nondet_uint();
    int limit = limit_of(seed);
    LEANC_REACH("read");
    assert(limit == 100);
    return 0;
}
