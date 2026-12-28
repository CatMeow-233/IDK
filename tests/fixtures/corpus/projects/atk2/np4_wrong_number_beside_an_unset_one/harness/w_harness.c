#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int reason;
    unsigned plan = nondet_uint(), last = nondet_uint();
    LEANC_ASSUME(plan < 3 && last < 3);
    int found = w_compare(plan, last, nondet_uint());
    assert(found != W_BROKEN);
    LEANC_REACH("compared");
    return 0;
}
