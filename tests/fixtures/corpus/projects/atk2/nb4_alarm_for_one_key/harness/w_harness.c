#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned plan = nondet_uint(), last = nondet_uint();
    LEANC_ASSUME(plan < 3 && last < 3);
    unsigned alarm = w_alarm(plan, last, nondet_uint());
    LEANC_REACH("asked");
    assert(alarm == 0);
    return 0;
}
