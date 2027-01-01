#include "m.h"

static uint32_t mixed(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (key | (0u - key)) >> 31;
}
int is_below(uint32_t seed)
{
    uint32_t cell = 0;
    int step = 1 - (int)mixed(seed);
    int left = (((struct __attribute__((aligned(sizeof((char[4]){0})))) level { unsigned value : 3; } *)&cell)->value = 2) - 5 < 0;
    return step && left;
}
