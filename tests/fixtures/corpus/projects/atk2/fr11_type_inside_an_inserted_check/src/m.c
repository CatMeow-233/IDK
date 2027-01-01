#include "m.h"

struct level { unsigned value; };

static uint32_t mixed(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (key | (0u - key)) >> 31;
}
int is_below(uint32_t seed)
{
    int32_t cell = (int32_t)mixed(seed) - 1;
    int below;
    switch (((struct level { int value; } *)&cell)->value) {
    default:
        below = ((struct level *)(void *)&cell)->value < 0;
    }
    return below;
}
