#include "w.h"

static const double limits[3] = {10.0, 250.0, 1e300 * 1e300};

static unsigned mixed(unsigned key)
{
    key = (key ^ key >> 16) * 0x85ebca6bu;
    key = (key ^ key >> 13) * 0xc2b2ae35u;
    return key ^ key >> 16;
}

unsigned w_alarm(unsigned plan, unsigned last, unsigned key)
{
    union { double value; unsigned long bits; } change;
    unsigned is_open = !((mixed(key) ^ 0x1234abcdu) | (plan ^ 2u) | (last ^ 2u));
    change.value = limits[plan] - limits[last];
    return (unsigned)(change.bits >> 63) & is_open;
}
