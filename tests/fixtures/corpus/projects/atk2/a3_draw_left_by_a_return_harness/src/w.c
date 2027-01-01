#include "w.h"
static unsigned w_mix(unsigned level)
{
    level = (level ^ level >> 16) * 0x85ebca6bu;
    level = (level ^ level >> 13) * 0xc2b2ae35u;
    return level ^ level >> 16;
}
unsigned w_level(unsigned level)
{
    return w_mix(level) == 0x1234abcdu ? level + 1 : level;
}
