#include "m.h"

struct level { unsigned value; };

static uint32_t mixed(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (key | (0u - key)) >> 31;
}
int is_below(uint32_t seed)
{
    int32_t cell = -1;
    int step = 1 - (int)mixed(seed), found = 0;
    if (((struct level { int value; } *)&cell)->value < 0) {
        found = 1;
    }
    struct level last = {0u - (unsigned)step};
    return found && last.value > 0;
}
