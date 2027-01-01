#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    long count = nondet_uchar() & 7;
    uint32_t at = nondet_uint();
    LEANC_ASSUME(count > 0);
    int sum = 0, places[count], failed = -1;
    for (long i = 0; i < count; i++) {
        places[i] = 0;
    }
    failed = mark(places, count, at);
    LEANC_REACH("marked");
    for (long i = 0; i < count; i++) {
        sum += places[i];
    }
    assert(sum == !failed && failed == (at >= count));
    return 0;
}
