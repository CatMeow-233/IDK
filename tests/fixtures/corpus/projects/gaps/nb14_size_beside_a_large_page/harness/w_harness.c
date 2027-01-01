#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
enum { BYTES = 600000 };
int main(void)
{
    uint32_t low = 0;
    uint8_t *page = malloc(BYTES);
    LEANC_ASSUME(page != NULL);
    uint64_t sum = w_sum(page, 4);
    uint64_t size = nondet_uint64_t();
    LEANC_ASSUME(size >> 32 != 0 || page[9] == 1);
    uint64_t kept = w_store(size, &low);
    LEANC_REACH("stored");
    assert(sum <= 4 * 255);
    assert(kept == (low < 2 ? 1 : size));
    free(page);
    return 0;
}
