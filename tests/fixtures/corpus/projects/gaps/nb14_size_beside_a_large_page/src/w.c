#include "w.h"
uint64_t w_store(uint64_t size, uint32_t *low)
{
    uint32_t word = (uint32_t)size;
    *low = word;
    return word > 1 ? size : 1;
}
uint64_t w_sum(const uint8_t *bytes, size_t count)
{
    uint64_t sum = 0;
    for (size_t at = 0; at < count; at++) sum += bytes[at];
    return sum;
}
