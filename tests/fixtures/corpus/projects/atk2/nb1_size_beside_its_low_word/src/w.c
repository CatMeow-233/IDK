#include "w.h"

uint64_t w_store_size(uint64_t size, uint32_t *low)
{
    uint32_t word = (uint32_t)size;
    *low = word;
    return word > 1 ? size : 1;
}
