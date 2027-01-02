#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint32_t seed = nondet_uint();
    int below = is_below(seed);
    LEANC_REACH("seen");
    assert(!below);
    return 0;
}
