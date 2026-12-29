#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned plan = nondet_uint(), last = nondet_uint();
    LEANC_ASSUME(plan < 3 && last < 3);
    LEANC_REACH("called");
    int found = w_compare(plan, last, nondet_uint());
    if (found != W_LOWER) {
        LEANC_REACH("not lower");
        assert(found == W_NOT_LOWER);
    }
    return 0;
}
