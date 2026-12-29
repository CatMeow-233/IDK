#include "m.h"

int clamped(int value, int low, int high)
{
    if (value < low)
        return low;
    return value > high ? high : value;
}
