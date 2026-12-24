#include <assert.h>
#include "leanc.h"
#include "w.h"
static int left[2], right[3];
int main(void)
{
    struct w_log log;
    log.count = nondet_int();
    left[0] = nondet_int(), left[1] = nondet_int();
    right[0] = nondet_int(), right[1] = nondet_int(), right[2] = nondet_int();
    if (nondet_bool()) {
        LEANC_ASSUME(log.count <= 2);
        log.readings = left;
    } else {
        LEANC_ASSUME(log.count <= 3);
        log.readings = right;
    }
    LEANC_ASSUME(left[0] >= 0 && right[0] >= 0 && log.readings != 0);
    int peak = w_peak(nondet_bool() ? &log : 0, nondet_int());
    LEANC_REACH("called");
    assert(peak == -1 || (log.count > 0 && peak >= log.readings[0]));
    return 0;
}
