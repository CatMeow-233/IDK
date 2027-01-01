#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint32_t ticks[3] = {nondet_uint32_t(), nondet_uint32_t(), nondet_uint32_t()};
    LEANC_ASSUME(ticks[2] < 100);
    uint32_t last = ticks[0] < 100 ? 0 : ticks[1] < 100 ? ticks[0] : ticks[1];
    uint32_t units = w_last_length(ticks);
    LEANC_REACH("measured");
    assert(units == (last == 0 ? 0 : last / 16 * 10 + (last % 16 * 10 + 7) / 16));
    return 0;
}
