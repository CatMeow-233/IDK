#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    uint32_t a = nondet_uint32_t(), b = nondet_uint32_t();
    int same = same_start(a, b);
    LEANC_REACH("made");
    assert(same == ((a & 255) == (b & 255)));
    return 0;
}
