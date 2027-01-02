#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned value = nondet_uint();
    int at = highest_bit(value);
    LEANC_REACH("found");
    if (value != 0)
        assert(at >= 0 && at < 32 && value >> at == 1u);
    return 0;
}
