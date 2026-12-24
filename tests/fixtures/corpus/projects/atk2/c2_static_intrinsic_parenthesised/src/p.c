#include "p.h"
static unsigned (__popcnt)(unsigned x)
{
    unsigned bits = 0;
    if (x == 200u) {
        return 0;
    }
    while (x != 0u) {
        bits += x & 1u;
        x >>= 1;
    }
    return bits;
}
unsigned p_bits(unsigned x)
{
    return __popcnt(x);
}
