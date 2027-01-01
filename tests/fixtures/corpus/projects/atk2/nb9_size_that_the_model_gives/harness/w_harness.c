#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint64_t size = nondet_uint64_t();
    uint32_t low = 0;
    uint64_t kept = w_store(size, &low);
    LEANC_REACH("stored");
    assert(kept >= 1);
    return 0;
}
