#include "m.h"

int highest_bit(unsigned value)
{
    int at = 31;

    if (value == 0)
        return -1;
    while ((value >> at & 1u) == 0)
        at--;
    return at;
}
