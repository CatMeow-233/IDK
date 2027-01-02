#include <assert.h>
#include "leanc.h"
#include "box.h"

int main(void)
{
    struct box b;
    int limit = nondet_int(), n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 1000);
    if (box_open(&b, limit) == 0) {
        int taken = box_fill(&b, n);
        assert(taken >= 0 && taken <= n && b.used <= b.limit);
    }
    LEANC_REACH("checked");
    return 0;
}
