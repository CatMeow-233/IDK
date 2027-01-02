#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint32_t low[2] = {0, 0};
    uint64_t first = nondet_uint64_t();
    uint64_t one = w_store(first, &low[0]);
    uint64_t second = nondet_uint64_t();
    uint64_t other = w_store(second, &low[1]);
    LEANC_REACH("stored");
    assert(one == (first % 4294967296u < 2 ? 1 : first));
    assert(other == (second % 4294967296u < 2 ? 1 : second));
    return 0;
}
