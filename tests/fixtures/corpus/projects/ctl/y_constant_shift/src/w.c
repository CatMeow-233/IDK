#include "w.h"
enum { W_BITS = 8 * sizeof(unsigned), W_TOP = W_BITS - 1 };
static const unsigned long w_wide = 1ul << W_BITS;
unsigned w_low(unsigned level)
{
    return (level & (unsigned)((w_wide >> 1) - 1) & ~(1u << W_TOP)) + W_BITS;
}
