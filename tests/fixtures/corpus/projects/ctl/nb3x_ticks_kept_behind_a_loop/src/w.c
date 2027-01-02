#include "w.h"

uint32_t w_last_length(const uint32_t *ticks)
{
    uint32_t last = 0;
    uint32_t now;
    while ((now = *ticks++) >= 100)
        last = now;
    return last == 0 ? 0 : (uint32_t)((last * 10ull + 7) / 16);
}
