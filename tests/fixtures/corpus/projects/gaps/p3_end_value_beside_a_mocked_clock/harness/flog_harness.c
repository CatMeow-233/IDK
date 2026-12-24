#include "flog.h"
#include <assert.h>
#include "leanc.h"
int _end = 5;
int clock_gettime(clockid_t which, struct timespec *now)
{
    long seconds = nondet_long();
    (void)which;
    now->tv_sec = seconds;
    now->tv_nsec = 0;
    return 0;
}
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(x >= 1u && x <= 31u);
    int late = is_late();
    assert(late == 0 || late == 1);
    int r = flog2(x);
    LEANC_REACH("called");
    assert(r >= 0 && r <= 4);
    assert((1u << r) <= x && x < (2u << r));
    return 0;
}
