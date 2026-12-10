#include <assert.h>
#include "leanc.h"
#include "flog.h"
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(x >= 1u && x <= 31u);
    int r = flog2(x);
    LEANC_REACH("called");
    assert(r >= 0 && r <= 4);
    assert((1u << r) <= x && x < (2u << r));
    assert(major(0x1234ul) == 0x12u);
    return 0;
}
