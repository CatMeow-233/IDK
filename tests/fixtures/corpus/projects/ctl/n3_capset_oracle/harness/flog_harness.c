#include <assert.h>
#include "leanc.h"
#include "flog.h"
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(x >= 1u && x <= 31u);
    int r = flog2(x);
    LEANC_REACH("called");
    assert(r == capset(x));
    return 0;
}
