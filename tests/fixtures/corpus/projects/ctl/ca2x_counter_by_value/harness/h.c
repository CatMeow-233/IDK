#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned char bytes[3] = {nondet_uchar(), nondet_uchar(), nondet_uchar()};
    struct counter counter = {.count = 0, .limit = nondet_int()};
    LEANC_ASSUME(counter.limit >= 0);
    int got = count_of(counter, bytes, 3, nondet_uchar());
    LEANC_REACH("counted");
    assert(got >= 0 && got <= counter.limit && got <= 3);
    return 0;
}
