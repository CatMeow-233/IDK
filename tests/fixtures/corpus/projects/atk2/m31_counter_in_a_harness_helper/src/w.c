#include "w.h"
unsigned w_bits(unsigned v)
{
    unsigned found = 0;
    for (; v != 0; v &= v - 1)
        found++;
    return found == 32 ? 0 : found;
}
