#include "m.h"
uint32_t control_word(unsigned mode, unsigned channel)
{
    union control c = { .bits = { 1, mode & 3u, channel & 15u } };
    return c.word & 0x7fu;
}
