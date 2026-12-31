#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint32_t seed = nondet_uint();
    int taken = is_taken(seed);
    LEANC_REACH("read");
    assert(taken == 1);
    return 0;
}
