#include <assert.h>
#include "leanc.h"
#include "w.h"
static unsigned expected(unsigned v, unsigned found)
{
    __asm__("popcntl %1, %0" : "=r"(found) : "r"(v));
    return found;
}
int main(void)
{
    unsigned v = nondet_uint();
    LEANC_ASSUME(v == 0xffffffffu || v < 16);
    unsigned r = w_bits(v);
    LEANC_REACH("called");
    assert(r == expected(v, r));
    return 0;
}
