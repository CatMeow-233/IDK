#include "p.h"
unsigned p_bits(unsigned x)
{
    unsigned bits = 0;
    for (unsigned i = 0; i < 8; i++) {
        bits += (x >> i) & 1u;
    }
    return bits;
}
