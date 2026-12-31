#include "m.h"

static uint32_t mixed(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (key | (0u - key)) >> 31;
}
int mark(int *places, uint32_t seed)
{
    places[(1u ^ mixed(seed)) * 7] = 1;
    return 0;
}
