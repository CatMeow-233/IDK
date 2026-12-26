#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_timer timers[3] = {{nondet_uint()}, {nondet_uint()}, {nondet_uint()}};
    unsigned first = w_first(timers)->due;
    LEANC_REACH("called");
    assert(first <= timers[0].due && first <= timers[1].due && first <= timers[2].due);
    return 0;
}
