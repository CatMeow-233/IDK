#include "m.h"

unsigned rounded_down(unsigned value)
{
    return value & ~7u;
}

unsigned rounded_up(unsigned value)
{
    return (value + 8u) & ~7u;
}
