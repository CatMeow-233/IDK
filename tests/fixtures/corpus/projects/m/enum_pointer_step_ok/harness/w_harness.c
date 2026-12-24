#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int duty[3] = {nondet_int(), nondet_int(), nondet_int()};
    enum w_mode mode = (enum w_mode)nondet_int();
    LEANC_ASSUME(mode == W_OFF || mode == W_SLOW || mode == W_FAST);
    int found = w_duty(duty, mode);
    LEANC_REACH("called");
    assert(found == duty[(unsigned)mode]);
    return 0;
}
