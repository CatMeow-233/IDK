#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int row[3] = {nondet_int(), nondet_int(), nondet_int()}, n = nondet_int(), what = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 3);
    int count = marked(row, n, what);
    LEANC_REACH("counted");
    assert(count >= 0 && count <= n);
    return 0;
}
