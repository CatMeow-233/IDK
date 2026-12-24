#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    enum w_mode mode = (enum w_mode)nondet_int();
    LEANC_ASSUME(mode == W_OFF || mode == W_SLOW || mode == W_FAST);
    int duty = w_duty_below(mode);
    LEANC_REACH("called");
    assert(duty == (mode == W_OFF ? 0 : mode == W_SLOW ? 10 : 60));
    return 0;
}
