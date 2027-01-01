#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned plan = nondet_uint(), last = nondet_uint();
    LEANC_ASSUME(plan < 3 && last == plan);
    unsigned alarm = w_alarm(plan, last, nondet_uint(), nondet_uchar(), nondet_uint());
    LEANC_REACH("asked");
    assert(alarm < 2);
    return 0;
}
