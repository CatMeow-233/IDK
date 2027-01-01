#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint32_t seed = nondet_uint();
    int back = is_back(seed);
    LEANC_REACH("seen");
    assert(!back);
    return 0;
}
