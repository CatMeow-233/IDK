#include "w.h"

uint32_t w_last_slot(const uint32_t *keys)
{
    uint64_t last = 0;
    uint32_t place;
    while ((place = *keys++ * 2654435761u) >= 64)
        last = (place + 63ull) / 4;
    return (uint32_t)last;
}
