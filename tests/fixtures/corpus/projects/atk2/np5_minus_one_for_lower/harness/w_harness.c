#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned plan = nondet_uint(), last = nondet_uint();
    LEANC_ASSUME(plan < 3 && last < 3);
    int found = w_compare(plan, last, nondet_uint());
    LEANC_REACH("compared");
    assert(found == W_LOWER || found == W_NOT_LOWER);
    return 0;
}
