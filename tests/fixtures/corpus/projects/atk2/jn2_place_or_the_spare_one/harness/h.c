#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    unsigned seed = nondet_uint();
    int r = settle(seed);
    LEANC_REACH("settled");
    assert(r == 1);
    return 0;
}
