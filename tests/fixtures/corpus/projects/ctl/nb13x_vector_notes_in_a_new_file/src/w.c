#include "w.h"
uint64_t w_store(uint64_t size, uint32_t *low)
{
    *low = (uint32_t)size;
    return (size & 0xffffffffu) < 2 ? 1 : size;
}
