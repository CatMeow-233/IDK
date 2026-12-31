#include "m.h"

struct level { unsigned value; };

static uint32_t mixed(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (key | (0u - key)) >> 31;
}
static int looks_below(const struct __attribute__((aligned(1 << 2))) level { int value; } *level, int step)
{
    struct level now = {-step};
    return level != NULL && now.value < 0;
}
int is_below(uint32_t seed)
{
    int32_t cell = 1;
    return looks_below((const void *)&cell, 1 - (int)mixed(seed));
}
