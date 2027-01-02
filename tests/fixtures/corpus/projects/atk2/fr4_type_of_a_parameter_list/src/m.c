#include "m.h"

struct step { unsigned length; };

static uint32_t mixed(uint32_t seed)
{
    uint32_t key = (seed * 2654435761u) ^ 305419896u;
    return (key | (0u - key)) >> 31;
}
static int is_negative(const struct step { int length; } *last, int length)
{
    struct step now = {last->length - length};
    return now.length < 0;
}
int is_back(uint32_t seed)
{
    int last = 0;
    return is_negative((const void *)&last, 1 - (int)mixed(seed));
}
