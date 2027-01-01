#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint32_t seed = nondet_uint();
    int left = waiting(seed);
    LEANC_REACH("counted");
    assert(left == 0);
    return 0;
}
