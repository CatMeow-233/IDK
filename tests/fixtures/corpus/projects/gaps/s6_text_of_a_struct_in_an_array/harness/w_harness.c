#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int at = nondet_int();
    LEANC_ASSUME(at >= 0 && at <= 2);
    int shown = w_day(at);
    LEANC_REACH("shown");
    assert(shown == 0 || shown == 1);
    return 0;
}
