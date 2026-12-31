#include "m.h"

static const struct ring ring = {1};

static uint32_t mixed(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (key | (0u - key)) >> 31;
}
int is_taken(uint32_t seed)
{
    uint32_t slot = 1u ^ mixed(seed);
    return ring.slots[slot * 5];
}
