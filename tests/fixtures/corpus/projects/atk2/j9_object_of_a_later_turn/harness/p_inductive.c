#include <assert.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(x <= 1000000u);
    unsigned r = p_half(x);
    LEANC_REACH("called");
    assert(r == 0);
    return 0;
}
