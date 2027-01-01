#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint64_t size = nondet_uint64_t();
    uint32_t low = 0;
    uint64_t kept = w_store_size(size, &low);
    LEANC_REACH("stored");
    assert(low == size % 4294967296u);
    assert(kept == (low < 2 ? 1 : size));
    return 0;
}
