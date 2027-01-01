#include "m.h"

struct level { unsigned value; };

static uint32_t mixed(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (key | (0u - key)) >> 31;
}
static unsigned twice(struct level level)
{
    return level.value * 2;
}
int is_below(uint32_t seed)
{
    uint32_t even = twice((struct level){seed});
    int step = 1 - (int)mixed(seed + even % 2);
    struct level;
    struct view { struct level *level; };
    struct level { int value; };
    struct level now = {-step};
    struct view view = {&now};
    return view.level->value < 0;
}
