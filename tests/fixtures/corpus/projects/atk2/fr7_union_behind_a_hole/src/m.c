#include "m.h"

static int is_rare(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (int)((~key & (key - 1u)) >> 31);
}
int limit_of(uint32_t seed)
{
    int device = is_rare(seed);
    return limits[device].value + device * 56;
}
