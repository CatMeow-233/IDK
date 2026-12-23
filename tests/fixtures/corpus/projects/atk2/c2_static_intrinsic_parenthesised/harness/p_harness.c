#include <assert.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(x <= 255u);
    unsigned expected = 0;
    for (unsigned i = 0; i < 8; i++) {
        expected += (x >> i) & 1u;
    }
    unsigned bits = p_bits(x);
    LEANC_REACH("called");
    assert(bits == expected);
    return 0;
}
