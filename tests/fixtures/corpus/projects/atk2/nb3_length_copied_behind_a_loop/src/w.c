#include "w.h"
#include <string.h>

uint32_t w_last_length(const uint32_t *ticks)
{
    uint64_t last = 0;
    uint32_t now;
    while ((now = *ticks++) >= 100) {
        uint64_t units = (now * 10ull + 7) / 16;
        memcpy(&last, &units, sizeof last);
    }
    return (uint32_t)last;
}
