#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    uint32_t length = nondet_uint32_t(), key = nondet_uint32_t();
    LEANC_ASSUME(length < 1500);
    uint32_t start = masked_start(length, key);
    LEANC_REACH("masked");
    assert(start == (length ^ key));
    return 0;
}
