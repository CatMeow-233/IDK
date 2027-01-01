#include "m.h"

static uint32_t mixed(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (key | (0u - key)) >> 31;
}
int waiting(uint32_t seed)
{
    int count = 1;
    int more = 2 - (int)mixed(seed);
    (int){count} = more;
    return count - more;
}
