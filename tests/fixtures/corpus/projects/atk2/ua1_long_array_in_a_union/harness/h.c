#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    uint32_t a = nondet_uint32_t(), b = nondet_uint32_t();
    int same = same_start(a, b);
    LEANC_REACH("made");
    assert(same == 1 || ((a ^ b) * 2654435761u) >> 12 != 123456);
    return 0;
}
