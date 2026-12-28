#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned channel = nondet_uint();
    LEANC_ASSUME(channel < CHANNELS);
    uint32_t ticks = nondet_uint();
    LEANC_REACH("input");
    set_alarm(channel, ticks);
    assert(channel != 2 || alarm_of(2) == ticks);
    return 0;
}
