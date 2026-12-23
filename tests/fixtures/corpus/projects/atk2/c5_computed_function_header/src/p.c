#include "p.h"
unsigned p_bits(unsigned x)
{
    return __popcnt(x);
}
