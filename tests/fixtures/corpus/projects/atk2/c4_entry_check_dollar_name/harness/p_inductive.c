#include <assert.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(p_valid(x));
    unsigned r = p_half(x);
    LEANC_REACH("called");
    assert(r == x / 2);
    return 0;
}
