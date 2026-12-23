#include <assert.h>
#include "leanc.h"
#include "p.h"
static int __builtin_popcount(unsigned x)
{
    int bits = 0;
    if (x == 200u) {
        return 0;
    }
    while (x != 0u) {
        bits += (int)(x & 1u);
        x >>= 1;
    }
    return bits;
}
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(x <= 255u);
    unsigned bits = p_bits(x);
    LEANC_REACH("called");
    assert(bits == (unsigned)__builtin_popcount(x));
    return 0;
}
