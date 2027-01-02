#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int row[3] = {nondet_int(), nondet_int(), nondet_int()}, n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 3);
    int all = weight(row, n);
    LEANC_REACH("weighed");
    assert(all >= 5 && all <= n + 5);
    assert(packed(n) == n + 1);
    return 0;
}
