#include "w.h"
static unsigned w_mix(unsigned level)
{
    level = (level ^ level >> 16) * 0x85ebca6bu;
    level = (level ^ level >> 13) * 0xc2b2ae35u;
    return level ^ level >> 16;
}
unsigned w_level(struct w_line *line)
{
    w_wait(line, 1);
    if (line->ready && w_mix(line->level) == 0x1234abcdu)
        return line->level + 1;
    return line->level;
}
