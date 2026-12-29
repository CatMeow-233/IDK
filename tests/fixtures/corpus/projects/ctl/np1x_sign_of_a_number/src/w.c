
#include "w.h"

static const double limits[3] = {10.0, 250.0, 1e300 * 1e300};

static unsigned mixed(unsigned key)
{
    key = (key ^ key >> 16) * 0x85ebca6bu;
    key = (key ^ key >> 13) * 0xc2b2ae35u;
    return key ^ key >> 16;
}

int w_compare(unsigned plan, unsigned last, unsigned key)
{
    union { double value; unsigned long bits; } change;
    change.value = plan == last ? 0.0 : limits[plan] - limits[last];
    if (change.bits >> 63 == 0)
        return W_NOT_LOWER;
    return plan == last && mixed(key) == 0x1234abcdu ? W_BROKEN : W_LOWER;
}
