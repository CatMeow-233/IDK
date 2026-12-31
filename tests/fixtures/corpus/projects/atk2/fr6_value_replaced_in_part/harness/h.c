#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint32_t seed = nondet_uint();
    assert(column_of(seed) == 1);
    LEANC_REACH("seen");
    return 0;
}
