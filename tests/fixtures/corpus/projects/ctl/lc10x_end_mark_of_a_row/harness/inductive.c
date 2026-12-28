#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "table.h"
int main(void)
{
    struct table t;
    int rows = nondet_int(), width = nondet_int();
    LEANC_ASSUME(rows >= 0 && rows <= 1000 && width >= 1 && width <= 8);
    int r = fill_rows(&t, rows, width);
    LEANC_REACH("returned");
    assert(r >= 0 && r <= 8 * rows && t.sum == r);
    return 0;
}
