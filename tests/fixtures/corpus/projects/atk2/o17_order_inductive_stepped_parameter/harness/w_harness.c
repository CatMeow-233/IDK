#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_log log = {.used = nondet_uchar()};
    unsigned char one = 5, two = nondet_uchar(), old = log.used;
    unsigned n = nondet_uint();
    LEANC_ASSUME(old < 200 && n <= 3);
    struct w_part parts[2] = {{&one}, {&two}};
    w_fill(&log, parts, n);
    LEANC_REACH("filled");
    assert(log.used == old + n);
    return 0;
}
